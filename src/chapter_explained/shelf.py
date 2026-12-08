"""Reusable HD 3D CD-Tower & Top-Loader CD-Player Course Shelf Compiler.

Scans any output directory containing rendered multi-act episodes (or an explicit list of
episode output dirs) and generates a standalone, file://-safe HD 3D WebGL CD shelf:
- 1 Chapter / WPO Episode  -> 1 architectural 3D CD Tower
- 1 Act inside an episode  -> 1 3D Jewel Case + Iridescent CD Disc (front art + back tracklist)
- Built-in Top-Loader 3D CD Player with animated glass lid, spinning spindle, live OLED display,
  integrated video/stage theater, and "Autoplay Tower" sequential playback.
- `--single-file` mode: embeds ALL acts, deduplicated open-source assets, shared GSAP+Three.js,
  and compact 56 kbps mono MP3 narration into ONE single self-contained `.html` file that runs
  100% offline on iPhone, Android, Mac, and Windows with zero external files or internet!
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from .gsap_vendor import ensure_gsap_bundle
from .renderer import FFMPEG
from .three_vendor import ensure_three_bundle

SHELF_TEMPLATE = Path(__file__).resolve().parent / "templates" / "cd_shelf.html"
CHOREO_TEMPLATE = Path(__file__).resolve().parent / "templates" / "choreo_stage.html"

# Curated architectural palette for successive WPO / chapter towers (distinct, desaturated editorial accents)
TOWER_ACCENTS = [
    {"accent": "#E5B84B", "accentSoft": "#F5D98A", "ink": "#14110A", "label": "AMBER"},
    {"accent": "#4F8EF7", "accentSoft": "#93C5FD", "ink": "#0A1220", "label": "COBALT"},
    {"accent": "#34B887", "accentSoft": "#86EFAC", "ink": "#081C15", "label": "EMERALD"},
    {"accent": "#E06B58", "accentSoft": "#FCA5A5", "ink": "#200C09", "label": "TERRACOTTA"},
    {"accent": "#A78BFA", "accentSoft": "#DDD6FE", "ink": "#150E26", "label": "IRIS"},
    {"accent": "#38BDF8", "accentSoft": "#BAE6FD", "ink": "#081822", "label": "CYAN"},
]


def _extract_episode_payload(ep_html: Path) -> dict[str, Any] | None:
    """Extract the embedded `const EP = ...;` JSON payload from a rendered episode_player.html."""
    if not ep_html.exists():
        return None
    txt = ep_html.read_text(encoding="utf-8")
    m = re.search(r"const\s+EP\s*=\s*(\{.*?\});\s*\n", txt, flags=re.DOTALL)
    if not m:
        return None
    raw = m.group(1).replace("<\\/", "</")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def _extract_act_bundle(
    act_dir: Path,
    shared_assets: dict[str, Any],
    audio_bitrate: str = "56k",
) -> dict[str, Any] | None:
    """Extract compact deduplicated payload + scene JS + compressed mono MP3 for 1-file offline bundling."""
    player_html = act_dir / "player.html"
    if not player_html.exists():
        return None
    txt = player_html.read_text(encoding="utf-8")

    # 1. Extract const PAYLOAD = {...};
    pm = re.search(r"const\s+PAYLOAD\s*=\s*(\{.*?\});\s*\n", txt, flags=re.DOTALL)
    if not pm:
        return None
    try:
        payload = json.loads(pm.group(1).replace("<\\/", "</"))
    except json.JSONDecodeError:
        return None

    # 2. Extract buildTimeline(...) scene code block
    sm = re.search(
        r"(function\s+buildTimeline\s*\([\s\S]*?)\n\s*buildTimeline\(svgRoot,\s*masterTl,\s*G,\s*THEME\);",
        txt,
    )
    if not sm:
        return None
    scene_code = sm.group(1).strip()

    # 3. Compress narration audio cleanly to compact mono MP3 (56k speech = ~3.4x smaller, crystal clear!)
    src_audio = act_dir / "audio.wav"
    if not src_audio.exists():
        src_audio = act_dir / "audio.mp3"
    if src_audio.exists():
        compact_mp3 = act_dir / "_work" / f"audio_offline_{audio_bitrate}.mp3"
        compact_mp3.parent.mkdir(parents=True, exist_ok=True)
        if not (compact_mp3.exists() and compact_mp3.stat().st_size > 1000):
            subprocess.run(
                [
                    FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(src_audio),
                    "-ac", "1", "-ar", "24000", "-b:a", audio_bitrate,
                    str(compact_mp3),
                ],
                check=True,
            )
        payload["audioSrc"] = "data:audio/mpeg;base64," + base64.b64encode(compact_mp3.read_bytes()).decode("ascii")

    # 4. Deduplicate shared assets across all 21+ acts by content hash (eliminates 20x duplicate engravings/SVGs!)
    asset_refs: dict[str, str] = {}
    raw_assets = payload.pop("assets", {}) or {}
    for k, val in raw_assets.items():
        canon = json.dumps(val, sort_keys=True, ensure_ascii=False)
        h = "a_" + hashlib.sha256(canon.encode("utf-8")).hexdigest()[:12]
        if h not in shared_assets:
            shared_assets[h] = val
        asset_refs[k] = h

    payload["autoplay"] = True
    return {
        "payload": payload,
        "assetRefs": asset_refs,
        "sceneCode": scene_code,
    }


def _rel_uri(target: Path, base_dir: Path) -> str:
    return Path(os.path.relpath(target.resolve(), base_dir.resolve())).as_posix()


def discover_episode_dirs(root_dir: Path) -> list[Path]:
    """Find all rendered multi-act episode directories under root_dir (sorted naturally)."""
    found: list[Path] = []
    if (root_dir / "episode_player.html").exists():
        return [root_dir]
    if not root_dir.exists():
        return []
    for child in sorted(root_dir.iterdir(), key=lambda p: p.name.lower()):
        if child.is_dir() and (child / "episode_player.html").exists():
            found.append(child)
    return found


def _short_tower_code(title: str, course: str, idx: int) -> str:
    """Derive a crisp spine/plinth code like 'WPO 1' or 'CH 02'."""
    for s in (title, course):
        m = re.search(r"\b(WPO\s*\d+|LES\s*\d+|HOOFDSTUK\s*\d+|CHAPTER\s*\d+|CH\s*\d+)\b", s or "", re.IGNORECASE)
        if m:
            return re.sub(r"\s+", " ", m.group(1).upper())
    return f"CH {idx + 1:02d}"


def build_cd_shelf(
    source_dirs: list[Path],
    out_html: Path,
    course_title: str | None = None,
    course_subtitle: str | None = None,
    inline_vendors: bool = True,
    single_file: bool = False,
    audio_bitrate: str = "56k",
) -> dict[str, Any]:
    """Compile one or more rendered episode directories into a standalone HD 3D CD-Tower Shelf.

    When `single_file=True`, embeds all acts' deduplicated assets, choreography JS, compact mono MP3
    audio, and shared stage template inside ONE portable `.html` file that runs 100% offline on phones.
    """
    ep_dirs: list[Path] = []
    for src in source_dirs:
        p = Path(src)
        ep_dirs.extend(discover_episode_dirs(p))

    seen: set[Path] = set()
    unique_dirs: list[Path] = []
    for d in ep_dirs:
        rd = d.resolve()
        if rd not in seen:
            seen.add(rd)
            unique_dirs.append(d)

    if not unique_dirs:
        raise RuntimeError(
            f"No rendered episodes (episode_player.html) found in {[str(s) for s in source_dirs]}. "
            "Render at least one chapter with `chapter-explained render-episode <episode.json>` first."
        )

    out_html = Path(out_html)
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_base = out_html.parent

    towers: list[dict[str, Any]] = []
    shared_assets: dict[str, Any] = {}
    detected_course: str | None = None

    for t_idx, ep_dir in enumerate(unique_dirs):
        ep = _extract_episode_payload(ep_dir / "episode_player.html") or {}
        ep_title = str(ep.get("title") or ep_dir.name)
        ep_course = str(ep.get("course") or "")
        if not detected_course and ep_course:
            detected_course = ep_course.split("·")[0].strip()

        palette = TOWER_ACCENTS[t_idx % len(TOWER_ACCENTS)]
        checklist = ep.get("coverage_checklist") or []
        raw_acts = ep.get("acts") or []

        discs: list[dict[str, Any]] = []
        for d_idx, act in enumerate(raw_acts):
            aid = str(act.get("id") or f"act_{d_idx + 1:02d}")
            act_dir = ep_dir / "acts" / aid
            player_path = act_dir / "player.html"
            video_path = act_dir / "video.mp4"

            act_concepts = [
                str(item.get("concept", "")).strip()
                for item in checklist
                if item.get("act") == aid and item.get("concept")
            ]

            embedded = _extract_act_bundle(act_dir, shared_assets, audio_bitrate=audio_bitrate) if single_file else None
            discs.append({
                "id": aid,
                "discNumber": d_idx + 1,
                "title": str(act.get("title") or f"Akte {d_idx + 1}"),
                "start_s": float(act.get("start_s") or 0.0),
                "duration_s": float(act.get("duration_s") or 0.0),
                "videoSrc": None if single_file else (_rel_uri(video_path, out_base) if video_path.exists() else None),
                "playerSrc": None if single_file else (_rel_uri(player_path, out_base) if player_path.exists() else None),
                "embeddedAct": embedded,
                "concepts": act_concepts,
            })

        ep_mp4 = ep_dir / "episode.mp4"
        towers.append({
            "id": ep_dir.name,
            "code": _short_tower_code(ep_title, ep_course, t_idx),
            "title": ep_title,
            "course": ep_course,
            "total_duration_s": float(ep.get("total_duration_s") or sum(d["duration_s"] for d in discs)),
            "concept_count": len(checklist),
            "episodeMp4Src": None if single_file else (_rel_uri(ep_mp4, out_base) if ep_mp4.exists() else None),
            "episodePlayerSrc": None if single_file else _rel_uri(ep_dir / "episode_player.html", out_base),
            "accent": palette["accent"],
            "accentSoft": palette["accentSoft"],
            "ink": palette["ink"],
            "discs": discs,
        })

    stage_tpl = ""
    if single_file:
        # Strip external Google Fonts @import so offline Airplane Mode starts instantaneously!
        stage_tpl = re.sub(
            r"@import\s+url\(['\"]https://fonts\.googleapis\.com/[^'\"]+['\"]\);\s*",
            "",
            CHOREO_TEMPLATE.read_text(encoding="utf-8"),
        )

    payload = {
        "courseTitle": course_title or detected_course or "Chapter Explained — Cursusbibliotheek",
        "courseSubtitle": course_subtitle or f"{len(towers)} hoofdstuk-toren{'s' if len(towers) != 1 else ''} · {sum(len(t['discs']) for t in towers)} HD 3D CD's",
        "singleFile": single_file,
        "towers": towers,
        "sharedAssets": shared_assets if single_file else {},
        "stageTemplate": stage_tpl,
    }

    tpl = SHELF_TEMPLATE.read_text(encoding="utf-8")
    if single_file:
        tpl = re.sub(
            r"@import\s+url\(['\"]https://fonts\.googleapis\.com/[^'\"]+['\"]\);\s*",
            "",
            tpl,
        )
    three_js = ensure_three_bundle() if inline_vendors else ""
    gsap_js = ensure_gsap_bundle() if inline_vendors else ""

    html = (
        tpl.replace("__THREE_JS_BUNDLE__", three_js.replace("</script", "<\\/script"))
        .replace("__GSAP_JS_BUNDLE__", gsap_js.replace("</script", "<\\/script"))
        .replace("__SHELF_PAYLOAD__", json.dumps(payload, ensure_ascii=False).replace("</", "<\\/"))
    )
    out_html.write_text(html, encoding="utf-8")

    return {
        "shelf_html": str(out_html),
        "size_mb": round(out_html.stat().st_size / (1024 * 1024), 2),
        "single_file": single_file,
        "tower_count": len(towers),
        "disc_count": sum(len(t["discs"]) for t in towers),
        "towers": [{"code": t["code"], "title": t["title"], "discs": len(t["discs"])} for t in towers],
    }
