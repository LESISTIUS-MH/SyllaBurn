"""Render interactive HTML player and deterministic 1080p MP4 video."""

from __future__ import annotations

import base64
import concurrent.futures
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import imageio_ffmpeg

from .themes import get_theme

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "stage.html"


def _find_chromium_executable() -> str | None:
    """Locate a headless Chromium-compatible executable (Playwright Chromium, Chrome, Edge, or Opera)."""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            exe = p.chromium.executable_path
            if exe and os.path.exists(exe):
                return exe
    except Exception:
        pass

    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Opera\opera.exe"),
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def build_interactive_player(
    timed_storyboard: dict[str, Any],
    mp3_path: Path,
    out_dir: Path,
    embed_audio: bool = True,
) -> Path:
    """Build standalone interactive 60fps HTML explainer player."""
    html_tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    theme = get_theme(timed_storyboard.get("theme", "charcoal_lab"))

    payload = {
        "storyboard": timed_storyboard,
        "theme": theme,
        "audioSrc": (
            "data:audio/mpeg;base64," + base64.b64encode(mp3_path.read_bytes()).decode("ascii")
            if embed_audio and mp3_path.exists()
            else mp3_path.name
        ),
    }
    payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    rendered = html_tpl.replace("__CHAPTER_EXPLAINED_PAYLOAD__", payload_json)

    out_dir.mkdir(parents=True, exist_ok=True)
    player_path = out_dir / "player.html"
    player_path.write_text(rendered, encoding="utf-8")
    return player_path


def _render_frame_chunk(
    url: str,
    exe: str,
    start_frame: int,
    end_frame: int,
    fps: int,
    width: int,
    height: int,
    out_chunk_mp4: Path,
) -> Path:
    """Render frames [start_frame, end_frame) in a dedicated headless Chromium worker to a silent H.264 chunk."""
    from playwright.sync_api import sync_playwright

    ff_cmd = [
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "-",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        str(out_chunk_mp4),
    ]
    with sync_playwright() as p:
        launch_kwargs: dict[str, Any] = {
            "headless": True,
            "args": ["--disable-gpu-sandbox", "--no-sandbox", "--force-device-scale-factor=1"],
        }
        if not (p.chromium.executable_path and os.path.exists(p.chromium.executable_path)):
            launch_kwargs["executable_path"] = exe

        browser = p.chromium.launch(**launch_kwargs)
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.goto(url, wait_until="load")
        page.wait_for_function("() => window.__STAGE_READY === true", timeout=20000)

        ff_proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
        assert ff_proc.stdin is not None
        try:
            for frame_idx in range(start_frame, end_frame):
                t = frame_idx / fps
                page.evaluate("(t) => window.renderAtTime(t)", t)
                jpg_bytes = page.screenshot(type="jpeg", quality=92)
                ff_proc.stdin.write(jpg_bytes)
            ff_proc.stdin.close()
            rc = ff_proc.wait()
            if rc != 0:
                raise RuntimeError(f"ffmpeg chunk exited with code {rc}")
        finally:
            browser.close()
    return out_chunk_mp4


def render_mp4(
    player_path: Path,
    wav_path: Path,
    total_duration_s: float,
    out_mp4: Path,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    workers: int = 4,
) -> Path:
    """Render deterministic frame-accurate 1080p MP4 via parallel Playwright Chromium workers -> ffmpeg."""
    exe = _find_chromium_executable()
    if not exe:
        raise RuntimeError(
            "No Chromium browser found for MP4 rendering. Run `python -m playwright install chromium` once, "
            f"or open the generated interactive player directly in any browser: {player_path}"
        )

    total_frames = max(1, int(round(total_duration_s * fps)))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    url = player_path.resolve().as_uri() + "?render=1"

    # Use parallel Chromium workers for clips >= 120 frames (4-5x faster on long chapters)
    n_workers = max(1, min(workers, os.cpu_count() or 4, total_frames // 90))
    if n_workers <= 1:
        from playwright.sync_api import sync_playwright

        ff_cmd = [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "-",
            "-i", str(wav_path),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            "-shortest",
            str(out_mp4),
        ]
        with sync_playwright() as p:
            launch_kwargs: dict[str, Any] = {
                "headless": True,
                "args": ["--disable-gpu-sandbox", "--no-sandbox", "--force-device-scale-factor=1"],
            }
            if not (p.chromium.executable_path and os.path.exists(p.chromium.executable_path)):
                launch_kwargs["executable_path"] = exe

            browser = p.chromium.launch(**launch_kwargs)
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
            page.goto(url, wait_until="load")
            page.wait_for_function("() => window.__STAGE_READY === true", timeout=20000)

            ff_proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
            assert ff_proc.stdin is not None
            try:
                for frame_idx in range(total_frames):
                    t = frame_idx / fps
                    page.evaluate("(t) => window.renderAtTime(t)", t)
                    jpg_bytes = page.screenshot(type="jpeg", quality=92)
                    ff_proc.stdin.write(jpg_bytes)
                ff_proc.stdin.close()
                rc = ff_proc.wait()
                if rc != 0:
                    raise RuntimeError(f"ffmpeg exited with code {rc}")
            finally:
                browser.close()
        return out_mp4

    # Parallel chunked capture -> lossless video concat + audio mux
    chunk_size = math.ceil(total_frames / n_workers)
    ranges = [
        (i * chunk_size, min(total_frames, (i + 1) * chunk_size))
        for i in range(n_workers)
        if i * chunk_size < total_frames
    ]
    with tempfile.TemporaryDirectory(prefix="ce_chunks_") as td:
        td_path = Path(td)
        chunk_paths: list[Path] = [td_path / f"chunk_{i:02d}.mp4" for i in range(len(ranges))]
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(ranges)) as pool:
            futs = [
                pool.submit(_render_frame_chunk, url, exe, s, e, fps, width, height, cp)
                for (s, e), cp in zip(ranges, chunk_paths)
            ]
            for f in futs:
                f.result()

        concat_txt = td_path / "concat.txt"
        concat_txt.write_text(
            "\n".join(f"file '{cp.as_posix()}'" for cp in chunk_paths) + "\n",
            encoding="utf-8",
        )
        mux_cmd = [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-i", str(wav_path),
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            "-shortest",
            str(out_mp4),
        ]
        subprocess.run(mux_cmd, check=True)

    return out_mp4
