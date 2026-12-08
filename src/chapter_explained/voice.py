"""Neural voiceover synthesis via edge-tts with exact word-level timestamps."""

from __future__ import annotations

import asyncio
import re
import subprocess
from pathlib import Path
from typing import Any

import imageio_ffmpeg
import numpy as np

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
SAMPLE_RATE = 44100


DEFAULT_VOICES_BY_LANG: dict[str, str] = {
    "en": "en-US-AndrewNeural",
    "nl": "nl-BE-ArnaudNeural",
    "nl-be": "nl-BE-ArnaudNeural",
    "nl-nl": "nl-BE-ArnaudNeural",
    "de": "de-DE-ConradNeural",
    "fr": "fr-FR-HenriNeural",
    "es": "es-ES-AlvaroNeural",
    "it": "it-IT-DiegoNeural",
    "pt": "pt-BR-AntonioNeural",
}


def resolve_default_voice(storyboard: dict[str, Any], voice_override: str | None = None) -> str:
    if voice_override:
        return voice_override
    if storyboard.get("voice"):
        return str(storyboard["voice"])
    lang = str(storyboard.get("language", "en")).lower().split("-")[0]
    return DEFAULT_VOICES_BY_LANG.get(lang, "en-US-AndrewNeural")


def _decode_audio_to_pcm(audio_path: Path, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    proc = subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error",
            "-i", str(audio_path),
            "-ac", "1", "-ar", str(sample_rate),
            "-f", "f32le", "-acodec", "pcm_f32le", "-"
        ],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


_decode_mp3_to_pcm = _decode_audio_to_pcm


async def _synth_beat_edge_tts(
    text: str,
    voice: str,
    rate: str,
    out_mp3: Path,
) -> list[dict[str, Any]]:
    import edge_tts

    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, boundary="WordBoundary")
    word_events: list[dict[str, Any]] = []
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    with out_mp3.open("wb") as f:
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                f.write(chunk["data"])
            elif ctype == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000.0
                dur_s = chunk["duration"] / 10_000_000.0
                word_events.append({
                    "word": chunk["text"],
                    "start": round(start_s, 3),
                    "end": round(start_s + dur_s, 3),
                })
    return word_events


def _synthetic_offline_beat(text: str, min_duration_s: float = 2.8) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Generate clean timed silence with synthetic word timestamps (for offline / CI tests)."""
    words = re.findall(r"\S+", text)
    if not words:
        dur = min_duration_s
        return np.zeros(int(dur * SAMPLE_RATE), dtype=np.float32), []
    sec_per_word = 60.0 / 160.0
    dur = max(min_duration_s, len(words) * sec_per_word + 0.35)
    events = []
    t = 0.12
    for w in words:
        events.append({"word": w, "start": round(t, 3), "end": round(t + sec_per_word * 0.85, 3)})
        t += sec_per_word
    return np.zeros(int(dur * SAMPLE_RATE), dtype=np.float32), events


def synthesize_storyboard_voice(
    storyboard: dict[str, Any],
    work_dir: Path,
    voice_override: str | None = None,
    rate: str = "+4%",
    offline_silent: bool = False,
    external_audio_path: Path | None = None,
) -> tuple[dict[str, Any], list[np.ndarray]]:
    """Synthesize (or load custom ElevenLabs/VoiceStudio) narration and return (timed_storyboard, beat_pcm_list)."""
    voice = resolve_default_voice(storyboard, voice_override)
    beats_dir = work_dir / "beats_audio"
    beats_dir.mkdir(parents=True, exist_ok=True)

    timed = json_clone(storyboard)
    timed["voice"] = voice

    # Mode 1: Single full external voiceover file (e.g. exported from ElevenLabs or VoiceStudio)
    # Allocates beat durations proportionally to narration word counts while syncing exact total track length.
    if external_audio_path is not None:
        full_pcm = _decode_audio_to_pcm(external_audio_path)
        total_dur_s = len(full_pcm) / SAMPLE_RATE
        weights = [max(4, len(re.findall(r"\S+", beat.get("narration") or ""))) for beat in timed["beats"]]
        w_sum = sum(weights) or 1
        cursor_s = 0.0
        pcm_segments: list[np.ndarray] = []
        all_words: list[dict[str, Any]] = []
        for idx, (beat, w) in enumerate(zip(timed["beats"], weights)):
            dur_s = total_dur_s * (w / w_sum)
            s0 = int(cursor_s * SAMPLE_RATE)
            s1 = len(full_pcm) if idx == len(timed["beats"]) - 1 else int((cursor_s + dur_s) * SAMPLE_RATE)
            seg = full_pcm[s0:s1]
            actual_dur = len(seg) / SAMPLE_RATE
            beat["start_s"] = round(cursor_s, 3)
            beat["end_s"] = round(cursor_s + actual_dur, 3)
            beat["duration_s"] = round(actual_dur, 3)
            words = re.findall(r"\S+", beat.get("narration") or "")
            spw = actual_dur / max(1, len(words))
            beat["words"] = [
                {"word": wd, "start": round(cursor_s + i * spw, 3), "end": round(cursor_s + (i + 0.85) * spw, 3)}
                for i, wd in enumerate(words)
            ]
            all_words.extend(beat["words"])
            pcm_segments.append(seg)
            cursor_s += actual_dur
        timed["total_duration_s"] = round(cursor_s, 3)
        timed["word_count"] = len(all_words)
        timed["measured_wpm"] = round(len(all_words) / max(0.05, cursor_s / 60.0), 1)
        timed["voice"] = f"custom:{external_audio_path.name}"
        return timed, pcm_segments

    pcm_segments = []
    cursor_s = 0.0

    async def _run_all() -> list[tuple[np.ndarray, list[dict[str, Any]], float]]:
        out: list[tuple[np.ndarray, list[dict[str, Any]], float]] = []
        for idx, beat in enumerate(timed["beats"]):
            bid = beat.get("id", f"b{idx + 1:02d}")
            narration = (beat.get("narration") or "").strip()
            btype = beat.get("type", "")
            pause_after = float(beat.get("pause_after_s", 0.45 if btype != "title_card" else 0.6))
            min_dur = float(beat.get("min_duration_s", 3.0 if btype == "title_card" else 2.2))

            # Support per-beat custom audio clip (e.g. from ElevenLabs or VoiceStudio)
            beat_audio = beat.get("audio_file")
            if beat_audio and Path(beat_audio).exists():
                pcm = _decode_audio_to_pcm(Path(beat_audio))
                ws = re.findall(r"\S+", narration)
                spw = (len(pcm) / SAMPLE_RATE) / max(1, len(ws))
                words = [{"word": wd, "start": round(i * spw, 3), "end": round((i + 0.85) * spw, 3)} for i, wd in enumerate(ws)]
            elif not narration:
                pcm = np.zeros(int(min_dur * SAMPLE_RATE), dtype=np.float32)
                words = []
            elif offline_silent:
                pcm, words = _synthetic_offline_beat(narration, min_duration_s=min_dur)
            else:
                mp3_path = beats_dir / f"{idx:02d}_{bid}.mp3"
                words = await _synth_beat_edge_tts(narration, voice=voice, rate=rate, out_mp3=mp3_path)
                pcm = _decode_mp3_to_pcm(mp3_path)
                # Trim trailing silence cleanly beyond 0.15s
                if len(pcm) > int(0.3 * SAMPLE_RATE):
                    nonzero = np.where(np.abs(pcm) > 0.004)[0]
                    if len(nonzero) > 0:
                        end_idx = min(len(pcm), int(nonzero[-1] + 0.18 * SAMPLE_RATE))
                        pcm = pcm[:end_idx]

            # Add slight lead-in (0.12s) + pause_after_s so transitions breathe like broadcast explainers
            lead_in = np.zeros(int(0.12 * SAMPLE_RATE), dtype=np.float32)
            shifted_words = [
                {"word": w["word"], "start": round(w["start"] + 0.12, 3), "end": round(w["end"] + 0.12, 3)}
                for w in words
            ]
            combined = np.concatenate([lead_in, pcm])
            target_len = max(len(combined) + int(pause_after * SAMPLE_RATE), int(min_dur * SAMPLE_RATE))
            if len(combined) < target_len:
                combined = np.concatenate([combined, np.zeros(target_len - len(combined), dtype=np.float32)])
            out.append((combined, shifted_words, len(combined) / SAMPLE_RATE))
        return out

    results = asyncio.run(_run_all())

    all_words: list[dict[str, Any]] = []
    for beat, (pcm, words, dur_s) in zip(timed["beats"], results):
        beat["start_s"] = round(cursor_s, 3)
        beat["end_s"] = round(cursor_s + dur_s, 3)
        beat["duration_s"] = round(dur_s, 3)
        global_words = [
            {
                "word": w["word"],
                "start": round(cursor_s + w["start"], 3),
                "end": round(cursor_s + w["end"], 3),
            }
            for w in words
        ]
        beat["words"] = global_words
        all_words.extend(global_words)
        pcm_segments.append(pcm)
        cursor_s += dur_s

    timed["total_duration_s"] = round(cursor_s, 3)
    timed["word_count"] = len(all_words)
    timed["measured_wpm"] = round(len(all_words) / max(0.05, cursor_s / 60.0), 1)
    return timed, pcm_segments


def json_clone(obj: Any) -> Any:
    import json
    return json.loads(json.dumps(obj))
