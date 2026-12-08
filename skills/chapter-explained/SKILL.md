---
name: chapter-explained
description: Convert any university textbook chapter, lecture notes, PDF, or research paper (in Dutch, Flemish, English, or any language) into a copyright-free mixed-media editorial explainer video using real open-source assets (Iconify 200k+ SVGs, Wikimedia Commons / Openverse CC0 archival prints, die-cut paper stickers), ONE persistent GSAP 3.13 single-timeline world (#cam), audio-first Whisper/TTS word-level synchronization (<bookmark/> & @word), full-res 1080p visual QA + 0.5s overlap auditing, and deterministic MP4 export.
---

# SyllaBurn — Mixed-Media Editorial Choreography Skill

Turn academic chapters (PDF, DOCX, PPTX, Markdown, or lecture notes in **any language**) into synchronized GSAP 3.13 documentary explainers, 3D CD-tower libraries, and single-file offline HTML bundles — with **zero** third-party branding, copyrighted assets, or hand-coded programmer-art boxes.

Built on verified open-source craft patterns from `heygen-com/hyperframes` (`vox-explainer`), `BusyBee3333/animated-explainer-skills`, `EMBLEM-NLP/svg-motion-skills`, `lovisdotio/motion2code`, `ManimCommunity/manim-voiceover`, and `iconify/iconify` + Wikimedia Commons / Openverse CC0 archives.

---

## Hard Rules — NEVER Violate These

1. **ZERO Hand-Typed LLM Programmer-Art SVGs.** Never draw documents, gavels, buildings, scales, animals, or props with primitive `<rect>` + 4 gray `<line>`s. Every scene MUST declare real visual assets in `scene.json["assets"]`:
   - **Vectors (200,000+ SVGs, free):** `{"type": "iconify", "icon": "game-icons:gavel"}` (or search via `chapter-explained assets-search <query>`).
   - **Archival Prints / Photos (CC0 / CC, free):** `{"type": "archival", "query": "...", "source": "wikimedia", "treatment": "duotone", "tint": ["#0D1017", "#3B4A66"]}` (auto-cached & graded in `assets.py`).
   - **Die-Cut Paper Collage Stickers:** `{"type": "local_cutout", "path": "...", "make_sticker": true}` (uses `assets.make_paper_cutout()` for crisp white torn-paper border + drop shadow).
   - **Primary-Source Law / Textbook Cutouts:** Use `G.dossierCard({...})` (tilted tactile printed sheet, paperclip, serif excerpt, animated marker highlighter sweep `G.highlighterSweep`, and rubber stamp slam `G.stampSlam`).
2. **Fill 65–85% of the 1920×1080 Frame (No Empty Void Diagrams).**
   - Alternate rich dark charcoal/slate textured worlds (`#111318` / `#1A1E28`) with warm archival newsprint/parchment worlds (`#F4EFE5`) across acts.
   - Always oversize zone backgrounds by `120px` bleed (`x=-120, y=-120, w=2160, h=1320`) so camera zooms/pans never expose black viewport seams.
   - Use bold editorial display scale: `.term-hero` (Oswald `44–96px`), `.term-editorial` (Playfair Display `48–72px`), `.term-label` (`26–36px`), reserving `.term-mono` (`17–22px`) strictly for compact citations/articles.
3. **ZERO Hand-Guessed Floating Arrow Coordinates.** Never invent arbitrary Bezier `d="M ... C ..."` paths between boxes. Compute connectors dynamically from actual rendered `getBBox()` anchors with `G.connect('#fromId', '#toId', { fromSide, toSide, color, width, arrow: true })` so arrows mathematically touch their targets.
4. **No Slide Decks & Zero Fluff Text.** Build ONE persistent `#cam` panoramic world where camera pushes in, pulls back, and pans continuously across zones. Display ONLY key terminology, highlighted clauses, numbers, opposites, and article citations — never explanatory paragraphs.
5. **Audio-First, Word-Synced Timeline:** Synthesize or ingest the narration track FIRST (built-in multilingual neural TTS or external **ElevenLabs / VoiceStudio** audio aligned via **Whisper**), then bind every animation to exact `<bookmark mark="..."/>` timestamps via `G.at(...)`.
6. **Mandatory Full-Res Visual QA Gate:** Run `chapter-explained render-scene ... --html-only`, then **visually inspect BOTH `audit_contact_sheet.jpg` AND the full-res 1920×1080 PNGs in `qa_keyframes/`** plus `audit_report.json`. Do NOT deliver or render MP4 until `overlap_violations == []`, `console_errors == []`, `avg_empty_bg_pct < 45%`, and every connector/label/cutout is visually verified crisp.

---

## Authoring Workflow

### Step 1: Discover Real Assets First
```bash
chapter-explained assets-search "gavel"
chapter-explained assets-search "Palais de Justice Brussels"
```

### Step 2: Author `scene.json` (Audio-First + Real Assets + Bookmarks)
```json
{
  "title": "Topic Title",
  "language": "nl",
  "theme": "charcoal_lab",
  "voice": "nl-BE-ArnaudNeural",
  "assets": {
    "backdrop": { "type": "archival", "query": "Palais de Justice Brussels architecture", "source": "wikimedia", "treatment": "duotone", "tint": ["#0D1017", "#3B4A66"] },
    "gavel_sticker": { "type": "local_cutout", "path": "assets_cache/cutouts/gavel_sticker.png" },
    "flag_be": { "type": "iconify", "icon": "circle-flags:be" }
  },
  "narration": "<bookmark mark='start'/>Spoken script in Dutch, English, or any language with <bookmark mark='term1'/>inline timing anchors...",
  "sfx_cues": [
    { "cue": "term1", "sfx": "pop", "music": "on", "offset_s": 0.0 }
  ]
}
```
- **Free Chatterbox Multilingual V3 (Cloud-GPU, zero API key, built-in AN-Vlaams default):** Pass `--tts chatterbox` (defaults to the clean AN-Vlaams `vlaams_rdh` preset for `nl`, or choose `--voice-ref vlaams_flemishguy` / `vlaams_nathalie` / any local 5–15s `.wav`/`.mp3` clip). Set a free `HF_TOKEN` env var for generous ZeroGPU quota on full chapters.
- **External ElevenLabs / VoiceStudio audio:** Pass `--audio-file studio_vo.mp3` (aligned automatically via local Whisper).
- **Audio mix discipline:** Keep `music` set to `"off"` or `"drop"` on ~35–45% of cues so narration leads cleanly at **+13.2 dB**.

### Step 3: Author `choreography.js` (GSAP 3.13 + Editorial Helpers `G`)
Define `buildTimeline(svgRoot, tl, G, THEME)`:
- **Asset embeds:** `G.photoLayer('backdrop', {...})`, `G.svgAsset('flag_be', {...})`, `G.dossierCard({...})`
- **Dynamic connectors:** `G.connect('#source', '#target', { parentSel: '#connectors', fromSide: 'right', toSide: 'left', color, width: 7, arrow: true })`
- **Signature editorial moves:** `G.highlighterSweep(tl, '#id-hl', t)`, `G.stampSlam(tl, '#id-stamp', t)`, `G.analogWobble(tl, '#sticker', t0, t1)`, `G.camTo(tl, '#cam', cx, cy, zoom, rotDeg, dur, t)`
- **Deterministic resets:** Start with `gsap.set(...)` using `autoAlpha: 0` (never bare `opacity: 0`) and `svgOrigin: "x y"` (never pixel `transformOrigin`).

### Step 4: Render, Visually Audit Full-Res Keyframes, Export MP4 & 3D Shelf
```bash
# 1. Audio-first render + 0.5s overlap sweep + 6 full-res 1080p QA PNGs + contact sheet:
syllaburn render-scene path/to/scene_dir --out output/act_01 --html-only

# 2. Inspect output/act_01/audit_contact_sheet.jpg, qa_keyframes/*.png & audit_report.json!
#    Verify passed=true (0 overlaps, 0 console errors, rich visual fill).

# 3. Export deterministic 1080p MP4 with unlimited local offline Piper TTS (or --tts chatterbox / --audio-file):
syllaburn render-scene path/to/scene_dir --tts piper --voice en_US-ryan-medium --out output/act_01 --fps 24

# 4. Build the interactive 3D CD-tower shelf (or --single-file for 100%-offline phone sharing):
syllaburn build-shelf output --out output/cd_shelf.html --title "My Course"
syllaburn build-shelf output --single-file --out output/course_offline.html --title "My Course"
```

---

## Full University Chapters: 1 Chapter = 1 Complete 10–18 Min Episode (Zero Academic Loss)

NEVER over-summarize a dense university chapter into a shallow 90-second skim, and NEVER shatter one course into 10,000 tiny clips. Use the **Multi-Act Episode Compiler** so **1 chapter = 1 cohesive 10–18 minute episode** (6–12 episodes for a whole course):

1. **Extract a mandatory `coverage_checklist` BEFORE writing narration:** list every exam-critical definition, cumulative condition, exception, statutory article/formula, case/example, and contrast from the chapter.
2. **Partition into 4–8 modular acts (`acts/act_01/` .. `acts/act_08/`, ~1.5–2.5 min each):**
   - `act_01` — Concrete cold-open case + chapter roadmap
   - `act_02..act_06` — One core mechanism per act in full academic depth (all exceptions, thresholds, articles, traps), alternating dark charcoal and warm archival visual worlds with a curiosity re-hook every ~2 min
   - `act_07` — Unified decision tree / exam contrast summary
3. **Declare `episode.json` mapping every `coverage_checklist` concept to an act + required `keywords`, then audit & compile:**
```bash
# Verify 100% academic coverage BEFORE rendering (fails if any concept/keyword is missing):
chapter-explained check-coverage my_chapter/episode.json

# Compile all acts into 1 unified episode_player.html (clickable chapters + coverage index) + 1 seamless episode.mp4:
chapter-explained render-episode my_chapter/episode.json --tts chatterbox --voice-ref vlaams_rdh --out output/hoofdstuk_04
```
