"""Audio-first word-level timestamp alignment & inline <bookmark mark="..."/> resolver.

Supports:
1. Built-in neural TTS (edge-tts) with native WordBoundary millisecond timestamps (Dutch, Flemish, English, etc.).
2. External studio voiceovers (ElevenLabs / VoiceStudio) aligned via local Whisper (`faster-whisper` or
   `openai-whisper`) for exact word-level timestamps in any language, with clean proportional fallback.
3. Manim-voiceover style inline `<bookmark mark="name"/>` anchors inside narration scripts.
"""

from __future__ import annotations

import asyncio
import importlib.util
import re
from pathlib import Path
from typing import Any

import numpy as np

from .chatterbox_tts import synth_chatterbox_cloud
from .gemini_tts import synth_gemini_tts
from .piper_tts import PAUSE_TAG_RE, split_prosody_segments, synth_piper_local
from .renderer import FFMPEG
from .voice import (
    SAMPLE_RATE,
    _decode_audio_to_pcm,
    _synth_beat_edge_tts,
    _synthetic_offline_beat,
    resolve_default_voice,
)

BOOKMARK_RE = re.compile(r"<bookmark\s+mark=['\"]([^'\"]+)['\"]\s*/?>", re.IGNORECASE)


def parse_bookmarks(narration_with_bookmarks: str) -> tuple[str, dict[str, int]]:
    """Strip inline <bookmark mark='...'/> tags (preserving <pause/> tags for TTS) and return (text_with_pauses, bookmarks)."""
    bookmarks: dict[str, int] = {}
    clean_parts: list[str] = []
    word_idx = 0
    pos = 0

    for m in BOOKMARK_RE.finditer(narration_with_bookmarks):
        chunk = narration_with_bookmarks[pos : m.start()]
        clean_parts.append(chunk)
        # Do not count <pause/> tags as spoken words when indexing bookmarks
        chunk_no_pause = PAUSE_TAG_RE.sub(" ", chunk)
        word_idx += len(re.findall(r"\S+", chunk_no_pause))
        bookmarks[m.group(1)] = word_idx
        pos = m.end()

    clean_parts.append(narration_with_bookmarks[pos:])
    clean_text = re.sub(r"\s+", " ", "".join(clean_parts)).strip()
    return clean_text, bookmarks


def _decode_16k_mono(audio_path: Path) -> np.ndarray:
    import subprocess

    proc = subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-i", str(audio_path), "-f", "s16le", "-acodec", "pcm_s16le", "-ac", "1", "-ar", "16000", "pipe:1"],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def _align_external_audio_whisper(audio_path: Path, language: str | None = None) -> list[dict[str, Any]] | None:
    """Run local Whisper word-level alignment (faster-whisper or openai-whisper) with SHA-256 disk caching."""
    import hashlib
    import json

    lang_code = language.split("-")[0].lower() if language else None
    cache_path: Path | None = None
    try:
        h = hashlib.sha256(audio_path.read_bytes()).hexdigest()[:16]
        cache_path = audio_path.parent / f"whisper_align_{lang_code or 'auto'}_{h}.json"
        if cache_path.exists() and cache_path.stat().st_size > 20:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, list) and cached:
                return cached
    except Exception:
        cache_path = None

    def _save_cache(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if cache_path is not None and words:
            try:
                cache_path.write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        return words

    if importlib.util.find_spec("faster_whisper"):
        try:
            from faster_whisper import WhisperModel

            pcm_16k = _decode_16k_mono(audio_path)
            model = WhisperModel("base", device="cpu", compute_type="int8")
            segments, _ = model.transcribe(pcm_16k, language=lang_code, word_timestamps=True)
            words: list[dict[str, Any]] = []
            for seg in segments:
                for w in seg.words or []:
                    txt = (w.word or "").strip()
                    if txt:
                        words.append({"word": txt, "start": round(float(w.start), 3), "end": round(float(w.end), 3)})
            if words:
                return _save_cache(words)
        except Exception:
            pass

    if importlib.util.find_spec("whisper"):
        import whisper

        model = whisper.load_model("base")
        res = model.transcribe(str(audio_path), language=lang_code, word_timestamps=True)
        words = []
        for seg in res.get("segments", []):
            for w in seg.get("words", []):
                txt = (w.get("word") or "").strip()
                if txt:
                    words.append({"word": txt, "start": round(float(w["start"]), 3), "end": round(float(w["end"]), 3)})
        if words:
            return _save_cache(words)

    return None


def resolve_cues_and_bookmarks(
    words: list[dict[str, Any]],
    cue_phrases: dict[str, str],
    bookmarks: dict[str, int],
    total_duration_s: float,
) -> dict[str, float]:
    """Resolve both inline <bookmark mark='...'/> tags and named @word phrase cues to exact timestamps."""
    resolved: dict[str, float] = {}

    # 1. Resolve inline <bookmark/> positions directly from word index
    for mark, w_idx in bookmarks.items():
        if not words:
            resolved[mark] = 0.0
        elif w_idx < len(words):
            resolved[mark] = round(words[w_idx]["start"], 3)
        else:
            resolved[mark] = round(min(total_duration_s, words[-1]["end"]), 3)

    # 2. Resolve named phrase cues (matching normalized word prefixes)
    norm_words = [re.sub(r"[^a-z0-9à-ÿ'-]", "", w["word"].lower()) for w in words]
    for cue_name, phrase in cue_phrases.items():
        tokens = [re.sub(r"[^a-z0-9à-ÿ'-]", "", tok.lower()) for tok in phrase.split() if tok.strip()]
        if not tokens:
            continue
        for i in range(len(norm_words) - len(tokens) + 1):
            if all(norm_words[i + j].startswith(tokens[j]) for j in range(len(tokens))):
                resolved[cue_name] = round(words[i]["start"], 3)
                break

    return resolved


async def _synth_edge_prosody_segments(
    text_with_pauses: str,
    voice: str,
    base_rate: str,
    work_dir: Path,
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Synthesize sentence-by-sentence via edge-tts with documentary cadence, pitch inflection, caching, and zero-drift sync."""
    import hashlib
    import json
    import edge_tts
    from .chatterbox_tts import _weighted_words_for_chunk

    segments = split_prosody_segments(text_with_pauses, default_pause_s=0.45)
    seg_dir = work_dir / "edge_segs"
    seg_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(4)

    async def _fetch_one(idx: int, seg: dict[str, Any]) -> tuple[Path, list[dict[str, Any]]]:
        sent = seg["text"]
        kind = seg["kind"]
        # Keep pitch natural (+0Hz) so Edge Neural's native human prosody isn't artificially warped between sentences;
        # use subtle cadence shifts (-4% to -7%) + crisp breathing pauses instead of robotic slow-mo pitch jumps.
        if kind == "question":
            rate_str, pitch_str = "-6%", "+0Hz"
        elif kind == "emphasis":
            rate_str, pitch_str = "-7%", "+0Hz"
        elif kind == "suspense":
            rate_str, pitch_str = "-6%", "+0Hz"
        else:
            rate_str = "-4%" if base_rate in ("+2%", "+4%", "+0%", "0%", "-7%", "-10%") else base_rate
            pitch_str = "+0Hz"

        sig = hashlib.sha256(f"edge-v2|{voice}|{rate_str}|{pitch_str}|{sent}".encode("utf-8")).hexdigest()[:16]
        seg_mp3 = seg_dir / f"seg_{idx:03d}_{sig}.mp3"
        seg_wb_json = seg_dir / f"seg_{idx:03d}_{sig}.json"
        if seg_mp3.exists() and seg_mp3.stat().st_size > 200 and seg_wb_json.exists():
            try:
                return seg_mp3, json.loads(seg_wb_json.read_text(encoding="utf-8"))
            except Exception:
                pass

        async with sem:
            last_err: Exception | None = None
            for attempt in range(3):
                try:
                    comm = edge_tts.Communicate(sent, voice=voice, rate=rate_str, pitch=pitch_str, boundary="WordBoundary")
                    raw_wb: list[dict[str, Any]] = []
                    with open(seg_mp3, "wb") as f:
                        async for chunk in comm.stream():
                            if chunk["type"] == "audio":
                                f.write(chunk["data"])
                            elif chunk["type"] == "WordBoundary":
                                start_s = chunk["offset"] / 10_000_000.0
                                dur_s = chunk["duration"] / 10_000_000.0
                                raw_wb.append({
                                    "word": chunk["text"],
                                    "start": round(start_s, 3),
                                    "end": round(start_s + dur_s, 3),
                                })
                    if seg_mp3.stat().st_size > 200:
                        seg_wb_json.write_text(json.dumps(raw_wb, ensure_ascii=False), encoding="utf-8")
                        return seg_mp3, raw_wb
                except Exception as exc:
                    last_err = exc
                    await asyncio.sleep(0.5 * (attempt + 1))
            if last_err is not None:
                raise last_err
            return seg_mp3, []

    fetched = await asyncio.gather(*[_fetch_one(i, s) for i, s in enumerate(segments)])

    pcm_parts: list[np.ndarray] = []
    all_words: list[dict[str, Any]] = []
    cursor_s = 0.0

    for seg, (seg_mp3, raw_wb) in zip(segments, fetched):
        sent = seg["text"]
        pcm = _decode_audio_to_pcm(seg_mp3)
        dur_s = len(pcm) / SAMPLE_RATE
        expected_tokens = re.findall(r"\S+", sent)
        if raw_wb and len(raw_wb) == len(expected_tokens):
            seg_words = [
                {"word": w["word"], "start": round(cursor_s + w["start"], 3), "end": round(cursor_s + w["end"], 3)}
                for w in raw_wb
            ]
        else:
            # Keep exact 1:1 token count with parse_bookmarks() so multi-word/hyphenated Dutch never drifts bookmarks!
            seg_words = _weighted_words_for_chunk(sent, cursor_s, dur_s)
        all_words.extend(seg_words)
        pcm_parts.append(pcm)
        cursor_s += dur_s

        pause_s = float(seg.get("pause_after_s", 0.0))
        if pause_s > 0.01:
            pcm_parts.append(np.zeros(int(pause_s * SAMPLE_RATE), dtype=np.float32))
            cursor_s += pause_s

    full_pcm = np.concatenate(pcm_parts) if pcm_parts else np.zeros(SAMPLE_RATE, dtype=np.float32)
    return full_pcm, all_words


def prepare_word_aligned_audio(
    spec: dict[str, Any],
    work_dir: Path,
    voice_override: str | None = None,
    external_audio: Path | None = None,
    tts_engine: str | None = None,
    voice_ref: Path | None = None,
    rate: str = "-7%",
    offline_silent: bool = False,
) -> dict[str, Any]:
    """Audio-first stage: obtain voice PCM + exact word timestamps + resolved @word/bookmark cues."""
    raw_narration = (spec.get("narration") or "").strip()
    narration_with_pauses, bookmarks = parse_bookmarks(raw_narration)
    clean_narration = re.sub(r"\s+", " ", PAUSE_TAG_RE.sub(" ", narration_with_pauses)).strip()
    lead_in_s = float(spec.get("lead_in_s", 0.35))
    tail_pad_s = float(spec.get("tail_pad_s", 1.5))
    language = str(spec.get("language", "en"))
    engine = (tts_engine or spec.get("tts") or "edge").lower()
    voice = resolve_default_voice(spec, voice_override)
    align_method = "edge_tts_prosody_word_boundary"

    if external_audio is not None:
        raw_pcm = _decode_audio_to_pcm(external_audio)
        dur = len(raw_pcm) / SAMPLE_RATE
        whisper_words = _align_external_audio_whisper(external_audio, language=language)
        if whisper_words:
            words_raw = whisper_words
            align_method = "whisper_word_timestamps"
        else:
            ws = re.findall(r"\S+", clean_narration)
            char_lens = [max(2, len(re.sub(r"[^A-Za-z0-9à-ÿ]", "", w))) + (3 if w[-1] in ".!?" else (1.5 if w[-1] in ",;:" else 0)) for w in ws]
            total_w = sum(char_lens) or 1.0
            cur = 0.0
            words_raw = []
            for w, cl in zip(ws, char_lens):
                wd = dur * (cl / total_w)
                words_raw.append({"word": w, "start": round(cur, 3), "end": round(cur + wd * 0.88, 3)})
                cur += wd
            align_method = "weighted_proportional_fallback (install faster-whisper for exact Whisper alignment)"
    elif offline_silent:
        raw_pcm, words_raw = _synthetic_offline_beat(clean_narration, min_duration_s=4.0)
        align_method = "offline_synthetic"
    elif engine == "gemini":
        raw_pcm, chunk_words, stitched_wav, canonical_voice = synth_gemini_tts(
            text_with_pauses=narration_with_pauses,
            work_dir=work_dir,
            language=language,
            voice_name=voice_override or spec.get("voice"),
            style=spec.get("voice_style"),
        )
        words_raw = chunk_words
        align_method = "gemini_3_8_flash_tts_aligned"
        voice = f"gemini:{canonical_voice}"
    elif engine == "piper":
        raw_pcm, chunk_words, stitched_wav, canonical_voice = synth_piper_local(
            text=narration_with_pauses,
            work_dir=work_dir,
            language=language,
            voice_name=voice_override or spec.get("voice"),
        )
        words_raw = chunk_words
        align_method = "piper_local_prosody_aligned"
        voice = f"piper:{canonical_voice}"
    elif engine == "chatterbox":
        ref_choice = voice_ref if voice_ref is not None else spec.get("voice_ref")
        raw_pcm, chunk_words, stitched_wav = synth_chatterbox_cloud(
            text=clean_narration,
            work_dir=work_dir,
            language=language,
            voice_ref=ref_choice,
        )
        whisper_words = _align_external_audio_whisper(stitched_wav, language=language)
        if whisper_words:
            words_raw = whisper_words
            align_method = "chatterbox_cloud_whisper_aligned"
        else:
            words_raw = chunk_words
            align_method = "chatterbox_cloud_sentence_aligned"
        ref_lbl = Path(str(ref_choice)).name if ref_choice else ("vlaams_rdh" if language.startswith("nl") else language)
        voice = f"chatterbox:{ref_lbl}"
    else:
        raw_pcm, words_raw = asyncio.run(
            _synth_edge_prosody_segments(narration_with_pauses, voice=voice, base_rate=rate, work_dir=work_dir)
        )

    lead_pcm = np.zeros(int(lead_in_s * SAMPLE_RATE), dtype=np.float32)
    tail_pcm = np.zeros(int(tail_pad_s * SAMPLE_RATE), dtype=np.float32)
    full_pcm = np.concatenate([lead_pcm, raw_pcm, tail_pcm])
    total_dur_s = round(len(full_pcm) / SAMPLE_RATE, 3)

    words = [
        {"word": w["word"], "start": round(w["start"] + lead_in_s, 3), "end": round(w["end"] + lead_in_s, 3)}
        for w in words_raw
    ]
    cues = resolve_cues_and_bookmarks(words, spec.get("cue_phrases", {}), bookmarks, total_dur_s)

    return {
        "pcm": full_pcm,
        "total_duration_s": total_dur_s,
        "words": words,
        "cues": cues,
        "clean_narration": clean_narration,
        "align_method": align_method,
        "voice": f"custom:{external_audio.name}" if external_audio else voice,
    }
