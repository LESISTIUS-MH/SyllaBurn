"""Fetch, cache, and inline the free GSAP 3.13 full plugin suite (DrawSVG, MotionPath, MorphSVG, CustomEase/Bounce/Wiggle)."""

from __future__ import annotations

from pathlib import Path
import requests

GSAP_VERSION = "3.13.0"
CDN_BASE = f"https://cdn.jsdelivr.net/npm/gsap@{GSAP_VERSION}/dist"

PLUGINS = [
    "gsap.min.js",
    "DrawSVGPlugin.min.js",
    "MotionPathPlugin.min.js",
    "MorphSVGPlugin.min.js",
    "CustomEase.min.js",
    "CustomBounce.min.js",
    "CustomWiggle.min.js",
]

CACHE_DIR = Path.home() / ".cache" / "chapter_explained" / f"gsap-{GSAP_VERSION}"


def ensure_gsap_bundle(cache_dir: Path = CACHE_DIR) -> str:
    """Return a single concatenated JS string with GSAP 3.13 + free plugins + plugin registration."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    parts: list[str] = []
    for fname in PLUGINS:
        local = cache_dir / fname
        if not local.exists() or local.stat().st_size < 1000:
            url = f"{CDN_BASE}/{fname}"
            resp = requests.get(url, timeout=20)
            resp.raise_for_status()
            local.write_text(resp.text, encoding="utf-8")
        parts.append(f"/* === {fname} === */\n" + local.read_text(encoding="utf-8"))

    parts.append(
        "\n/* Register GSAP 3.13 free plugins */\n"
        "gsap.registerPlugin(DrawSVGPlugin, MotionPathPlugin, MorphSVGPlugin, CustomEase, CustomBounce, CustomWiggle);\n"
    )
    return "\n".join(parts)
