"""Zero-cost cloud-GPU Chatterbox Multilingual V3 TTS downloader (no local GPU or API key required).

Calls the live Hugging Face ZeroGPU Gradio API (`ResembleAI/Chatterbox-Multilingual-TTS-V3`,
with fallback to `ResembleAI/Chatterbox-Multilingual-TTS`), chunks long narration scripts into
<= 260-char sentences, downloads each WAV clip, stitches them seamlessly into a single 24 kHz
PCM track, and computes accurate per-sentence word timestamps (or feeds into Whisper if installed).
Supports optional `--voice-ref <clip.wav|mp3>` for zero-shot voice cloning in Dutch, Flemish,
English, or any of Chatterbox's 23 supported languages.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from scipy.io import wavfile

from .voice import SAMPLE_RATE, _decode_audio_to_pcm

CHATTERBOX_SPACES = (
    "https://resembleai-chatterbox-multilingual-tts-v3.hf.space",
    "https://resembleai-chatterbox-multilingual-tts.hf.space",
)
VOICE_PRESETS: dict[str, str] = {
    "vlaams_rdh": "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/rdh/medium/samples/speaker_0.mp3",
    "vlaams_flemishguy": "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/flemishguy/medium/samples/speaker_0.mp3",
    "vlaams_nathalie": "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/samples/speaker_0.mp3",
}
SUPPORTED_LANGS = {
    "ar", "da", "de", "el", "en", "es", "fi", "fr", "he", "hi", "it",
    "ja", "ko", "ms", "nl", "no", "pl", "pt", "ru", "sv", "sw", "tr", "zh",
}


def _hf_headers() -> dict[str, str]:
    tok = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_HUB_TOKEN")
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def resolve_voice_ref(voice_ref: str | Path | None, cache_dir: Path) -> Path | None:
    """Resolve either a local audio file path or a built-in preset name (e.g. 'vlaams_rdh')."""
    if not voice_ref:
        return None
    s = str(voice_ref).strip()
    if s in VOICE_PRESETS:
        cache_dir.mkdir(parents=True, exist_ok=True)
        dest = cache_dir / f"{s}_ref.mp3"
        if not (dest.exists() and dest.stat().st_size > 2000):
            r = httpx.get(VOICE_PRESETS[s], follow_redirects=True, timeout=30.0)
            r.raise_for_status()
            dest.write_bytes(r.content)
        return dest
    p = Path(s)
    return p if p.exists() else None


def _chunk_sentences(text: str, max_chars: int = 260) -> list[str]:
    """Split narration into natural sentence chunks <= max_chars (Chatterbox limit is 300 chars)."""
    raw_sents = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks: list[str] = []
    cur = ""
    for s in raw_sents:
        s = s.strip()
        if not s:
            continue
        if len(s) > max_chars:
            # Flush current, split overly long sentence on commas/colons/spaces
            if cur:
                chunks.append(cur)
                cur = ""
            sub_parts = re.split(r"(?<=[,;:])\s+", s)
            sub_cur = ""
            for sp in sub_parts:
                if len(sub_cur) + len(sp) + 1 <= max_chars:
                    sub_cur = f"{sub_cur} {sp}".strip()
                else:
                    if sub_cur:
                        chunks.append(sub_cur)
                    sub_cur = sp[:max_chars]
            if sub_cur:
                chunks.append(sub_cur)
        elif len(cur) + len(s) + 1 <= max_chars:
            cur = f"{cur} {s}".strip()
        else:
            if cur:
                chunks.append(cur)
            cur = s
    if cur:
        chunks.append(cur)
    return chunks


def _call_gradio_sse(base_url: str, endpoint: str, data: list[Any], timeout_s: float = 150.0) -> Any:
    """Invoke a Gradio 5 `/gradio_api/call/<endpoint>` endpoint over plain httpx (uses HF_TOKEN if set)."""
    hdrs = _hf_headers()
    r = httpx.post(f"{base_url}/gradio_api/call/{endpoint}", json={"data": data}, headers=hdrs, timeout=30.0)
    r.raise_for_status()
    event_id = r.json()["event_id"]

    event_type = None
    with httpx.stream("GET", f"{base_url}/gradio_api/call/{endpoint}/{event_id}", headers=hdrs, timeout=timeout_s) as stream:
        for line in stream.iter_lines():
            if line.startswith("event:"):
                event_type = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                payload = line.split(":", 1)[1].strip()
                if event_type == "complete":
                    return json.loads(payload)
                if event_type == "error":
                    raise RuntimeError(f"Chatterbox Gradio error ({endpoint}): {payload}")
    raise RuntimeError(f"Chatterbox Gradio stream ended without 'complete' event ({endpoint})")


def _upload_voice_ref(base_url: str, ref_path: Path) -> dict[str, Any]:
    """Upload a local reference audio clip (5-15s) to the Gradio Space for zero-shot voice cloning."""
    with ref_path.open("rb") as f:
        r = httpx.post(
            f"{base_url}/gradio_api/upload",
            files={"files": (ref_path.name, f, "application/octet-stream")},
            headers=_hf_headers(),
            timeout=45.0,
        )
    r.raise_for_status()
    uploaded = r.json()
    remote_path = uploaded[0] if isinstance(uploaded, list) else uploaded
    return {"path": remote_path, "meta": {"_type": "gradio.FileData"}}


def _weighted_words_for_chunk(chunk_text: str, start_offset_s: float, chunk_dur_s: float) -> list[dict[str, Any]]:
    """Compute character-and-punctuation-weighted word timestamps inside an exact measured sentence clip."""
    ws = re.findall(r"\S+", chunk_text)
    if not ws:
        return []
    weights = [
        max(2.0, len(re.sub(r"[^A-Za-z0-9à-ÿ]", "", w)))
        + (3.0 if w[-1] in ".!?" else (1.5 if w[-1] in ",;:" else 0.0))
        for w in ws
    ]
    total_w = sum(weights) or 1.0
    cur = start_offset_s
    out: list[dict[str, Any]] = []
    for w, wt in zip(ws, weights):
        wd = chunk_dur_s * (wt / total_w)
        out.append({"word": w, "start": round(cur, 3), "end": round(cur + wd * 0.88, 3)})
        cur += wd
    return out


def synth_chatterbox_cloud(
    text: str,
    work_dir: Path,
    language: str = "nl",
    voice_ref: str | Path | None = None,
    exaggeration: float = 0.50,
    temperature: float = 0.70,
    cfgw: float = 0.50,
    seed: int = 42,
    pause_between_chunks_s: float = 0.16,
) -> tuple[np.ndarray, list[dict[str, Any]], Path]:
    """Generate & download full narration via free Chatterbox Multilingual V3 cloud GPU.

    Supports local audio paths OR built-in presets (`vlaams_rdh`, `vlaams_flemishguy`, `vlaams_nathalie`).
    Set `HF_TOKEN` env var (free Hugging Face account) for generous ZeroGPU quota on long scripts.
    Returns `(pcm_24k_float32, chunk_aligned_words, stitched_wav_path)`.
    """
    lang = language.split("-")[0].lower()
    if lang not in SUPPORTED_LANGS:
        lang = "en"

    # Default Dutch/Flemish to clean AN-Vlaams RDH when no explicit voice_ref was given
    ref_spec = voice_ref if voice_ref is not None else ("vlaams_rdh" if lang == "nl" else None)
    resolved_ref = resolve_voice_ref(ref_spec, cache_dir=work_dir.parent / "_voice_refs")

    chunks = _chunk_sentences(text, max_chars=260)
    chunks_dir = work_dir / "chatterbox_chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)

    # Pick first healthy Space and resolve reference audio once
    base_url = CHATTERBOX_SPACES[0]
    ref_obj = None
    is_v3 = True
    last_err: Exception | None = None
    for idx, candidate in enumerate(CHATTERBOX_SPACES):
        try:
            if resolved_ref and resolved_ref.exists():
                ref_obj = _upload_voice_ref(candidate, resolved_ref)
            else:
                res = _call_gradio_sse(candidate, "on_language_change", [lang, None, ""])
                ref_obj = res[0] if isinstance(res, list) and res else None
            base_url = candidate
            is_v3 = idx == 0
            break
        except Exception as exc:
            last_err = exc
            continue
    else:
        raise RuntimeError(f"Could not connect to Chatterbox Multilingual Space: {last_err}")

    pcm_parts: list[np.ndarray] = []
    all_words: list[dict[str, Any]] = []
    pause_pcm = np.zeros(int(pause_between_chunks_s * SAMPLE_RATE), dtype=np.float32)
    cursor_s = 0.0

    for i, chunk in enumerate(chunks):
        chunk_wav = chunks_dir / f"chunk_{i:03d}.wav"
        if not (chunk_wav.exists() and chunk_wav.stat().st_size > 2000):
            # Parameter order differs slightly between V3 and V1 Spaces
            if is_v3:
                args = [chunk, ref_obj, lang, exaggeration, temperature, seed, cfgw]
            else:
                args = [chunk, lang, ref_obj, exaggeration, temperature, seed, cfgw]

            for attempt in range(3):
                try:
                    res = _call_gradio_sse(base_url, "generate_tts_audio", args)
                    wav_info = res[0]
                    wav_url = wav_info["url"] if isinstance(wav_info, dict) else wav_info
                    dl = httpx.get(wav_url, timeout=60.0, follow_redirects=True)
                    dl.raise_for_status()
                    chunk_wav.write_bytes(dl.content)
                    break
                except Exception:
                    if attempt == 2:
                        raise
                    time.sleep(2.0)

        pcm = _decode_audio_to_pcm(chunk_wav)
        # Trim tiny trailing silence > 0.15s for crisp editorial pacing
        peak = np.max(np.abs(pcm)) if len(pcm) else 0.0
        if peak > 1e-4:
            nz = np.where(np.abs(pcm) > peak * 0.015)[0]
            if len(nz):
                end_i = min(len(pcm), int(nz[-1]) + int(0.08 * SAMPLE_RATE))
                start_i = max(0, int(nz[0]) - int(0.03 * SAMPLE_RATE))
                pcm = pcm[start_i:end_i]

        dur_s = len(pcm) / SAMPLE_RATE
        all_words.extend(_weighted_words_for_chunk(chunk, cursor_s, dur_s))
        pcm_parts.append(pcm)
        cursor_s += dur_s
        if i + 1 < len(chunks):
            pcm_parts.append(pause_pcm)
            cursor_s += pause_between_chunks_s

    full_pcm = np.concatenate(pcm_parts) if pcm_parts else np.zeros(SAMPLE_RATE, dtype=np.float32)
    stitched_wav = work_dir / "chatterbox_narration.wav"
    wavfile.write(stitched_wav, SAMPLE_RATE, np.clip(full_pcm * 32767.0, -32768, 32767).astype(np.int16))
    return full_pcm, all_words, stitched_wav
