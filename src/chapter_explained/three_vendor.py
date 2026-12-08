"""Fetch and cache Three.js (UMD build) for 100% offline/file://-safe HD 3D CD shelf players."""

from __future__ import annotations

from pathlib import Path
import httpx

THREE_VERSION = "0.147.0"
THREE_CDN_URL = f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}/build/three.min.js"
CACHE_DIR = Path.home() / ".cache" / "chapter_explained" / f"three-{THREE_VERSION}"


def ensure_three_bundle(cache_dir: Path = CACHE_DIR) -> str:
    """Return Three.js minified JS source (cached locally for offline & file:// safety)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    local = cache_dir / "three.min.js"
    if not local.exists() or local.stat().st_size < 100_000:
        resp = httpx.get(THREE_CDN_URL, follow_redirects=True, timeout=30.0)
        resp.raise_for_status()
        local.write_text(resp.text, encoding="utf-8")
    return local.read_text(encoding="utf-8")
