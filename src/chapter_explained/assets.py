"""Open-source visual asset database resolver for Chapter Explained.

Replaces hand-typed LLM programmer-art SVGs with real, copyright-clean assets:
- Vectors (200,000+ SVGs): Iconify API (`https://api.iconify.design`) spanning
  `game-icons`, `openmoji`, `tabler`, `ph`, `lucide`, `circle-flags`, `line-md`, etc.
- Archival photos & prints (CC0 / CC): Wikimedia Commons API & Openverse API
- Editorial treatments (Pillow): duotone color-grading, vintage newsprint/halftone,
  and torn-paper cutout frames with soft drop shadows.
- Disk caching in `_assets_cache/` so scenes render offline after first fetch.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from scipy import ndimage
import importlib.util

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_DIR = REPO_ROOT / "assets_cache"
USER_AGENT = "ChapterExplained/0.2 (https://github.com/chapter-explained; educational-editorial-video)"
DEFAULT_ICON_PREFIXES = (
    "game-icons",
    "ph",
    "tabler",
    "openmoji",
    "circle-flags",
    "lucide",
    "fluent-emoji-flat",
    "mdi",
    "line-md",
)


def _slug(text: str) -> str:
    h = hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "_", text).strip("_")[:40]
    return f"{clean}_{h}"


def _parse_hex_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _extract_svg_parts(raw_svg: str) -> dict[str, Any]:
    """Extract viewBox and inner SVG markup cleanly for embedding inside `#cam`."""
    vb_m = re.search(r'viewBox="([^"]+)"', raw_svg)
    view_box = vb_m.group(1) if vb_m else "0 0 24 24"
    # Strip outer <svg ...> ... </svg>
    inner = re.sub(r"^.*?<svg[^>]*>", "", raw_svg, count=1, flags=re.S)
    inner = re.sub(r"</svg>\s*$", "", inner, count=1, flags=re.S).strip()
    # Remove any embedded <script> for safety
    inner = re.sub(r"<script\b[^>]*>.*?</script>", "", inner, flags=re.S | re.I)
    return {"viewBox": view_box, "inner": inner}


def search_iconify(query: str, limit: int = 12, prefixes: tuple[str, ...] | None = None) -> list[str]:
    """Search Iconify's 200,000+ open-source SVG database by keyword."""
    params: dict[str, Any] = {"query": query, "limit": max(1, min(limit, 64))}
    if prefixes:
        params["prefixes"] = ",".join(prefixes)
    r = httpx.get(
        "https://api.iconify.design/search",
        params=params,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
        timeout=15.0,
    )
    r.raise_for_status()
    return list(r.json().get("icons", []))


def fetch_iconify_svg(
    icon_or_query: str,
    color: str | None = None,
    prefixes: tuple[str, ...] = DEFAULT_ICON_PREFIXES,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Fetch a real SVG icon/illustration from Iconify (by exact `prefix:name` or search query)."""
    cache_key = _slug(f"iconify_{icon_or_query}_{color or 'orig'}")
    if cache_dir:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file = cache_dir / f"{cache_key}.json"
        if cache_file.exists():
            return json.loads(cache_file.read_text(encoding="utf-8"))

    icon_id = icon_or_query.strip()
    if ":" not in icon_id:
        hits = search_iconify(icon_id, limit=20, prefixes=prefixes)
        if not hits:
            hits = search_iconify(icon_id, limit=12, prefixes=None)
        if not hits:
            raise ValueError(f"No Iconify SVG found for query '{icon_or_query}'")
        # Prefer earlier prefixes in `prefixes` list
        rank = {p: i for i, p in enumerate(prefixes)}
        hits.sort(key=lambda ic: rank.get(ic.split(":", 1)[0], 999))
        icon_id = hits[0]

    prefix, name = icon_id.split(":", 1)
    url = f"https://api.iconify.design/{prefix}/{name}.svg"
    params = {"color": color} if color else {}
    r = httpx.get(url, params=params, headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=15.0)
    r.raise_for_status()
    raw_svg = r.text
    parts = _extract_svg_parts(raw_svg)
    result = {
        "kind": "svg",
        "source": f"iconify:{icon_id}",
        "icon_id": icon_id,
        "viewBox": parts["viewBox"],
        "inner": parts["inner"],
        "raw_svg": raw_svg,
        "svg": raw_svg,
    }
    if cache_dir:
        (cache_dir / f"{cache_key}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def _search_wikimedia_image(query: str) -> dict[str, Any] | None:
    """Search Wikimedia Commons for a landscape/editorial photograph or historical print."""
    r = httpx.get(
        "https://commons.wikimedia.org/w/api.php",
        params={
            "action": "query",
            "generator": "search",
            "gsrnamespace": 6,
            "gsrsearch": query,
            "gsrlimit": 8,
            "prop": "imageinfo",
            "iiprop": "url|mime|size|extmetadata",
            "iiurlwidth": 1400,
            "format": "json",
        },
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
        timeout=15.0,
    )
    r.raise_for_status()
    pages = r.json().get("query", {}).get("pages", {})
    candidates = []
    for p in pages.values():
        infos = p.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        mime = info.get("mime", "")
        if mime not in ("image/jpeg", "image/png", "image/webp"):
            continue
        w = int(info.get("width", 0) or 0)
        h = int(info.get("height", 0) or 0)
        if w < 500 or h < 350:
            continue
        url = info.get("thumburl") or info.get("url")
        if not url:
            continue
        aspect = w / max(1, h)
        # Prefer landscape editorial photos (1.2 .. 2.2)
        score = 10.0 - abs(aspect - 1.6)
        candidates.append((score, {
            "url": url,
            "title": p.get("title", ""),
            "source": "wikimedia_commons",
            "width": w,
            "height": h,
        }))
    if not candidates:
        return None
    candidates.sort(key=lambda x: -x[0])
    return candidates[0][1]


def _search_openverse_image(query: str) -> dict[str, Any] | None:
    """Search Openverse CC0/CC image archive."""
    r = httpx.get(
        "https://api.openverse.org/v1/images/",
        params={"q": query, "page_size": 8, "aspect_ratio": "wide"},
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
        timeout=15.0,
    )
    r.raise_for_status()
    for item in r.json().get("results", []):
        url = item.get("url")
        w = int(item.get("width") or 0)
        h = int(item.get("height") or 0)
        if url and w >= 500 and h >= 300:
            return {
                "url": url,
                "title": item.get("title", ""),
                "source": f"openverse:{item.get('source', 'cc')}",
                "license": item.get("license", "cc"),
                "width": w,
                "height": h,
            }
    return None


def _apply_editorial_treatment(
    im: Image.Image,
    treatment: str = "editorial_dark",
    tint: tuple[str, str] | None = None,
    max_width: int = 1280,
) -> tuple[bytes, str, int, int]:
    """Grade archival photos into cohesive Vox-style editorial media (duotone, archival, cutout)."""
    im = im.convert("RGB")
    if im.width > max_width:
        nh = int(round(im.height * (max_width / im.width)))
        im = im.resize((max_width, nh), Image.LANCZOS)

    if treatment == "duotone":
        dark_hex, light_hex = tint if (tint and len(tint) == 2) else ("#111827", "#E6DFD1")
        gray = ImageOps.autocontrast(im.convert("L"), cutoff=2)
        arr = np.asarray(gray, dtype=np.float32) / 255.0
        # Slight S-curve contrast punch
        arr = np.clip((arr - 0.5) * 1.18 + 0.5, 0.0, 1.0)
        c0 = np.array(_parse_hex_rgb(dark_hex), dtype=np.float32)
        c1 = np.array(_parse_hex_rgb(light_hex), dtype=np.float32)
        out_arr = (c0 * (1.0 - arr[..., None]) + c1 * arr[..., None]).astype(np.uint8)
        im = Image.fromarray(out_arr, mode="RGB")
    elif treatment == "editorial_dark":
        # Desaturated high-contrast moody backdrop that never fights foreground typography
        im = ImageEnhance.Color(im).enhance(0.28)
        im = ImageEnhance.Contrast(im).enhance(1.22)
        im = ImageEnhance.Brightness(im).enhance(0.55)
    elif treatment == "halftone_vintage":
        gray = ImageOps.autocontrast(im.convert("L"), cutoff=3)
        arr = np.asarray(gray, dtype=np.float32) / 255.0
        c0 = np.array((28, 25, 23), dtype=np.float32)
        c1 = np.array((244, 238, 226), dtype=np.float32)
        out_arr = (c0 * (1.0 - arr[..., None]) + c1 * arr[..., None]).astype(np.uint8)
        im = Image.fromarray(out_arr, mode="RGB")
    elif treatment == "paper_cutout":
        # Crisp warm-paper border + offset shadow on transparent PNG
        im = ImageEnhance.Color(im).enhance(0.55)
        im = ImageEnhance.Contrast(im).enhance(1.15)
        pad = 22
        sh = 18
        canvas = Image.new("RGBA", (im.width + pad * 2 + sh, im.height + pad * 2 + sh), (0, 0, 0, 0))
        shadow = Image.new("RGBA", (im.width + pad * 2, im.height + pad * 2), (12, 12, 16, 125))
        canvas.paste(shadow, (sh, sh))
        canvas = canvas.filter(ImageFilter.GaussianBlur(7))
        paper = Image.new("RGBA", (im.width + pad * 2, im.height + pad * 2), (250, 246, 238, 255))
        paper.paste(im.convert("RGBA"), (pad, pad))
        canvas.alpha_composite(paper, (0, 0))
        buf = io.BytesIO()
        canvas.save(buf, format="PNG", optimize=True)
        return buf.getvalue(), "image/png", canvas.width, canvas.height

    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=84, optimize=True)
    return buf.getvalue(), "image/jpeg", im.width, im.height


def fetch_archival_image(
    query: str,
    source: str = "auto",
    treatment: str = "editorial_dark",
    tint: list[str] | tuple[str, str] | None = None,
    max_width: int = 1280,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Fetch a CC0/CC archival photograph or historical print and grade it for editorial video."""
    tint_t = (tint[0], tint[1]) if (tint and len(tint) == 2) else None
    cache_key = _slug(f"img_{source}_{treatment}_{tint_t}_{max_width}_{query}")
    if cache_dir:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file = cache_dir / f"{cache_key}.json"
        if cache_file.exists():
            return json.loads(cache_file.read_text(encoding="utf-8"))

    meta = None
    if source in ("auto", "wikimedia"):
        try:
            meta = _search_wikimedia_image(query)
        except Exception:
            meta = None
    if meta is None and source in ("auto", "openverse"):
        try:
            meta = _search_openverse_image(query)
        except Exception:
            meta = None
    if meta is None and source == "openverse":
        meta = _search_wikimedia_image(query)

    if not meta:
        raise ValueError(f"No archival image found for query '{query}' (source={source})")

    r = httpx.get(meta["url"], headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=25.0)
    r.raise_for_status()
    im = Image.open(io.BytesIO(r.content))
    raw_bytes, mime, w, h = _apply_editorial_treatment(im, treatment=treatment, tint=tint_t, max_width=max_width)
    data_uri = f"data:{mime};base64," + base64.b64encode(raw_bytes).decode("ascii")

    result = {
        "kind": "image",
        "source": meta.get("source", source),
        "title": meta.get("title", query),
        "url": meta["url"],
        "width": w,
        "height": h,
        "mime": mime,
        "data_uri": data_uri,
    }
    if cache_dir:
        (cache_dir / f"{cache_key}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def resolve_scene_assets(
    asset_specs: dict[str, Any] | None,
    cache_dir: Path,
    offline: bool = False,
) -> dict[str, Any]:
    """Resolve all declared `assets` in a scene.json manifest with disk caching."""
    if not asset_specs:
        return {}
    cache_dir.mkdir(parents=True, exist_ok=True)
    resolved: dict[str, Any] = {}
    for key, cfg in asset_specs.items():
        if not isinstance(cfg, dict):
            continue
        atype = cfg.get("type", "iconify")
        try:
            if atype == "iconify":
                icon_q = cfg.get("icon") or cfg.get("query") or key
                prefixes = tuple(cfg["prefixes"]) if cfg.get("prefixes") else DEFAULT_ICON_PREFIXES
                resolved[key] = fetch_iconify_svg(
                    icon_or_query=icon_q,
                    color=cfg.get("color"),
                    prefixes=prefixes,
                    cache_dir=cache_dir,
                )
            elif atype == "archival":
                resolved[key] = fetch_archival_image(
                    query=cfg["query"],
                    source=cfg.get("source", "auto"),
                    treatment=cfg.get("treatment", "editorial_dark"),
                    tint=cfg.get("tint"),
                    max_width=int(cfg.get("max_width", 1280)),
                    cache_dir=cache_dir,
                )
            elif atype == "local_file":
                p = Path(cfg["path"])
                if not p.is_absolute():
                    p = (cache_dir.parent / p).resolve()
                if p.suffix.lower() == ".svg":
                    raw = p.read_text(encoding="utf-8")
                    parts = _extract_svg_parts(raw)
                    resolved[key] = {"kind": "svg", "source": str(p.name), **parts}
                else:
                    im = Image.open(p)
                    raw_bytes, mime, w, h = _apply_editorial_treatment(
                        im,
                        treatment=cfg.get("treatment", "none"),
                        tint=cfg.get("tint"),
                        max_width=int(cfg.get("max_width", 1280)),
                    )
                    resolved[key] = {
                        "kind": "image",
                        "source": str(p.name),
                        "width": w,
                        "height": h,
                        "mime": mime,
                        "data_uri": f"data:{mime};base64," + base64.b64encode(raw_bytes).decode("ascii"),
                    }
        except Exception as exc:
            if offline:
                resolved[key] = {"kind": "missing", "error": str(exc)}
            else:
                raise RuntimeError(f"Failed to resolve asset '{key}' ({cfg}): {exc}") from exc
    return resolved


def fetch_met_cc0_image(query: str, cache_dir: Path = DEFAULT_CACHE_DIR, max_candidates: int = 8) -> dict[str, Any] | None:
    """Query The Met Museum CC0 Open Access API for real archival engravings and prints."""
    met_dir = cache_dir / "met_cc0"
    met_dir.mkdir(parents=True, exist_ok=True)
    meta_path = met_dir / f"{_slug(query)}.json"
    if meta_path.exists():
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        if Path(data["local_path"]).exists():
            return data
    r = httpx.get(
        "https://collectionapi.metmuseum.org/public/collection/v1/search",
        params={"q": query, "hasImages": "true", "isPublicDomain": "true"},
        headers={"User-Agent": USER_AGENT},
        timeout=15.0,
    )
    if r.status_code != 200:
        return None
    for oid in (r.json().get("objectIDs") or [])[:max_candidates]:
        ro = httpx.get(f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{oid}", headers={"User-Agent": USER_AGENT}, timeout=15.0)
        if ro.status_code != 200:
            continue
        obj = ro.json()
        img_url = obj.get("primaryImageSmall") or obj.get("primaryImage")
        if not obj.get("isPublicDomain") or not img_url:
            continue
        ri = httpx.get(img_url, headers={"User-Agent": USER_AGENT}, timeout=20.0, follow_redirects=True)
        if ri.status_code != 200 or len(ri.content) < 5000:
            continue
        img_path = met_dir / f"{_slug(query)}_{oid}.jpg"
        img_path.write_bytes(ri.content)
        out = {"source": "met_cc0", "object_id": oid, "title": obj.get("title", ""), "url": img_url, "local_path": str(img_path)}
        meta_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
        return out
    return None


def fetch_openverse_image(query: str, cache_dir: Path = DEFAULT_CACHE_DIR) -> dict[str, Any] | None:
    """Fetch and cache a real CC0/CC-BY image from Openverse."""
    ov_dir = cache_dir / "openverse"
    ov_dir.mkdir(parents=True, exist_ok=True)
    meta_path = ov_dir / f"{_slug(query)}.json"
    if meta_path.exists():
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        if Path(data["local_path"]).exists():
            return data
    meta = _search_openverse_image(query)
    if not meta:
        return None
    ri = httpx.get(meta["url"], headers={"User-Agent": USER_AGENT}, timeout=20.0, follow_redirects=True)
    if ri.status_code != 200 or len(ri.content) < 10000:
        return None
    im = Image.open(io.BytesIO(ri.content)).convert("RGB")
    im.thumbnail((1600, 1600), Image.LANCZOS)
    img_path = ov_dir / f"{_slug(query)}.jpg"
    im.save(img_path, quality=88)
    out = {**meta, "local_path": str(img_path)}
    meta_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def make_paper_cutout(
    src_image: Path,
    out_png: Path,
    die_cut_border_px: int = 12,
    border_color: tuple[int, int, int] = (252, 249, 242),
    white_bg_threshold: int = 238,
    max_size: int = 1000,
) -> Path:
    """Turn a subject illustration/photo into a transparent die-cut paper-collage PNG sticker."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(src_image).convert("RGBA")
    im.thumbnail((max_size, max_size), Image.LANCZOS)

    if importlib.util.find_spec("rembg"):
        from rembg import remove

        buf = io.BytesIO()
        im.save(buf, format="PNG")
        fg = Image.open(io.BytesIO(remove(buf.getvalue()))).convert("RGBA")
    else:
        arr = np.asarray(im, dtype=np.uint8).copy()
        rgb = arr[:, :, :3].astype(np.float32)
        corners = np.vstack([rgb[0, 0], rgb[0, -1], rgb[-1, 0], rgb[-1, -1]])
        bg_col = np.median(corners, axis=0)
        dist = np.sqrt(np.sum((rgb - bg_col) ** 2, axis=2))
        is_bg_like = (dist < 42.0) | (np.min(rgb, axis=2) > white_bg_threshold)
        labeled, _ = ndimage.label(is_bg_like)
        border_labels = set(np.unique(np.concatenate([labeled[0, :], labeled[-1, :], labeled[:, 0], labeled[:, -1]]))) - {0}
        bg_mask = np.isin(labeled, list(border_labels))
        fg_mask = ndimage.binary_opening(~bg_mask, iterations=1).astype(np.float32)
        alpha = Image.fromarray((fg_mask * 255).astype(np.uint8), mode="L").filter(ImageFilter.GaussianBlur(0.8))
        arr[:, :, 3] = np.asarray(alpha, dtype=np.uint8)
        fg = Image.fromarray(arr, mode="RGBA")

    bbox = fg.getbbox()
    if bbox:
        fg = fg.crop(bbox)

    pad = die_cut_border_px + 28
    cw, ch = fg.width + pad * 2, fg.height + pad * 2
    padded = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    padded.paste(fg, (pad, pad), fg)

    alpha_arr = np.asarray(padded.split()[3], dtype=np.uint8) > 40
    if die_cut_border_px > 0:
        struct = ndimage.generate_binary_structure(2, 2)
        dilated = ndimage.binary_dilation(alpha_arr, structure=struct, iterations=die_cut_border_px)
        rim_mask = Image.fromarray((dilated * 255).astype(np.uint8), mode="L").filter(ImageFilter.GaussianBlur(0.9))
    else:
        rim_mask = padded.split()[3]

    shadow_layer = Image.new("RGBA", (cw, ch), (18, 16, 14, 0))
    shadow_alpha = rim_mask.point(lambda v: int(v * 0.34)).filter(ImageFilter.GaussianBlur(10))
    shadow_layer.putalpha(shadow_alpha)

    paper_layer = Image.new("RGBA", (cw, ch), (*border_color, 255))
    paper_layer.putalpha(rim_mask)

    canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    canvas.paste(shadow_layer, (8, 12), shadow_layer)
    canvas.paste(paper_layer, (0, 0), paper_layer)
    canvas.paste(padded, (0, 0), padded)
    canvas.save(out_png, format="PNG")
    return out_png


def image_to_data_uri(path: Path) -> str:
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
