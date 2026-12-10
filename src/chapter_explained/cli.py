"""CLI entry point for chapter-explained."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .assets import search_iconify, _search_wikimedia_image, _search_openverse_image
from .audio_mix import mix_audio_track
from .audit import audit_scene_player
from .choreography import render_choreography_scene
from .episode import render_episode, validate_episode_coverage
from .shelf import build_cd_shelf, serve_shelf
from .ingest import ingest_chapter, save_digest
from .renderer import build_interactive_player, render_mp4
from .scriptgen import generate_storyboard_gemini
from .themes import validate_storyboard
from .voice import synthesize_storyboard_voice


def cmd_ingest(args: argparse.Namespace) -> int:
    src = Path(args.input)
    digest = ingest_chapter(src)
    out = Path(args.output) if args.output else src.with_suffix(".digest.json")
    save_digest(digest, out)
    print(f"Ingested '{src.name}' -> {out} ({digest['word_count']} words, {digest['section_count']} sections, {len(digest['candidate_stats'])} candidate stats)")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    data = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
    errors, warnings = validate_storyboard(data)
    for w in warnings:
        print(f"[WARN]  {w}")
    for e in errors:
        print(f"[ERROR] {e}")
    if errors:
        return 1
    print(f"[OK] Storyboard '{data.get('title')}' passed validation ({len(data.get('beats', []))} beats, {len(warnings)} warnings).")
    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    src = Path(args.input)
    digest = json.loads(src.read_text(encoding="utf-8")) if src.suffix.lower() == ".json" else ingest_chapter(src)
    sb = generate_storyboard_gemini(
        digest,
        model=args.model,
        target_minutes=args.minutes,
        theme_override=args.theme,
        language=args.lang,
    )
    out = Path(args.output) if args.output else src.with_suffix(".storyboard.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(sb, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Generated storyboard -> {out} ({len(sb['beats'])} beats, theme={sb.get('theme')})")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    sb_path = Path(args.storyboard)
    sb = json.loads(sb_path.read_text(encoding="utf-8"))
    errors, warnings = validate_storyboard(sb)
    for w in warnings:
        print(f"[WARN] {w}")
    if errors:
        for e in errors:
            print(f"[ERROR] {e}")
        return 1

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    ext_audio = Path(args.audio_file) if args.audio_file else None
    voice_label = f"custom:{ext_audio.name}" if ext_audio else ("offline-silent" if args.offline else sb.get("voice", f"auto({sb.get('language', 'en')})"))
    print(f"[1/4] Preparing voiceover ({voice_label})...")
    timed, pcm_list = synthesize_storyboard_voice(
        sb,
        work_dir=out_dir / "_work",
        voice_override=args.voice,
        rate=args.rate,
        offline_silent=args.offline,
        external_audio_path=ext_audio,
    )
    timed_path = out_dir / "timeline.json"
    timed_path.write_text(json.dumps(timed, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"      Duration: {timed['total_duration_s']:.1f}s | {timed['word_count']} words | {timed['measured_wpm']} WPM")

    print("[2/4] Mixing original procedural SFX + auto-ducked ambient pulse bed...")
    wav_path, mp3_path = mix_audio_track(timed, pcm_list, out_dir)

    print("[3/4] Building interactive 60fps HTML player...")
    player_path = build_interactive_player(timed, mp3_path, out_dir, embed_audio=not args.no_embed_audio)
    print(f"      Player: {player_path}")

    if args.html_only:
        print("[4/4] Skipped MP4 render (--html-only).")
        return 0

    print(f"[4/4] Rendering {args.width}x{args.height} @ {args.fps}fps MP4...")
    mp4_path = render_mp4(
        player_path=player_path,
        wav_path=wav_path,
        total_duration_s=timed["total_duration_s"],
        out_mp4=out_dir / "video.mp4",
        width=args.width,
        height=args.height,
        fps=args.fps,
    )
    print(f"Done! Video saved to: {mp4_path}")
    return 0


def cmd_render_scene(args: argparse.Namespace) -> int:
    scene_dir = Path(args.scene_dir)
    out_dir = Path(args.out)
    ext_audio = Path(args.audio_file) if args.audio_file else None
    voice_ref = getattr(args, "voice_ref", None)
    print(f"Rendering GSAP single-timeline choreography scene: {scene_dir} -> {out_dir}")
    res = render_choreography_scene(
        scene_dir=scene_dir,
        out_dir=out_dir,
        voice_override=args.voice,
        external_audio=ext_audio,
        tts_engine=getattr(args, "tts", None),
        voice_ref=voice_ref,
        rate=args.rate,
        offline_silent=args.offline,
        html_only=args.html_only,
        run_audit=not args.no_audit,
        fps=args.fps,
    )
    print(f"Duration: {res['total_duration_s']}s | Align: {res['align_method']}")
    print(f"Cues:     {res['cues']}")
    print(f"Player:   {res['player_html']}")
    if "audit" in res:
        aud = res["audit"]
        print(
            f"Audit:    passed={aud['passed']} | overlaps={len(aud['overlap_violations'])} | "
            f"empty_bg={aud.get('avg_empty_bg_pct', '?')}% | console_errors={len(aud['console_errors'])} | "
            f"fullres={len(aud.get('fullres_keyframes', []))} | sheet={aud['contact_sheet']}"
        )
    if "video_mp4" in res:
        print(f"Video:    {res['video_mp4']}")
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    player = Path(args.player_html)
    cues_file = player.parent / "cues_resolved.json"
    cues = json.loads(cues_file.read_text(encoding="utf-8")).get("cues") if cues_file.exists() else None
    sheet = Path(args.out) if args.out else player.parent / "audit_contact_sheet.jpg"
    res = audit_scene_player(player, sheet, cues=cues, step_s=args.step)
    print(json.dumps(res, indent=2))
    return 0 if res["passed"] else 1


def cmd_assets_search(args: argparse.Namespace) -> int:
    q = args.query
    print(f"=== Iconify Vectors (200,000+ SVGs) for '{q}' ===")
    try:
        icons = search_iconify(q, limit=args.limit)
        for ic in icons:
            print(f"  iconify: {ic}")
    except Exception as e:
        print(f"  [Iconify error] {e}")

    print(f"\n=== Archival Photos (Wikimedia Commons / Openverse) for '{q}' ===")
    for label, fn in (("Wikimedia", _search_wikimedia_image), ("Openverse", _search_openverse_image)):
        try:
            hit = fn(q)
            if hit:
                print(f"  {label}: {hit.get('title')} ({hit.get('width')}x{hit.get('height')}) -> {hit.get('url')}")
            else:
                print(f"  {label}: no results")
        except Exception as e:
            print(f"  [{label} error] {e}")
    return 0


def cmd_check_coverage(args: argparse.Namespace) -> int:
    cov = validate_episode_coverage(Path(args.episode_json))
    print(json.dumps(cov, indent=2, ensure_ascii=False))
    return 0 if cov["passed"] else 1


def cmd_render_episode(args: argparse.Namespace) -> int:
    ep_json = Path(args.episode_json)
    out_dir = Path(args.out)
    print(f"Compiling multi-act Explained episode: {ep_json} -> {out_dir}")
    res = render_episode(
        episode_json=ep_json,
        out_dir=out_dir,
        tts_engine=getattr(args, "tts", None),
        voice_override=args.voice,
        voice_ref=getattr(args, "voice_ref", None),
        offline_silent=args.offline,
        html_only=args.html_only,
        run_audit=not args.no_audit,
        fps=args.fps,
        skip_coverage_check=args.skip_coverage_check,
    )
    cov = res["coverage"]
    print(f"Coverage: {cov['covered_concepts']}/{cov['total_concepts']} concepts ({cov['coverage_pct']}%)")
    print(f"Duration: {res['total_duration_s']}s across {len(res['acts'])} acts")
    print(f"Player:   {res['episode_player']}")
    print(f"Chapters: {res['chapters_txt']}")
    if "episode_mp4" in res:
        print(f"Video:    {res['episode_mp4']}")
    return 0


def cmd_build_shelf(args: argparse.Namespace) -> int:
    sources = [Path(s) for s in (args.sources or ["output"])]
    out_html = Path(args.out)
    is_pwa = bool(getattr(args, "pwa", False))
    res = build_cd_shelf(
        source_dirs=sources,
        out_html=out_html,
        course_title=args.title,
        course_subtitle=args.subtitle,
        single_file=bool(getattr(args, "single_file", False)) or is_pwa,
        pwa=is_pwa,
        audio_bitrate=getattr(args, "bitrate", "56k"),
        style=getattr(args, "style", "console"),
    )
    if res.get("pwa"):
        print(f"Offline Mobile PWA built ({res['size_mb']} MB): {res['pwa_dir']}")
        print("  Files: index.html, sw.js, manifest.webmanifest, icon.png")
        print("  iPhone/Android install: drop this folder onto any HTTPS static host (e.g. Netlify Drop / Cloudflare Pages),")
        print("  open once in Safari/Chrome -> Share -> Add to Home Screen (caches 100% offline for Airplane Mode).")
    else:
        mode = "SINGLE-FILE 100% OFFLINE" if res.get("single_file") else "Linked"
        print(f"HD 3D CD Shelf built ({mode}, {res['size_mb']} MB): {res['shelf_html']}")
    print(f"Towers: {res['tower_count']} | Discs: {res['disc_count']}")
    for t in res["towers"]:
        print(f"  - [{t['code']}] {t['title']} ({t['discs']} CDs)")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    serve_shelf(Path(args.target), host=args.host, port=args.port)
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    src = Path(args.input)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    digest = ingest_chapter(src)
    save_digest(digest, out_dir / "chapter.digest.json")
    sb = generate_storyboard_gemini(
        digest,
        model=args.model,
        target_minutes=args.minutes,
        theme_override=args.theme,
        language=args.lang,
    )
    sb_path = out_dir / "storyboard.json"
    sb_path.write_text(json.dumps(sb, indent=2, ensure_ascii=False), encoding="utf-8")

    args.storyboard = str(sb_path)
    return cmd_render(args)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chapter-explained",
        description="Convert university chapters into copyright-free editorial explainer videos.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_ing = sub.add_parser("ingest", help="Extract structured text & stats from PDF/DOCX/PPTX/MD.")
    p_ing.add_argument("input", help="Path to course chapter file")
    p_ing.add_argument("-o", "--output", help="Output digest JSON path")
    p_ing.set_defaults(func=cmd_ingest)

    p_val = sub.add_parser("validate", help="Validate a storyboard.json against editorial craft rules.")
    p_val.add_argument("storyboard", help="Path to storyboard JSON")
    p_val.set_defaults(func=cmd_validate)

    p_gen = sub.add_parser("generate", help="Generate storyboard.json from a chapter using Gemini API.")
    p_gen.add_argument("input", help="Path to chapter file or digest JSON")
    p_gen.add_argument("-o", "--output", help="Output storyboard JSON path")
    p_gen.add_argument("--minutes", type=float, default=3.5, help="Target video length in minutes")
    p_gen.add_argument("--theme", choices=["charcoal_lab", "archival_paper", "blueprint_matrix", "editorial_botanical"])
    p_gen.add_argument("--lang", default="auto", help="Output language (e.g. auto, en, nl, de, fr, es)")
    p_gen.add_argument("--model", default="gemini-2.5-flash")
    p_gen.set_defaults(func=cmd_generate)

    def add_render_flags(p: argparse.ArgumentParser) -> None:
        p.add_argument("--out", default="output/explainer", help="Output directory")
        p.add_argument("--voice", help="Override edge-tts voice name (e.g. nl-NL-MaartenNeural, en-US-AndrewNeural)")
        p.add_argument("--audio-file", help="Bring your own full voiceover audio file (e.g. from ElevenLabs or VoiceStudio)")
        p.add_argument("--rate", default="+4%", help="Speech rate adjustment (e.g. +4%%)")
        p.add_argument("--fps", type=int, default=30, help="MP4 framerate")
        p.add_argument("--width", type=int, default=1920)
        p.add_argument("--height", type=int, default=1080)
        p.add_argument("--html-only", action="store_true", help="Only build audio + interactive player.html")
        p.add_argument("--no-embed-audio", action="store_true", help="Link audio.mp3 instead of embedding base64")
        p.add_argument("--offline", action="store_true", help="Use timed silent audio for offline testing")

    p_ren = sub.add_parser("render", help="Render voiceover, procedural SFX, interactive player, and 1080p MP4 from storyboard.json.")
    p_ren.add_argument("storyboard", help="Path to storyboard JSON")
    add_render_flags(p_ren)
    p_ren.set_defaults(func=cmd_render)

    p_scn = sub.add_parser("render-scene", help="Render a continuous GSAP word-synced SVG choreography scene (scene.json + choreography.js).")
    p_scn.add_argument("scene_dir", help="Directory containing scene.json and choreography.js")
    p_scn.add_argument("--tts", choices=["edge", "piper", "chatterbox", "gemini"], help="TTS engine: 'gemini' (Gemini 3.8 Flash TTS), 'piper' (free local CPU), 'chatterbox', or 'edge'")
    p_scn.add_argument("--voice-ref", help="Optional 5-15s reference audio clip (.wav/.mp3) for Chatterbox zero-shot voice cloning")
    p_scn.add_argument("--no-audit", action="store_true", help="Skip automated overlap audit & contact sheet")
    add_render_flags(p_scn)
    p_scn.set_defaults(func=cmd_render_scene)

    p_aud = sub.add_parser("audit", help="Run 0.5s pairwise overlap audit + visual keyframe contact sheet on a rendered player.html.")
    p_aud.add_argument("player_html", help="Path to player.html")
    p_aud.add_argument("-o", "--out", help="Output contact sheet image path")
    p_aud.add_argument("--step", type=float, default=0.5, help="Overlap sweep resolution in seconds")
    p_aud.set_defaults(func=cmd_audit)

    p_ast = sub.add_parser("assets-search", help="Search free open-source SVG (Iconify) & archival photo (Wikimedia/Openverse) databases.")
    p_ast.add_argument("query", help="Search keyword (e.g. 'gavel', 'courthouse', 'honeybee')")
    p_ast.add_argument("--limit", type=int, default=12)
    p_ast.set_defaults(func=cmd_assets_search)

    p_cov = sub.add_parser("check-coverage", help="Audit an episode.json academic coverage checklist before rendering.")
    p_cov.add_argument("episode_json", help="Path to episode.json")
    p_cov.set_defaults(func=cmd_check_coverage)

    p_ep = sub.add_parser("render-episode", help="Compile a full 10-18 min multi-act chapter episode (episode.json -> 1 player + 1 MP4).")
    p_ep.add_argument("episode_json", help="Path to episode.json")
    p_ep.add_argument("--tts", choices=["edge", "piper", "chatterbox", "gemini"], help="TTS engine: 'gemini' (Gemini 3.8 Flash TTS), 'piper' (free local CPU), 'chatterbox', or 'edge'")
    p_ep.add_argument("--voice-ref", help="Built-in preset ('vlaams_rdh', 'vlaams_flemishguy', 'vlaams_nathalie') or 5-15s clip path")
    p_ep.add_argument("--no-audit", action="store_true", help="Skip per-act visual overlap audit")
    p_ep.add_argument("--skip-coverage-check", action="store_true", help="Allow rendering even if coverage_checklist has unmapped items")
    add_render_flags(p_ep)
    p_ep.set_defaults(func=cmd_render_episode)

    p_sh = sub.add_parser("build-shelf", help="Build reusable HD 3D CD-Towers & Top-Loader CD-Player shelf from rendered episodes.")
    p_sh.add_argument("sources", nargs="*", default=["output"], help="One or more rendered episode dirs or a parent output folder")
    p_sh.add_argument("-o", "--out", default="output/cd_shelf.html", help="Output standalone HTML path (or directory when --pwa is set)")
    p_sh.add_argument("--title", help="Custom course title on the 3D shelf")
    p_sh.add_argument("--subtitle", help="Custom subtitle")
    p_sh.add_argument("--single-file", action="store_true", help="Embed ALL acts, audio & assets into 1 portable offline HTML file")
    p_sh.add_argument("--pwa", action="store_true", help="Build a 4-file Offline Mobile PWA folder (index.html + sw.js + manifest + icon) for iPhone Safari & Android")
    p_sh.add_argument("--style", choices=["console", "3d"], default="console", help="Shelf UI style: 'console' (Apple x Nintendo tactile cassettes, default) or '3d' (WebGL CD towers)")
    p_sh.add_argument("--bitrate", default="56k", help="Mono MP3 bitrate in --single-file / --pwa mode (default: 56k)")
    p_sh.set_defaults(func=cmd_build_shelf)

    p_srv = sub.add_parser("serve", help="Serve a generated CD shelf HTML or --pwa folder over local Wi-Fi for phone access.")
    p_srv.add_argument("target", nargs="?", default="output/cd_shelf.html", help="Path to HTML file or --pwa folder")
    p_srv.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0)")
    p_srv.add_argument("--port", type=int, default=8765, help="Port (default: 8765)")
    p_srv.set_defaults(func=cmd_serve)

    p_bld = sub.add_parser("build", help="End-to-end: ingest chapter -> generate storyboard (Gemini) -> render video.")
    p_bld.add_argument("input", help="Path to chapter PDF/DOCX/PPTX/MD")
    p_bld.add_argument("--minutes", type=float, default=3.5)
    p_bld.add_argument("--theme", choices=["charcoal_lab", "archival_paper", "blueprint_matrix", "editorial_botanical"])
    p_bld.add_argument("--lang", default="auto", help="Output language (e.g. auto, en, nl, de, fr, es)")
    p_bld.add_argument("--model", default="gemini-2.5-flash")
    add_render_flags(p_bld)
    p_bld.set_defaults(func=cmd_build)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
