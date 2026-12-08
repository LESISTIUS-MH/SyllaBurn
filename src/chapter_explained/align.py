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
from .piper_tts import synth_piper_local
from .voice import (
    SAMPLE_RATE,
    _decode_audio_to_pcm,
    _synth_beat_edge_tts,
    _synthetic_offline_beat,
    resolve_default_voice,
)

BOOKMARK_RE = re.compile(r"<bookmark\s+mark=['\"]([^'\"]+)['\"]\s*/?>", re.IGNORECASE)


def parse_bookmarks(narration_with_bookmarks: str) -> tuple[str, dict[str, int]]:
    """Strip inline <bookmark mark='...'/> tags and return (clean_text, {mark: preceding_word_index})."""
    bookmarks: dict[str, int] = {}
    clean_parts: list[str] = []
    word_idx = 0
    pos = 0

    for m in BOOKMARK_RE.finditer(narration_with_bookmarks):
        chunk = narration_with_bookmarks[pos : m.start()]
        clean_parts.append(chunk)
        word_idx += len(re.findall(r"\S+", chunk))
        bookmarks[m.group(1)] = word_idx
        pos = m.end()

    clean_parts.append(narration_with_bookmarks[pos:])
    clean_text = re.sub(r"\s+", " ", "".join(clean_parts)).strip()
    return clean_text, bookmarks


def _align_external_audio_whisper(audio_path: Path, language: str | None = None) -> list[dict[str, Any]] | None:
    """Run local Whisper word-level alignment (faster-whisper or openai-whisper) on any external audio file."""
    lang_code = language.split("-")[0].lower() if language else None

    if importlib.util.find_spec("faster_whisper"):
        from faster_whisper import WhisperModel

        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(audio_path), language=lang_code, word_timestamps=True)
        words: list[dict[str, Any]] = []
        for seg in segments:
            for w in seg.words or []:
                txt = (w.word or "").strip()
                if txt:
                    words.append({"word": txt, "start": round(float(w.start), 3), "end": round(float(w.end), 3)})
        if words:
            return words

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
            return words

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


def prepare_word_aligned_audio(
    spec: dict[str, Any],
    work_dir: Path,
    voice_override: str | None = None,
    external_audio: Path | None = None,
    tts_engine: str | None = None,
    voice_ref: Path | None = None,
    rate: str = "+2%",
    offline_silent: bool = False,
) -> dict[str, Any]:
    """Audio-first stage: obtain voice PCM + exact word timestamps + resolved @word/bookmark cues."""
    raw_narration = (spec.get("narration") or "").strip()
    clean_narration, bookmarks = parse_bookmarks(raw_narration)
    lead_in_s = float(spec.get("lead_in_s", 0.35))
    tail_pad_s = float(spec.get("tail_pad_s", 1.5))
    language = str(spec.get("language", "en"))
    engine = (tts_engine or spec.get("tts") or "edge").lower()
    voice = resolve_default_voice(spec, voice_override)
    align_method = "edge_tts_word_boundary"

    if external_audio is not None:
        raw_pcm = _decode_audio_to_pcm(external_audio)
        dur = len(raw_pcm) / SAMPLE_RATE
        whisper_words = _align_external_audio_whisper(external_audio, language=language)
        if whisper_words:
            words_raw = whisper_words
            align_method = "whisper_word_timestamps"
        else:
            # Clean fallback when Whisper is not installed locally
            ws = re.findall(r"\S+", clean_narration)
            # Weight duration slightly by character length for much better sync than uniform split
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
    elif engine == "piper":
        raw_pcm, chunk_words, stitched_wav, canonical_voice = synth_piper_local(
            text=clean_narration,
            work_dir=work_dir,
            language=language,
            voice_name=voice_override or spec.get("voice"),
        )
        whisper_words = _align_external_audio_whisper(stitched_wav, language=language)
        if whisper_words:
            words_raw = whisper_words
            align_method = "piper_local_whisper_aligned"
        else:
            words_raw = chunk_words
            align_method = "piper_local_sentence_aligned"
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
        mp3_voice = work_dir / "narration.mp3"
        words_raw = asyncio.run(_synth_beat_edge_tts(clean_narration, voice=voice, rate=rate, out_mp3=mp3_voice))
        raw_pcm = _decode_audio_to_pcm(mp3_voice)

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
