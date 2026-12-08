"""100% original procedural SFX & editorial auto-ducking audio mixer.

Calibrated to empirical 5.1 measurements:
- Voice leads music bed by ~+13.2 dB when speaking
- Music bed active intermittently (~55-60% of runtime) via per-beat on/off/swell/drop
- Breathers/transitions swell music by ~+3 dB
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import imageio_ffmpeg
import numpy as np
from scipy.signal import butter, filtfilt

from .voice import SAMPLE_RATE

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def _bandpass(sig: np.ndarray, low_hz: float, high_hz: float, sr: int = SAMPLE_RATE) -> np.ndarray:
    nyq = 0.5 * sr
    b, a = butter(3, [max(0.001, low_hz / nyq), min(0.99, high_hz / nyq)], btype="band")
    return filtfilt(b, a, sig).astype(np.float32)


def _lowpass(sig: np.ndarray, cutoff_hz: float, sr: int = SAMPLE_RATE) -> np.ndarray:
    nyq = 0.5 * sr
    b, a = butter(3, min(0.99, cutoff_hz / nyq), btype="low")
    return filtfilt(b, a, sig).astype(np.float32)


def synth_sfx(kind: str, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Synthesize crisp, pleasant, 100% original editorial sound cues."""
    rng = np.random.default_rng(42)

    if kind == "whoosh":
        dur = 0.34
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        noise = rng.standard_normal(n).astype(np.float32)
        # Soft pink-ish filtered noise with smooth bell envelope
        lo = _bandpass(noise, 180, 900, sr)
        hi = _bandpass(noise, 700, 2600, sr)
        sweep = np.sin(np.pi * t / dur) ** 1.7
        sig = (lo * (1.0 - t / dur) + hi * (t / dur)) * sweep * 0.28
        return sig.astype(np.float32)

    if kind == "pop":
        dur = 0.14
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        freq = 320.0 + 460.0 * np.exp(-t * 36.0)
        phase = 2.0 * np.pi * np.cumsum(freq) / sr
        env = np.exp(-t * 28.0) * (1.0 - np.exp(-t * 220.0))
        return (np.sin(phase) * env * 0.30).astype(np.float32)

    if kind == "highlighter":
        dur = 0.42
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        noise = rng.standard_normal(n).astype(np.float32)
        felt = _bandpass(noise, 1400, 4200, sr)
        env = np.sin(np.pi * t / dur) ** 0.8 * (0.85 + 0.15 * np.sin(2 * np.pi * 24 * t))
        return (felt * env * 0.16).astype(np.float32)

    if kind == "tick":
        dur = 0.09
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        # Warm wooden marimba/rim click
        sig = (np.sin(2 * np.pi * 880 * t) + 0.45 * np.sin(2 * np.pi * 1760 * t)) * np.exp(-t * 48.0)
        return (sig * 0.24).astype(np.float32)

    if kind == "sting":
        # Warm original academic triad swell (D4 - A4 - E5 - F#5 Rhodes-like chord, zero Vox/Netflix similarity)
        dur = 1.65
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        freqs = [293.66, 440.0, 659.25, 739.99]
        sig = np.zeros(n, dtype=np.float32)
        for i, f in enumerate(freqs):
            delay = i * 0.045
            ti = np.maximum(0.0, t - delay)
            active = (t >= delay).astype(np.float32)
            tone = np.sin(2 * np.pi * f * ti) + 0.25 * np.sin(4 * np.pi * f * ti) * np.exp(-ti * 4.0)
            env = (1.0 - np.exp(-ti * 45.0)) * np.exp(-ti * 2.1) * active
            sig += (tone * env * 0.11).astype(np.float32)
        return sig

    if kind == "chime":
        dur = 1.2
        n = int(dur * sr)
        t = np.linspace(0, dur, n, endpoint=False)
        sig = (
            0.55 * np.sin(2 * np.pi * 523.25 * t)
            + 0.35 * np.sin(2 * np.pi * 783.99 * t)
            + 0.20 * np.sin(2 * np.pi * 1046.5 * t)
        ) * (1.0 - np.exp(-t * 60.0)) * np.exp(-t * 2.8)
        return (sig * 0.18).astype(np.float32)

    return np.zeros(0, dtype=np.float32)


def synth_editorial_music_bed(total_samples: int, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Synthesize a clean, warm, minimalist 96-BPM plucked/Rhodes ambient bed (100% original)."""
    dur_s = total_samples / sr
    t = np.linspace(0, dur_s, total_samples, endpoint=False, dtype=np.float32)
    bed = np.zeros(total_samples, dtype=np.float32)

    bpm = 96.0
    beat_s = 60.0 / bpm
    step_s = beat_s / 2.0  # eighth notes
    # Subtle 4-bar minor/major-7th documentary progression: Dm9 -> Bbmaj7 -> Fmaj7 -> Asus4
    chords = [
        [146.83, 220.00, 261.63, 329.63],
        [116.54, 174.61, 220.00, 293.66],
        [174.61, 220.00, 261.63, 329.63],
        [110.00, 164.81, 220.00, 293.66],
    ]
    bar_s = beat_s * 4.0

    # Gentle muted pulse plucks
    n_steps = int(dur_s / step_s) + 1
    for step in range(n_steps):
        t0 = step * step_s
        idx0 = int(t0 * sr)
        if idx0 >= total_samples:
            break
        chord = chords[(step // 8) % len(chords)]
        note_hz = chord[step % len(chord)]
        # Soft accent pattern (skip some off-beats for breathing space)
        vel = 0.065 if (step % 4 == 0) else (0.04 if (step % 2 == 0) else 0.022)
        note_len = min(int(0.55 * sr), total_samples - idx0)
        tn = np.linspace(0, note_len / sr, note_len, endpoint=False, dtype=np.float32)
        pluck = (np.sin(2 * np.pi * note_hz * tn) + 0.18 * np.sin(4 * np.pi * note_hz * tn)) * (
            (1.0 - np.exp(-tn * 90.0)) * np.exp(-tn * 5.2)
        )
        bed[idx0 : idx0 + note_len] += pluck * vel

    # Soft warm pad root underneath
    for bar in range(int(dur_s / bar_s) + 1):
        idx0 = int(bar * bar_s * sr)
        if idx0 >= total_samples:
            break
        root = chords[bar % len(chords)][0] * 0.5
        seg_len = min(int(bar_s * sr), total_samples - idx0)
        tb = np.linspace(0, seg_len / sr, seg_len, endpoint=False, dtype=np.float32)
        env = np.sin(np.pi * tb / (seg_len / sr)) ** 0.4
        bed[idx0 : idx0 + seg_len] += np.sin(2 * np.pi * root * tb) * env * 0.045

    return _lowpass(bed, 2400.0, sr)


def mix_audio_track(
    timed_storyboard: dict[str, Any],
    beat_pcm_list: list[np.ndarray],
    out_dir: Path,
) -> tuple[Path, Path]:
    """Mix voiceover + procedural SFX + intermittent auto-ducked music bed -> (wav_path, mp3_path)."""
    voice_track = np.concatenate(beat_pcm_list) if beat_pcm_list else np.zeros(SAMPLE_RATE * 3, dtype=np.float32)
    total_samples = len(voice_track)

    # Normalize voice track gently to ~ -14 LUFS proxy (RMS ~ 0.16)
    v_active = voice_track[np.abs(voice_track) > 0.01]
    if v_active.size > 1000:
        v_rms = float(np.sqrt(np.mean(v_active ** 2)))
        if v_rms > 1e-4:
            voice_track = np.clip(voice_track * (0.16 / v_rms), -0.95, 0.95)

    # Build music gain envelope matching empirical rules (+13.2dB voice lead => bed ~0.22x voice RMS, +3dB on swell)
    bed_raw = synth_editorial_music_bed(total_samples)
    bed_rms = float(np.sqrt(np.mean(bed_raw ** 2) + 1e-9))
    if bed_rms > 1e-5:
        # Base bed level ~ -13.2 dB below voice RMS (0.16 * 10^(-13.2/20) ~= 0.035)
        bed_raw = bed_raw * (0.036 / bed_rms)

    env = np.zeros(total_samples, dtype=np.float32)
    for beat in timed_storyboard["beats"]:
        i0 = int(beat["start_s"] * SAMPLE_RATE)
        i1 = min(total_samples, int(beat["end_s"] * SAMPLE_RATE))
        if i1 <= i0:
            continue
        mode = beat.get("music", "on")
        if mode == "on":
            env[i0:i1] = 1.0
        elif mode == "swell":
            env[i0:i1] = 1.42  # ~ +3.0 dB swell matching measured 2.85 dB breather lift
        elif mode == "drop":
            # Crisp 0.18s drop-out for emphasis
            drop_len = min(i1 - i0, int(0.18 * SAMPLE_RATE))
            env[i0 : i0 + drop_len] = np.linspace(0.6, 0.0, drop_len, dtype=np.float32)
            env[i0 + drop_len : i1] = 0.0
        else:
            env[i0:i1] = 0.0

    # Smooth envelope transitions (0.22s moving average)
    smooth_win = int(0.22 * SAMPLE_RATE)
    if smooth_win > 1 and total_samples > smooth_win:
        kernel = np.ones(smooth_win, dtype=np.float32) / smooth_win
        env = np.convolve(env, kernel, mode="same")

    # Gentle dynamic voice ducking on top of beat-level envelope
    v_abs = np.abs(voice_track)
    duck_win = int(0.15 * SAMPLE_RATE)
    if total_samples > duck_win:
        v_env = np.convolve(v_abs, np.ones(duck_win, dtype=np.float32) / duck_win, mode="same")
        voice_is_loud = np.clip(v_env / 0.05, 0.0, 1.0)
        # When narrator pauses inside an "on" beat, allow subtle +2.5 dB lift
        env = env * (1.32 - 0.32 * voice_is_loud)

    bed_track = bed_raw * env

    # Layer procedural SFX on beat starts
    sfx_track = np.zeros(total_samples, dtype=np.float32)
    for beat in timed_storyboard["beats"]:
        sfx_kind = beat.get("sfx", "none")
        if not sfx_kind or sfx_kind == "none":
            continue
        clip = synth_sfx(sfx_kind)
        if clip.size == 0:
            continue
        # Offset highlighter slightly into the beat so it syncs with the visual sweep
        offset_s = 0.55 if sfx_kind == "highlighter" else 0.04
        idx0 = int((beat["start_s"] + offset_s) * SAMPLE_RATE)
        if idx0 < total_samples:
            end_i = min(total_samples, idx0 + clip.size)
            sfx_track[idx0:end_i] += clip[: end_i - idx0] * 0.72

    mix = voice_track + bed_track + sfx_track
    peak = float(np.max(np.abs(mix)) + 1e-9)
    if peak > 0.92:
        mix = mix * (0.92 / peak)

    out_dir.mkdir(parents=True, exist_ok=True)
    wav_path = out_dir / "audio.wav"
    mp3_path = out_dir / "audio.mp3"

    # Write 16-bit PCM WAV via scipy
    from scipy.io import wavfile

    wav_i16 = np.clip(mix * 32767.0, -32768, 32767).astype(np.int16)
    wavfile.write(str(wav_path), SAMPLE_RATE, wav_i16)

    # Encode clean 192kbps MP3 for web player
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(wav_path),
            "-codec:a", "libmp3lame", "-b:a", "192k",
            str(mp3_path),
        ],
        check=True,
    )
    return wav_path, mp3_path
