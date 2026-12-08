"""Multi-Act Full-Chapter Episode Compiler & Academic Coverage Auditor.

Solves the short-video vs. academic-depth trade-off:
- 1 university chapter = 1 full 10-18 minute Explained episode (NOT 10,000 micro-clips,
  and NOT an over-summarized 90-second skim).
- Internally organized into 4-8 modular acts (`act_01/` .. `act_08/`), each authored
  and visually audited independently at 0-overlap precision.
- Enforces an explicit `coverage_checklist` so 100% of definitions, conditions,
  exceptions, statutory articles, and exam traps are verified present BEFORE rendering.
- Compiles all acts into:
  1. One unified `episode_player.html` with clickable chapter bar & searchable coverage index.
  2. One seamless 1080p `episode.mp4` via lossless ffmpeg concatenation + `chapters.txt`.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from .choreography import render_choreography_scene
from .renderer import FFMPEG

EPISODE_TEMPLATE = Path(__file__).resolve().parent / "templates" / "episode_player.html"


def _fmt_ts(sec: float) -> str:
    s = max(0, int(round(sec)))
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def validate_episode_coverage(episode_json: Path) -> dict[str, Any]:
    """Verify 100% of academic coverage_checklist concepts map to real acts & narrations."""
    ep_dir = episode_json.parent
    ep = json.loads(episode_json.read_text(encoding="utf-8"))
    acts = ep.get("acts") or []
    checklist = ep.get("coverage_checklist") or []

    act_map: dict[str, dict[str, Any]] = {}
    act_narrations: dict[str, str] = {}
    errors: list[str] = []

    if not acts:
        errors.append("Episode has no 'acts' defined.")

    for a in acts:
        aid = a.get("id")
        sdir = ep_dir / a.get("scene_dir", "")
        if not aid:
            errors.append(f"Act missing 'id': {a}")
            continue
        act_map[aid] = a
        sjson = sdir / "scene.json"
        cjs = sdir / "choreography.js"
        if not sjson.exists() or not cjs.exists():
            errors.append(f"[{aid}] Missing scene.json or choreography.js in {sdir}")
            act_narrations[aid] = ""
        else:
            sd = json.loads(sjson.read_text(encoding="utf-8"))
            act_narrations[aid] = (sd.get("narration") or "").lower()

    missing_concepts: list[dict[str, Any]] = []
    covered_count = 0

    for idx, item in enumerate(checklist):
        cid = item.get("id", f"c{idx+1}")
        concept = item.get("concept", "")
        target_act = item.get("act")
        if not target_act or target_act not in act_map:
            missing_concepts.append({"id": cid, "concept": concept, "reason": f"Unmapped or unknown act '{target_act}'"})
            continue

        # Optional keyword check inside target act narration
        req_kws = item.get("keywords") or []
        narr = act_narrations.get(target_act, "")
        missing_kws = [kw for kw in req_kws if kw.lower() not in narr]
        if missing_kws:
            missing_concepts.append({
                "id": cid,
                "concept": concept,
                "act": target_act,
                "reason": f"Missing required keywords in {target_act} narration: {missing_kws}",
            })
            continue

        covered_count += 1

    word_counts = {
        aid: len(re.findall(r"\S+", re.sub(r"<[^>]+>", " ", txt)))
        for aid, txt in act_narrations.items()
    }
    total_words = sum(word_counts.values())

    return {
        "title": ep.get("title", "Episode"),
        "act_count": len(acts),
        "total_words": total_words,
        "est_minutes": round(total_words / 145.0, 1),
        "total_concepts": len(checklist),
        "covered_concepts": covered_count,
        "coverage_pct": round((covered_count / len(checklist) * 100.0), 1) if checklist else 100.0,
        "missing_concepts": missing_concepts,
        "errors": errors,
        "passed": len(errors) == 0 and len(missing_concepts) == 0,
    }


def render_episode(
    episode_json: Path,
    out_dir: Path,
    tts_engine: str | None = None,
    voice_override: str | None = None,
    voice_ref: str | None = None,
    offline_silent: bool = False,
    html_only: bool = False,
    run_audit: bool = True,
    fps: int = 24,
    skip_coverage_check: bool = False,
) -> dict[str, Any]:
    """Render all acts of a full-chapter episode and stitch into 1 unified player + 1 MP4."""
    ep_dir = episode_json.parent
    ep = json.loads(episode_json.read_text(encoding="utf-8"))

    cov = validate_episode_coverage(episode_json)
    if not skip_coverage_check and not cov["passed"]:
        raise RuntimeError(
            f"Academic coverage gate failed ({cov['covered_concepts']}/{cov['total_concepts']} covered): "
            f"errors={cov['errors']} missing={cov['missing_concepts']}"
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    acts_out_root = out_dir / "acts"
    acts_out_root.mkdir(parents=True, exist_ok=True)

    eff_tts = tts_engine or ep.get("tts")
    eff_voice = voice_override or ep.get("voice")
    eff_ref = voice_ref or ep.get("voice_ref")

    rendered_acts: list[dict[str, Any]] = []
    act_mp4s: list[Path] = []
    cursor_s = 0.0

    for act in ep.get("acts", []):
        aid = act["id"]
        sdir = ep_dir / act["scene_dir"]
        a_out = acts_out_root / aid
        res = render_choreography_scene(
            scene_dir=sdir,
            out_dir=a_out,
            voice_override=eff_voice,
            tts_engine=eff_tts,
            voice_ref=eff_ref,
            offline_silent=offline_silent,
            html_only=html_only,
            run_audit=run_audit,
            fps=fps,
        )
        dur = float(res["total_duration_s"])
        rendered_acts.append({
            "id": aid,
            "title": act.get("title", aid),
            "start_s": round(cursor_s, 3),
            "duration_s": round(dur, 3),
            "player_rel": f"acts/{aid}/player.html",
            "audit_passed": res.get("audit", {}).get("passed", True),
        })
        if not html_only and res.get("video_mp4"):
            act_mp4s.append(Path(res["video_mp4"]))
        cursor_s += dur

    # Build unified interactive episode_player.html with YouTube-style chapter bar + coverage index
    payload = {
        "title": ep.get("title", "Chapter Explained Episode"),
        "course": ep.get("course", "University Course"),
        "language": ep.get("language", "nl"),
        "total_duration_s": round(cursor_s, 3),
        "acts": rendered_acts,
        "coverage_checklist": ep.get("coverage_checklist") or [],
    }
    tpl = EPISODE_TEMPLATE.read_text(encoding="utf-8")
    ep_html = out_dir / "episode_player.html"
    ep_html.write_text(
        tpl.replace("__EPISODE_PAYLOAD__", json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")),
        encoding="utf-8",
    )

    # Write YouTube-compatible chapters.txt
    chapters_lines = [f"{_fmt_ts(a['start_s'])} {a['title']}" for a in rendered_acts]
    chapters_txt = out_dir / "chapters.txt"
    chapters_txt.write_text("\n".join(chapters_lines) + "\n", encoding="utf-8")

    # Save coverage report
    (out_dir / "coverage_report.json").write_text(json.dumps(cov, indent=2, ensure_ascii=False), encoding="utf-8")

    result: dict[str, Any] = {
        "episode_player": str(ep_html),
        "chapters_txt": str(chapters_txt),
        "total_duration_s": round(cursor_s, 2),
        "acts": rendered_acts,
        "coverage": cov,
    }

    # Lossless concat of all act MP4s into 1 seamless 10-18 min episode.mp4
    if not html_only and act_mp4s:
        ep_mp4 = out_dir / "episode.mp4"
        concat_file = out_dir / "_concat_acts.txt"
        concat_file.write_text(
            "\n".join(f"file '{p.resolve().as_posix()}'" for p in act_mp4s) + "\n",
            encoding="utf-8",
        )
        subprocess.run(
            [
                FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "concat", "-safe", "0", "-i", str(concat_file),
                "-c", "copy", "-movflags", "+faststart",
                str(ep_mp4),
            ],
            check=True,
        )
        concat_file.unlink(missing_ok=True)
        result["episode_mp4"] = str(ep_mp4)

    return result
