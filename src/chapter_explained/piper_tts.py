"""100% local, zero-quota, CPU-fast Piper ONNX neural TTS engine with documentary prosody & beat pauses.

Default Flemish voice: `nl_BE-rdh-medium` (clean AN-Vlaams, zero API keys, zero cloud limits).
Supports inline `<pause s="0.8"/>` / `<break time="0.8s"/>` silence tags and sentence-aware
documentary pacing (slower cadence, expressive noise scales, longer pauses after questions & punchlines).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

from .assets import DEFAULT_CACHE_DIR
from .chatterbox_tts import _weighted_words_for_chunk
from .voice import SAMPLE_RATE

HF_PIPER_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"

PIPER_VOICES: dict[str, str] = {
    "nl_BE-rdh-medium": f"{HF_PIPER_BASE}/nl/nl_BE/rdh/medium/nl_BE-rdh-medium",
    "vlaams_rdh": f"{HF_PIPER_BASE}/nl/nl_BE/rdh/medium/nl_BE-rdh-medium",
    "nl_BE-nathalie-medium": f"{HF_PIPER_BASE}/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium",
    "vlaams_nathalie": f"{HF_PIPER_BASE}/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium",
    "nl_BE-flemishguy-medium": f"{HF_PIPER_BASE}/nl/nl_BE/flemishguy/medium/nl_BE-flemishguy-medium",
    "vlaams_flemishguy": f"{HF_PIPER_BASE}/nl/nl_BE/flemishguy/medium/nl_BE-flemishguy-medium",
    "en_US-ryan-medium": f"{HF_PIPER_BASE}/en/en_US/ryan/medium/en_US-ryan-medium",
}

PAUSE_TAG_RE = re.compile(
    r"<(?:pause|break)\s+(?:s|time)=['\"]?(\d+(?:\.\d+)?)s?['\"]?\s*/?>",
    re.IGNORECASE,
)

_VOICE_CACHE: dict[str, Any] = {}


def split_prosody_segments(text: str, default_pause_s: float = 0.46) -> list[dict[str, Any]]:
    """Split narration into sentence/beat segments with expressive cadence metadata and trailing pauses."""
    raw = text.strip()
    if not raw:
        return [{"text": ".", "kind": "statement", "pause_after_s": 0.0}]

    # First split on explicit <pause s="..."/> or <break time="...s"/> tags
    parts: list[tuple[str, float | None]] = []
    pos = 0
    for m in PAUSE_TAG_RE.finditer(raw):
        seg = raw[pos : m.start()].strip()
        p_sec = max(0.15, min(3.0, float(m.group(1))))
        if seg:
            parts.append((seg, p_sec))
        elif parts:
            prev_txt, prev_p = parts[-1]
            parts[-1] = (prev_txt, max(prev_p or 0.0, p_sec))
        pos = m.end()
    tail = raw[pos:].strip()
    if tail:
        parts.append((tail, None))

    segments: list[dict[str, Any]] = []
    for chunk_txt, explicit_pause in parts:
        sents = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", chunk_txt) if s.strip()]
        for i, sent in enumerate(sents):
            is_last_in_chunk = i == len(sents) - 1
            word_cnt = len(re.findall(r"\S+", sent))
            if sent.endswith("?"):
                kind = "question"
                auto_pause = max(default_pause_s, 0.72)
            elif sent.endswith("!") or (word_cnt <= 6 and sent.endswith(".")):
                kind = "emphasis"
                auto_pause = max(default_pause_s, 0.62)
            elif sent.endswith("...") or sent.endswith("…"):
                kind = "suspense"
                auto_pause = max(default_pause_s, 0.68)
            else:
                kind = "statement"
                auto_pause = default_pause_s

            pause_after = explicit_pause if (is_last_in_chunk and explicit_pause is not None) else auto_pause
            segments.append({"text": sent, "kind": kind, "pause_after_s": float(pause_after)})

    if segments:
        segments[-1]["pause_after_s"] = 0.0
    return segments


def resolve_piper_model(voice_name: str | None, language: str = "nl", cache_dir: Path | None = None) -> tuple[Path, str]:
    """Resolve and download (if needed) a local Piper ONNX model file."""
    lang = language.split("-")[0].lower()
    default_name = "nl_BE-rdh-medium" if lang == "nl" else "en_US-ryan-medium"
    requested = (voice_name or "").strip()

    if not requested or requested.endswith("Neural"):
        requested = default_name

    p = Path(requested)
    if p.exists() and p.suffix == ".onnx":
        return p, p.stem

    base_url = PIPER_VOICES.get(requested) or PIPER_VOICES[default_name]
    canonical = base_url.rsplit("/", 1)[-1]
    vdir = cache_dir or (DEFAULT_CACHE_DIR / "piper_voices")
    vdir.mkdir(parents=True, exist_ok=True)

    onnx_path = vdir / f"{canonical}.onnx"
    json_path = vdir / f"{canonical}.onnx.json"

    for suffix, dest in ((".onnx.json", json_path), (".onnx", onnx_path)):
        if not (dest.exists() and dest.stat().st_size > 1000):
            r = httpx.get(f"{base_url}{suffix}", follow_redirects=True, timeout=120.0)
            r.raise_for_status()
            dest.write_bytes(r.content)

    return onnx_path, canonical


def _load_piper_voice(onnx_path: Path) -> Any:
    key = str(onnx_path.resolve())
    if key not in _VOICE_CACHE:
        from piper_tts.voice import PiperVoice

        _VOICE_CACHE[key] = PiperVoice.load(str(onnx_path))
    return _VOICE_CACHE[key]


def _resample_to_24k(audio: np.ndarray, src_sr: int) -> np.ndarray:
    if src_sr == SAMPLE_RATE or len(audio) == 0:
        return audio.astype(np.float32, copy=False)
    g = math.gcd(SAMPLE_RATE, src_sr)
    up = SAMPLE_RATE // g
    down = src_sr // g
    return resample_poly(audio.astype(np.float32), up, down).astype(np.float32)


def synth_piper_local(
    text: str,
    work_dir: Path,
    language: str = "nl",
    voice_name: str | None = None,
    length_scale: float = 1.30,
    pause_between_sentences_s: float = 0.48,
) -> tuple[np.ndarray, list[dict[str, Any]], Path, str]:
    """Synthesize full narration locally on CPU via Piper ONNX with documentary prosody & beat pauses.

    Returns `(pcm_24k_float32, sentence_aligned_words, stitched_wav_path, canonical_voice_name)`.
    """
    from piper_tts.config import SynthesisConfig

    onnx_path, canonical = resolve_piper_model(voice_name, language=language)
    work_dir.mkdir(parents=True, exist_ok=True)
    stitched_wav = work_dir / "piper_narration.wav"
    cache_meta = work_dir / "piper_narration.meta.json"
    sig = hashlib.sha256(
        f"v2-prosody|{canonical}|{length_scale}|{pause_between_sentences_s}|{text}".encode("utf-8")
    ).hexdigest()
    if stitched_wav.exists() and cache_meta.exists():
        try:
            meta = json.loads(cache_meta.read_text(encoding="utf-8"))
            if meta.get("sig") == sig and meta.get("words"):
                sr, arr = wavfile.read(stitched_wav)
                if sr == SAMPLE_RATE and len(arr) > 0:
                    pcm_cached = (arr.astype(np.float32) / 32768.0) if arr.dtype == np.int16 else arr.astype(np.float32)
                    return pcm_cached, meta["words"], stitched_wav, canonical
        except Exception:
            pass

    voice = _load_piper_voice(onnx_path)
    segments = split_prosody_segments(text, default_pause_s=pause_between_sentences_s)

    pcm_parts: list[np.ndarray] = []
    all_words: list[dict[str, Any]] = []
    cursor_s = 0.0

    for seg in segments:
        sent = seg["text"]
        kind = seg["kind"]
        if kind == "question":
            cfg = SynthesisConfig(length_scale=length_scale * 1.05, noise_scale=0.86, noise_w_scale=0.96, normalize_audio=True)
            gain = 1.03
        elif kind == "emphasis":
            cfg = SynthesisConfig(length_scale=length_scale * 1.09, noise_scale=0.84, noise_w_scale=0.94, normalize_audio=True)
            gain = 1.12
        elif kind == "suspense":
            cfg = SynthesisConfig(length_scale=length_scale * 1.10, noise_scale=0.80, noise_w_scale=0.90, normalize_audio=True)
            gain = 0.94
        else:
            cfg = SynthesisConfig(length_scale=length_scale, noise_scale=0.76, noise_w_scale=0.88, normalize_audio=True)
            gain = 1.00

        sent_chunks: list[np.ndarray] = []
        src_sr = 22050
        for ch in voice.synthesize(sent, syn_config=cfg):
            src_sr = int(ch.sample_rate)
            arr = np.asarray(ch.audio_float_array, dtype=np.float32)
            if len(arr):
                sent_chunks.append(arr)

        if sent_chunks:
            raw = np.concatenate(sent_chunks)
            pcm = _resample_to_24k(raw, src_sr)
        else:
            pcm = np.zeros(int(0.3 * SAMPLE_RATE), dtype=np.float32)

        peak = float(np.max(np.abs(pcm))) if len(pcm) else 0.0
        if peak > 1e-4:
            nz = np.where(np.abs(pcm) > peak * 0.012)[0]
            if len(nz):
                start_i = max(0, int(nz[0]) - int(0.03 * SAMPLE_RATE))
                end_i = min(len(pcm), int(nz[-1]) + int(0.08 * SAMPLE_RATE))
                pcm = pcm[start_i:end_i]
            if gain != 1.0:
                pcm = np.tanh(pcm * gain * 1.05) / 1.05

        dur_s = len(pcm) / SAMPLE_RATE
        all_words.extend(_weighted_words_for_chunk(sent, cursor_s, dur_s))
        pcm_parts.append(pcm)
        cursor_s += dur_s

        pause_s = float(seg.get("pause_after_s", 0.0))
        if pause_s > 0.01:
            pcm_parts.append(np.zeros(int(pause_s * SAMPLE_RATE), dtype=np.float32))
            cursor_s += pause_s

    full_pcm = np.concatenate(pcm_parts) if pcm_parts else np.zeros(SAMPLE_RATE, dtype=np.float32)
    wavfile.write(stitched_wav, SAMPLE_RATE, np.clip(full_pcm * 32767.0, -32768, 32767).astype(np.int16))
    cache_meta.write_text(json.dumps({"sig": sig, "words": all_words}, ensure_ascii=False), encoding="utf-8")
    return full_pcm, all_words, stitched_wav, canonical
