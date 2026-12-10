"""Gemini 3.8 Flash TTS (`gemini-3.8-flash-tts`) documentary narration engine via Interactions REST API.

Supports:
- Prebuilt studio voices (e.g. `Charon`, `Iapetus`, `Kore`, `Rasalgethi`, `Algieba`)
- Custom Voice Design / Voice Replication IDs (`voice_...` or `voicekey_...`)
- Natural paragraph-grouped chunking so prosody flows smoothly across sentences
- Automatic `.env` / environment `GEMINI_API_KEY` loading (never logs or commits secrets)
- Content-hash chunk caching & exact 1:1 token alignment with `<bookmark/>` cues
"""

from __future__ import annotations

import base64
import hashlib
import io
import math
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

from .chatterbox_tts import _weighted_words_for_chunk
from .piper_tts import PAUSE_TAG_RE, split_prosody_segments
from .voice import SAMPLE_RATE

GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
GEMINI_GENERATE_URL_TMPL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"
GEMINI_TTS_FALLBACK_CHAIN = [
    ("interactions", "gemini-3.8-flash-tts"),
    ("interactions", "gemini-3.8-flash-lite-tts"),
    ("generate", "gemini-3.1-flash-tts-preview"),
    ("generate", "gemini-2.5-flash-preview-tts"),
    ("generate", "gemini-2.5-pro-preview-tts"),
]
_EXHAUSTED_DAILY_MODELS: set[str] = set()
DEFAULT_GEMINI_VOICE = "Iapetus"
DEFAULT_STYLE_BY_LANG = {
    "nl": "Warm, calm, articulate Flemish-Dutch university documentary narrator. Natural everyday conversational intonation, gentle rising inflection on questions, steady clear pace, zero theatrics.",
    "en": "Warm, calm, articulate Vox-style documentary narrator. Natural conversational phrasing, gentle rising inflection on questions, steady clear pace, zero theatrics.",
}


def load_gemini_api_key() -> str:
    """Resolve GEMINI_API_KEY / GOOGLE_API_KEY from environment or gitignored local .env files."""
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = (os.environ.get(env_name) or "").strip()
        if val:
            return val
    for candidate in (Path.cwd() / ".env", Path.cwd() / ".env.local", Path.home() / ".env"):
        if candidate.exists():
            for line in candidate.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
                    cleaned = v.strip().strip('"').strip("'")
                    if cleaned:
                        return cleaned
    raise RuntimeError(
        "GEMINI_API_KEY ontbreekt. Zet `GEMINI_API_KEY=...` in een lokaal `.env`-bestand in de projectmap."
    )


def _resample_to_sr(pcm: np.ndarray, src_sr: int, dst_sr: int = SAMPLE_RATE) -> np.ndarray:
    if src_sr == dst_sr or len(pcm) == 0:
        return pcm.astype(np.float32, copy=False)
    g = math.gcd(dst_sr, src_sr)
    return resample_poly(pcm.astype(np.float32), dst_sr // g, src_sr // g).astype(np.float32)


def _decode_wav_bytes(raw_wav: bytes) -> tuple[np.ndarray, int]:
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sr, arr = wavfile.read(io.BytesIO(raw_wav))
    if arr.ndim > 1:
        arr = arr[:, 0]
    if arr.dtype == np.int16:
        pcm = arr.astype(np.float32) / 32768.0
    elif arr.dtype == np.int32:
        pcm = arr.astype(np.float32) / 2147483648.0
    else:
        pcm = arr.astype(np.float32)
    return pcm, int(sr)


def _pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 24000) -> bytes:
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def synthesize_gemini_clip(
    text: str,
    voice: str = DEFAULT_GEMINI_VOICE,
    style: str | None = None,
    model: str = DEFAULT_GEMINI_TTS_MODEL,
    api_key: str | None = None,
    timeout_s: float = 140.0,
) -> tuple[bytes, int]:
    """Call Gemini TTS (3.8 Flash -> 3.8 Flash-Lite -> 3.1 Flash -> 2.5 Flash -> 2.5 Pro) with voice `Iapetus`."""
    key = api_key or load_gemini_api_key()
    chain = list(GEMINI_TTS_FALLBACK_CHAIN)
    if all(m != model for _, m in chain):
        chain.insert(0, ("interactions", model))

    last_err: Exception | None = None
    for api_kind, cur_model in chain:
        if cur_model in _EXHAUSTED_DAILY_MODELS:
            continue
        for attempt in range(4):
            try:
                if api_kind == "interactions":
                    content_block: dict[str, Any] = {"type": "text", "text": text}
                    if style:
                        content_block["annotations"] = [{"type": "speech_metadata", "style": style}]
                    payload = {
                        "model": cur_model,
                        "input": [{"type": "user_input", "content": [content_block]}],
                        "response_format": {"type": "audio"},
                        "generation_config": {"speech_config": [{"voice": voice}]},
                    }
                    r = httpx.post(
                        GEMINI_INTERACTIONS_URL,
                        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                        json=payload,
                        timeout=timeout_s,
                    )
                else:
                    prompt_txt = (
                        f"Lees de volgende tekst voor als een rustige, heldere Vlaams-Nederlandse documentaireverteller "
                        f"met natuurlijke alledaagse intonatie, zachte vraagtoon bij vraagtekens en kalm tempo (zonder overdreven theatraliteit):\n\n{text}"
                    )
                    payload = {
                        "contents": [{"parts": [{"text": prompt_txt}]}],
                        "generationConfig": {
                            "responseModalities": ["AUDIO"],
                            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
                        },
                    }
                    r = httpx.post(
                        GEMINI_GENERATE_URL_TMPL.format(model=cur_model),
                        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                        json=payload,
                        timeout=timeout_s,
                    )

                if r.status_code == 429:
                    last_err = RuntimeError(f"Gemini TTS HTTP 429 ({cur_model}): {r.text[:260]}")
                    low = r.text.lower()
                    if "per day" in low or "daily" in low or "per_day" in low or "8h" in low:
                        _EXHAUSTED_DAILY_MODELS.add(cur_model)
                        break  # immediately move to next model in fallback chain!
                    m_wait = re.search(r"retry in (\d+(?:\.\d+)?)s", r.text, re.IGNORECASE)
                    wait_s = (float(m_wait.group(1)) + 2.0) if m_wait else (22.0 + attempt * 5.0)
                    time.sleep(min(65.0, wait_s))
                    continue
                if r.status_code == 404:
                    _EXHAUSTED_DAILY_MODELS.add(cur_model)
                    last_err = RuntimeError(f"Gemini TTS HTTP 404 ({cur_model}): {r.text[:200]}")
                    break
                if r.status_code >= 400:
                    raise RuntimeError(f"Gemini TTS HTTP {r.status_code} ({cur_model}): {r.text[:350]}")

                data = r.json()
                if api_kind == "interactions":
                    audio_b64 = None
                    for step in reversed(data.get("steps") or []):
                        if step.get("type") == "model_output":
                            for item in reversed(step.get("content") or []):
                                if item.get("type") == "audio" and item.get("data"):
                                    audio_b64 = item["data"]
                                    break
                        if audio_b64:
                            break
                    if not audio_b64:
                        audio_b64 = (data.get("output_audio") or {}).get("data")
                    if not audio_b64:
                        raise RuntimeError(f"Gemini TTS returned no audio payload: {str(data)[:300]}")
                    wav_bytes = base64.b64decode(audio_b64)
                    _, sr = _decode_wav_bytes(wav_bytes)
                    return wav_bytes, sr
                else:
                    inline = None
                    for cand in data.get("candidates") or []:
                        for part in (cand.get("content") or {}).get("parts") or []:
                            if part.get("inlineData") and part["inlineData"].get("data"):
                                inline = part["inlineData"]
                                break
                        if inline:
                            break
                    if not inline:
                        raise RuntimeError(f"Gemini generateContent TTS returned no audio: {str(data)[:300]}")
                    raw_bytes = base64.b64decode(inline["data"])
                    mime = str(inline.get("mimeType") or "")
                    if raw_bytes[:4] == b"RIFF":
                        wav_bytes = raw_bytes
                    else:
                        m_sr = re.search(r"rate=(\d+)", mime)
                        sr_pcm = int(m_sr.group(1)) if m_sr else 24000
                        wav_bytes = _pcm16_to_wav_bytes(raw_bytes, sample_rate=sr_pcm)
                    _, sr = _decode_wav_bytes(wav_bytes)
                    return wav_bytes, sr
            except Exception as exc:
                last_err = exc
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
    raise last_err or RuntimeError("All Gemini TTS models failed.")


def _group_prosody_chunks(text_with_pauses: str, max_chars: int = 1850) -> list[dict[str, Any]]:
    """Group narration into cohesive 1.5-2.5 min studio takes (~1850 chars) breaking at major zone pauses (>= 0.95s)."""
    segs = split_prosody_segments(text_with_pauses, default_pause_s=0.40)
    groups: list[dict[str, Any]] = []
    cur_sents: list[str] = []
    cur_len = 0

    for seg in segs:
        s = seg["text"].strip()
        p = float(seg.get("pause_after_s", 0.0))
        if cur_sents and (cur_len + len(s) + 1 > max_chars):
            groups.append({"text": " ".join(cur_sents), "pause_after_s": 0.60})
            cur_sents = [s]
            cur_len = len(s)
        else:
            cur_sents.append(s)
            cur_len += len(s) + 1
        # Only split early on major zone transitions (>= 0.95s) when chunk already has substance (>= 900 chars)
        if p >= 0.95 and cur_len >= 900:
            groups.append({"text": " ".join(cur_sents), "pause_after_s": p})
            cur_sents = []
            cur_len = 0

    if cur_sents:
        groups.append({"text": " ".join(cur_sents), "pause_after_s": 0.0})
    return groups


def synth_gemini_tts(
    text_with_pauses: str,
    work_dir: Path,
    language: str = "nl",
    voice_name: str | None = None,
    style: str | None = None,
    model: str = DEFAULT_GEMINI_TTS_MODEL,
) -> tuple[np.ndarray, list[dict[str, Any]], Path, str]:
    """Synthesize full narration with Gemini 3.8 Flash TTS, content-hash caching, and exact 1:1 token sync."""
    lang = language.split("-")[0].lower()
    voice = (voice_name or "").strip()
    if not voice or voice.endswith("Neural") or voice.startswith("nl_BE-") or voice.startswith("en_US-"):
        voice = DEFAULT_GEMINI_VOICE
    eff_style = style or DEFAULT_STYLE_BY_LANG.get(lang, DEFAULT_STYLE_BY_LANG["en"])

    key = load_gemini_api_key()
    seg_dir = work_dir / "gemini_segs"
    seg_dir.mkdir(parents=True, exist_ok=True)
    groups = _group_prosody_chunks(text_with_pauses, max_chars=1850)

    wav_list: list[bytes] = []
    call_times: list[float] = []
    for idx, grp in enumerate(groups):
        chunk_txt = grp["text"]
        sig = hashlib.sha256(f"gem-v2|{model}|{voice}|{eff_style}|{chunk_txt}".encode("utf-8")).hexdigest()[:16]
        wav_file = seg_dir / f"gem_{idx:03d}_{sig}.wav"
        if wav_file.exists() and wav_file.stat().st_size > 1000:
            print(f"[gemini_tts] chunk {idx + 1}/{len(groups)} CACHED ({wav_file.name})", flush=True)
            wav_list.append(wav_file.read_bytes())
        else:
            # Respect Free Tier 3 RPM sliding window strictly so we never trip a 60s 429
            if len(call_times) >= 3:
                wait_s = 63.0 - (time.monotonic() - call_times[-3])
                if wait_s > 0.5:
                    print(f"[gemini_tts] pacing {wait_s:.1f}s (3 RPM window) before chunk {idx + 1}/{len(groups)}...", flush=True)
                    time.sleep(wait_s)
            print(f"[gemini_tts] synthesizing chunk {idx + 1}/{len(groups)} ({len(chunk_txt)} chars)...", flush=True)
            call_times.append(time.monotonic())
            wav_bytes, _ = synthesize_gemini_clip(
                text=chunk_txt, voice=voice, style=eff_style, model=model, api_key=key, timeout_s=150.0
            )
            wav_file.write_bytes(wav_bytes)
            wav_list.append(wav_bytes)

    pcm_parts: list[np.ndarray] = []
    all_words: list[dict[str, Any]] = []
    cursor_s = 0.0

    for grp, wav_bytes in zip(groups, wav_list):
        chunk_txt = grp["text"]

        raw_pcm, src_sr = _decode_wav_bytes(wav_bytes)
        pcm = _resample_to_sr(raw_pcm, src_sr, SAMPLE_RATE)

        # Trim excess leading/trailing silence cleanly
        peak = float(np.max(np.abs(pcm))) if len(pcm) else 0.0
        if peak > 1e-4:
            nz = np.where(np.abs(pcm) > peak * 0.012)[0]
            if len(nz):
                s0 = max(0, int(nz[0]) - int(0.03 * SAMPLE_RATE))
                s1 = min(len(pcm), int(nz[-1]) + int(0.08 * SAMPLE_RATE))
                pcm = pcm[s0:s1]

        dur_s = len(pcm) / SAMPLE_RATE
        all_words.extend(_weighted_words_for_chunk(chunk_txt, cursor_s, dur_s))
        pcm_parts.append(pcm)
        cursor_s += dur_s

        pause_s = float(grp.get("pause_after_s", 0.0))
        if pause_s > 0.01:
            pcm_parts.append(np.zeros(int(pause_s * SAMPLE_RATE), dtype=np.float32))
            cursor_s += pause_s

    full_pcm = np.concatenate(pcm_parts) if pcm_parts else np.zeros(SAMPLE_RATE, dtype=np.float32)
    stitched = work_dir / "gemini_narration.wav"
    wavfile.write(stitched, SAMPLE_RATE, np.clip(full_pcm * 32767.0, -32768, 32767).astype(np.int16))
    return full_pcm, all_words, stitched, voice
