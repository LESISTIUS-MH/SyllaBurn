"""GSAP 3.13 Single-Timeline Editorial Collage & Word-Synced Choreography renderer."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from .align import prepare_word_aligned_audio
from .assets import (
    DEFAULT_CACHE_DIR,
    fetch_archival_image,
    fetch_iconify_svg,
    fetch_met_cc0_image,
    fetch_openverse_image,
    image_to_data_uri,
    make_paper_cutout,
    resolve_scene_assets,
)
from .audio_mix import mix_audio_track
from .audit import audit_scene_player
from .gsap_vendor import ensure_gsap_bundle
from .renderer import render_mp4
from .themes import get_theme

CHOREO_TEMPLATE = Path(__file__).resolve().parent / "templates" / "choreo_stage.html"
EDITORIAL_TEMPLATE = Path(__file__).resolve().parent / "templates" / "editorial_stage.html"


def _resolve_scene_assets(spec: dict[str, Any], scene_dir: Path, stage_mode: str = "svg", offline: bool = False) -> dict[str, Any]:
    """Resolve real assets declared in scene.json['assets'] (supports both `type` and `kind` schemas)."""
    asset_defs = spec.get("assets") or {}
    if not asset_defs:
        return {}
    cache_dir = scene_dir / "_assets_cache"
    resolved: dict[str, Any] = {}
    for key, cfg in asset_defs.items():
        if not isinstance(cfg, dict):
            continue
        atype = cfg.get("type") or cfg.get("kind") or "iconify"
        if atype in ("iconify", "archival"):
            part = resolve_scene_assets({key: {**cfg, "type": atype}}, cache_dir=cache_dir, offline=offline).get(key)
            if part:
                resolved[key] = (part.get("raw_svg") or part.get("data_uri") or "") if stage_mode == "editorial" else part
        elif atype in ("local_cutout", "local_file"):
            p = Path(cfg["path"])
            if not p.is_absolute():
                candidates = [scene_dir / p, DEFAULT_CACHE_DIR.parent / p, DEFAULT_CACHE_DIR / p]
                p = next((c for c in candidates if c.exists()), candidates[0])
            if p.exists():
                if cfg.get("make_sticker"):
                    out_png = DEFAULT_CACHE_DIR / "cutouts" / f"{p.stem}_sticker.png"
                    if not out_png.exists():
                        make_paper_cutout(p, out_png, die_cut_border_px=int(cfg.get("border_px", 12)))
                    p = out_png
                uri = image_to_data_uri(p)
                resolved[key] = uri if stage_mode == "editorial" else {
                    "kind": "image",
                    "source": f"cutout:{p.name}",
                    "data_uri": uri,
                }
        elif atype == "openverse":
            ov = fetch_openverse_image(cfg["query"], cache_dir=DEFAULT_CACHE_DIR)
            if ov and Path(ov["local_path"]).exists():
                p = Path(ov["local_path"])
                if cfg.get("make_sticker"):
                    p = make_paper_cutout(p, DEFAULT_CACHE_DIR / "cutouts" / f"{p.stem}_sticker.png")
                uri = image_to_data_uri(p)
                resolved[key] = uri if stage_mode == "editorial" else {"kind": "image", "source": "openverse", "data_uri": uri}
        elif atype == "met_cc0":
            m = fetch_met_cc0_image(cfg["query"], cache_dir=DEFAULT_CACHE_DIR)
            if m and Path(m["local_path"]).exists():
                p = Path(m["local_path"])
                if cfg.get("make_sticker"):
                    p = make_paper_cutout(p, DEFAULT_CACHE_DIR / "cutouts" / f"{p.stem}_sticker.png")
                uri = image_to_data_uri(p)
                resolved[key] = uri if stage_mode == "editorial" else {"kind": "image", "source": "met_cc0", "data_uri": uri}
    return resolved


def render_choreography_scene(
    scene_dir: Path,
    out_dir: Path,
    voice_override: str | None = None,
    external_audio: Path | None = None,
    tts_engine: str | None = None,
    voice_ref: Path | None = None,
    rate: str = "+2%",
    offline_silent: bool = False,
    html_only: bool = False,
    run_audit: bool = True,
    fps: int = 24,
) -> dict[str, Any]:
    """Audio-first render of a GSAP single-timeline editorial collage or vector scene."""
    spec = json.loads((scene_dir / "scene.json").read_text(encoding="utf-8"))
    scene_code = (scene_dir / "choreography.js").read_text(encoding="utf-8")

    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir / "_work"
    work_dir.mkdir(parents=True, exist_ok=True)

    # 1. Audio-first stage: Edge-TTS, free Chatterbox Multilingual cloud-GPU, or external ElevenLabs/VoiceStudio track
    aligned = prepare_word_aligned_audio(
        spec=spec,
        work_dir=work_dir,
        voice_override=voice_override,
        external_audio=external_audio,
        tts_engine=tts_engine,
        voice_ref=voice_ref,
        rate=rate,
        offline_silent=offline_silent,
    )
    total_dur_s = aligned["total_duration_s"]
    cues = aligned["cues"]
    words = aligned["words"]

    # 2. Mix voiceover + procedural SFX + intermittent auto-ducked editorial pulse bed (+13.2 dB voice lead)
    sfx_events = []
    for ev in spec.get("sfx_cues", []):
        t_ev = cues.get(ev["cue"], float(ev.get("fallback_s", 0.0))) + float(ev.get("offset_s", 0.0))
        sfx_events.append((max(0.0, t_ev), ev["sfx"], ev.get("music", "on")))
    sfx_events.sort(key=lambda x: x[0])

    mix_beats: list[dict[str, Any]] = []
    if not sfx_events:
        mix_beats.append({"start_s": 0.0, "end_s": total_dur_s, "sfx": "none", "music": "on"})
    else:
        if sfx_events[0][0] > 0.05:
            mix_beats.append({"start_s": 0.0, "end_s": sfx_events[0][0], "sfx": "none", "music": "on"})
        for idx, (t_ev, sfx_kind, mus) in enumerate(sfx_events):
            t_next = sfx_events[idx + 1][0] if idx + 1 < len(sfx_events) else total_dur_s
            mix_beats.append({"start_s": t_ev, "end_s": max(t_ev + 0.05, t_next), "sfx": sfx_kind, "music": mus})

    wav_path, mp3_path = mix_audio_track({"beats": mix_beats}, [aligned["pcm"]], out_dir)

    # 3. Resolve real assets (Iconify SVGs, transparent cutout stickers, Wikimedia/Openverse archival photos)
    stage_mode = spec.get("stage", "editorial" if "buildEditorialScene" in scene_code else "svg")
    assets_map = _resolve_scene_assets(spec, scene_dir, stage_mode=stage_mode, offline=offline_silent)

    # 4. Inline free GSAP 3.13 full plugin suite + build self-contained player.html
    gsap_bundle = ensure_gsap_bundle()
    theme = dict(get_theme(spec.get("theme", "editorial_botanical")))
    if isinstance(spec.get("palette_override"), dict):
        theme.update(spec["palette_override"])

    payload = {
        "title": spec.get("title", "Explained Scene"),
        "language": spec.get("language", "en"),
        "theme": theme,
        "assets": assets_map,
        "words": words,
        "cues": cues,
        "total_duration_s": total_dur_s,
        "audioSrc": "data:audio/mpeg;base64," + base64.b64encode(mp3_path.read_bytes()).decode("ascii"),
    }

    tpl_path = EDITORIAL_TEMPLATE if stage_mode == "editorial" else CHOREO_TEMPLATE
    html_tpl = tpl_path.read_text(encoding="utf-8")
    payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    rendered_html = (
        html_tpl
        .replace("__GSAP_INLINE_BUNDLE__", gsap_bundle)
        .replace("__CHOREO_PAYLOAD__", payload_json)
        .replace("__SCENE_CODE__", scene_code)
    )

    player_path = out_dir / "player.html"
    player_path.write_text(rendered_html, encoding="utf-8")
    (out_dir / "cues_resolved.json").write_text(
        json.dumps(
            {
                "total_duration_s": total_dur_s,
                "voice": aligned["voice"],
                "align_method": aligned["align_method"],
                "cues": cues,
                "words": words,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result: dict[str, Any] = {
        "player_html": str(player_path),
        "audio_mp3": str(mp3_path),
        "total_duration_s": total_dur_s,
        "align_method": aligned["align_method"],
        "cues": cues,
    }

    if run_audit:
        audit_res = audit_scene_player(
            player_html=player_path,
            out_sheet=out_dir / "audit_contact_sheet.jpg",
            cues=cues,
            step_s=0.5,
            save_fullres_dir=out_dir / "qa_keyframes",
        )
        (out_dir / "audit_report.json").write_text(json.dumps(audit_res, indent=2), encoding="utf-8")
        result["audit"] = audit_res

    if not html_only:
        mp4_path = render_mp4(
            player_path=player_path,
            wav_path=wav_path,
            total_duration_s=total_dur_s,
            out_mp4=out_dir / "video.mp4",
            fps=fps,
        )
        result["video_mp4"] = str(mp4_path)

    return result
