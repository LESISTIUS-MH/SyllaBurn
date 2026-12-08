"""100% local, zero-quota, CPU-fast Piper ONNX neural TTS engine.

Default Flemish voice: `nl_BE-rdh-medium` (clean AN-Vlaams, zero API keys, zero cloud limits).
Auto-downloads the requested `.onnx` + `.onnx.json` voice model into `assets_cache/piper_voices/`,
caches the loaded ONNX session across multi-act episodes, synthesizes sentence-by-sentence with
natural editorial breath pauses, resamples cleanly to 24 kHz, and emits accurate per-sentence
word timestamps for GSAP choreography cues.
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

_VOICE_CACHE: dict[str, Any] = {}


def resolve_piper_model(voice_name: str | None, language: str = "nl", cache_dir: Path | None = None) -> tuple[Path, str]:
    """Resolve and download (if needed) a local Piper ONNX model file."""
    lang = language.split("-")[0].lower()
    default_name = "nl_BE-rdh-medium" if lang == "nl" else "en_US-ryan-medium"
    requested = (voice_name or "").strip()

    # Ignore edge-tts voice names (e.g. nl-BE-ArnaudNeural) and map to default Piper voice
    if not requested or requested.endswith("Neural"):
        requested = default_name

    # Local path override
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
    length_scale: float = 1.03,
    pause_between_sentences_s: float = 0.22,
) -> tuple[np.ndarray, list[dict[str, Any]], Path, str]:
    """Synthesize full narration locally on CPU via Piper ONNX with exact sentence timing.

    Returns `(pcm_24k_float32, sentence_aligned_words, stitched_wav_path, canonical_voice_name)`.
    """
    from piper_tts.config import SynthesisConfig

    onnx_path, canonical = resolve_piper_model(voice_name, language=language)
    work_dir.mkdir(parents=True, exist_ok=True)
    stitched_wav = work_dir / "piper_narration.wav"
    cache_meta = work_dir / "piper_narration.meta.json"
    sig = hashlib.sha256(
        f"{canonical}|{length_scale}|{pause_between_sentences_s}|{text}".encode("utf-8")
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
    syn_cfg = SynthesisConfig(length_scale=length_scale, normalize_audio=True)

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    if not sentences:
        sentences = [text.strip() or "."]

    pcm_parts: list[np.ndarray] = []
    all_words: list[dict[str, Any]] = []
    pause_pcm = np.zeros(int(pause_between_sentences_s * SAMPLE_RATE), dtype=np.float32)
    cursor_s = 0.0

    for idx, sent in enumerate(sentences):
        sent_chunks: list[np.ndarray] = []
        src_sr = 22050
        for ch in voice.synthesize(sent, syn_config=syn_cfg):
            src_sr = int(ch.sample_rate)
            arr = np.asarray(ch.audio_float_array, dtype=np.float32)
            if len(arr):
                sent_chunks.append(arr)

        if sent_chunks:
            raw = np.concatenate(sent_chunks)
            pcm = _resample_to_24k(raw, src_sr)
        else:
            pcm = np.zeros(int(0.3 * SAMPLE_RATE), dtype=np.float32)

        # Trim excessive leading/trailing silence while preserving soft natural decay
        peak = float(np.max(np.abs(pcm))) if len(pcm) else 0.0
        if peak > 1e-4:
            nz = np.where(np.abs(pcm) > peak * 0.012)[0]
            if len(nz):
                start_i = max(0, int(nz[0]) - int(0.025 * SAMPLE_RATE))
                end_i = min(len(pcm), int(nz[-1]) + int(0.06 * SAMPLE_RATE))
                pcm = pcm[start_i:end_i]

        dur_s = len(pcm) / SAMPLE_RATE
        all_words.extend(_weighted_words_for_chunk(sent, cursor_s, dur_s))
        pcm_parts.append(pcm)
        cursor_s += dur_s

        if idx + 1 < len(sentences):
            pcm_parts.append(pause_pcm)
            cursor_s += pause_between_sentences_s

    full_pcm = np.concatenate(pcm_parts) if pcm_parts else np.zeros(SAMPLE_RATE, dtype=np.float32)
    wavfile.write(stitched_wav, SAMPLE_RATE, np.clip(full_pcm * 32767.0, -32768, 32767).astype(np.int16))
    cache_meta.write_text(json.dumps({"sig": sig, "words": all_words}, ensure_ascii=False), encoding="utf-8")
    return full_pcm, all_words, stitched_wav, canonical
