---
name: chapter-explained
description: Convert any academic chapter, lecture recording, PDF, or slide deck (in any language) into a true visual-metaphor explainer (continuous GSAP 3.13 + Flubber + Rough.js spatial morphing, zero PowerPoint bullet slides), expressive documentary narration with dramatic pauses, strict anti-overflow/anti-overlap QA, 1080p MP4 export, and Three.js 3D CD-tower Offline Mobile PWA libraries.
---

# SyllaBurn — Visual-Metaphor Documentary Choreography Skill

Turn academic chapters (`.pdf`, `.docx`, `.pptx`, `.md`, or transcribed lectures in **any language**) into **visual explainers** — never animated PowerPoint slides.

Think **"Honey -> Bee -> Hive"** or the **"WW1 orange biplane flying into a map that morphs into trenches"**: the voice explains the rules while the screen *enacts* the mechanism through one continuous physical/spatial world.

---

## Non-Negotiable Pedagogy & Visual Storytelling Laws

0. **MENTAL FOLDER STRUCTURE FIRST — THEN NATURAL CASSETTE SLICING (ZERO REPETITION).**
   - **Never** invent arbitrary 2–3 minute splits before understanding the whole chapter's structure.
   - **Phase 1 — Build the Concept Tree (`concept_tree`):** Before writing a single script line, map the entire chapter into a strict hierarchical folder tree (Single Source of Truth — every concept lives in **one** node):
     ```
     Chapter Root (e.g. Beslag)
     ├── 0. Foundation (what is it in the real world, why does it exist?)
     ├── 1. Branch A (e.g. Bewarend beslag)
     │   ├── General conditions
     │   ├── Sub-branch A1 (Roerend)
     │   ├── Sub-branch A2 (Onroerend)
     │   └── Sub-branch A3 (Onder derden)
     │       ├── Case 1 (Met machtiging)
     │       └── Case 2 (Zonder machtiging)
     └── 2. Branch B (e.g. Uitvoerend beslag)
         └── ...
     ```
   - **Phase 2 — Estimate Real 0% → 100% Teaching Duration per Branch:** Calculate how long each branch genuinely needs at calm documentary cadence (~125–140 words/min + visual pauses + concrete examples + exam traps).
   - **Phase 3 — Slice Cassettes ONLY at Natural Tree Boundaries:**
     - **Never** chop inside a tightly coupled parent→child chain (doing so forces you to re-explain the parent concept 5–10× across separate videos).
     - Let a cohesive branch become **one complete cassette** (whether that is **4 min, 8 min, or 14 min** — length follows the knowledge tree, never an artificial timer!).
     - Later cassettes may reference an earlier branch in 1 brief callback sentence instead of re-teaching it from scratch.
   - **The Concept Tree IS the Visual Camera World:** Start on the parent landscape, then physically zoom `#cam` *into* Branch A → Sub-branch A3 → Case 1 vs. Case 2 so the viewer builds a lasting spatial mental map of the folder hierarchy.

1. **EXPLAIN FROM 0% TO 100% — ZERO ASSUMED PRIOR KNOWLEDGE.**
   - **Never** treat the video as a quick recap for someone who already knows the jargon. Teach every chapter as if the viewer is encountering the subject for the **very first time**.
   - **Concrete Reality Before Jargon:** Before naming an article, formula, or technical term (e.g., *service of process / betekening*, *notice / kennisgeving*, *forfeiture deadline / vervaltermijn*), ALWAYS explain in plain everyday language: **(a) what it literally is in the real world, (b) who performs it, (c) why the rule exists, and (d) what breaks if you get it wrong.**
   - **Visualize the Explanation Itself:** Don't just put an abstract badge on screen — depict the concrete real-world mechanism (e.g., a bailiff knocking on a house door vs. a clerk mailing a letter to a mailbox; a safe waiting-period buffer vs. a deadline cliff) so the viewer *sees* why the rule works.

2. **NO POWERPOINT SLIDES, NO CARD-GRIDS & NO BULLET LISTS (TRUE PHYSICAL VISUALIZATION — WPO 5 CASSETTE 1 GOLD STANDARD).**
   - **Never** lay out 2–3 rectangular `<rect>` cards filled with an icon + title + 3 text lines and fade them in one by one — that is a glorified PowerPoint slide, NOT visual storytelling.
   - **Every concept MUST be physically enacted by drawn props and motion** (Gold Standard: *WPO 5 Cassette 1*): a baseball bat swinging at a front door and hitting a stop barrier; an X-ray beam sweeping across a living room shielding schoolbags while seizing an espresso machine; a drawn IKEA wardrobe crossed out for future goods; a translucent glass bell jar dropping over a car so a Facebook Marketplace icon literally bounces off it; a sweeping radar firing scattered pellets vs. a focused laser beam.
   - **Hard screen-density ceiling:** keep **≤ 15–20 visible words** on screen at any instant (short physical labels, numbers, and full statutory citations). The voice carries the explanation; the screen enacts the physical mechanism.
   - **Mandatory Statutory / Formula Citation Format (NEVER BARE NUMBERS):** Whenever the narration mentions a legal article or statutory provision, it **MUST appear visibly on screen at that exact cue**, ALWAYS prefixed with **`ART.`** and followed by its **code/statute abbreviation** — e.g. **`ART. 3.36 BW`**, **`ART. 1413 GER.W.`**, **`ART. 40 WTG`**, **`ART. VI.83 WER`**, **`ART. 149 GW`**, **`ART. 458 SW.`**. Never display bare numbers like `3.36` or `861` without `ART.` and the statute name.
   - **One Cassette at a Time (No Blind Bulk Generation):** Author, render, visually audit (`0 overlaps / 0 overflows / 0 clips`), and inspect keyframes **one cassette at a time** so quality never degrades into template/card shortcuts.
3. **ONE CONTINUOUS PHYSICAL WORLD (Spatial Morphing, Camera Fly-Throughs & 4–7s Micro-Beats).**
   - Every transition from Concept A → Subconcept B must be **physical and continuous**:
     - Fly a hero object across the `#cam` panoramic world along a curved Bezier path via **`G.flyAlong(tl, '#hero', 'M ... C ...', dur, t)`** (`MotionPathPlugin`).
     - Morph any silhouette/icon smoothly into the next concept's shape via **`G.morphPath(tl, '#shape', pathA, pathB, dur, t)`** (`flubber` + GSAP).
     - Zoom `#cam` straight *through* a door, envelope, barrier, calendar date, or magnifying lens via **`G.camTo(tl, '#cam', cx, cy, zoom, rotDeg, dur, t)`** to reveal the subconcept's world inside.
     - Add organic hand-drawn documentary sketches, callout rings, arrows, and cross-hatched highlights via **`G.sketch('#layer', 'circle'|'rectangle'|'line'|'path', args, opts)`** (`rough.js`).
   - **Zero Dead-Air Rhythm (4–7s Beat Rule):** Never let the screen sit static for > 12 seconds while the narrator talks through 3–5 points. Trigger a camera zoom (`G.camTo`), spotlight dim/highlight, animated prop, or Rough.js ink callout every **4–7 seconds**.
   - **Zero Crossfade Word Bloat:** Finish `G.vacate(tl, '#phaseA', tNext - 0.55, 0.35)` at least `0.20s` *before* `#phaseB` fades in so `max_visible_words` never spikes above `24`.
   - **Audio + Slide Dual-Source Cross-Check:** When lecture recordings exist alongside slides, ALWAYS cross-reference both — slides anchor exact spelling, statutory article numbers, and structure (never trust raw Whisper spelling on legal jargon), while audio anchors oral metaphors, intuition, and explicit *"not required in detail for the exam"* exclusions.
   - Use real open-source assets declared in `scene.json["assets"]` (`iconify` 200k+ SVGs, `archival` Wikimedia/Openverse CC0 photos, `local_cutout` die-cut paper stickers).
4. **ZERO TEXT OVERFLOW & ZERO OVERLAPS (Mathematically Enforced).**
   - Put **`data-fit-width="<maxPx>"`** on EVERY `<text>` inside a box, badge, or banner — `choreo_stage.html` automatically calls `G.fitText()` using `getComputedTextLength()` so text **never protrudes outside its frame**.
   - Compute dynamic connectors from real rendered bounds with **`G.connect('#from', '#to', opts)`** — never guess arrow coordinates by hand.
   - Always oversize background planes by `120px` bleed (`x=-120, y=-120, w=2160, h=1320`).
   - Run **`audit.py`** (`syllaburn render-scene ... --html-only`): it **hard-fails** on:
     - `overflow_violations > 0` (any `<text>` sticking outside its `<rect>` frame)
     - `overlap_violations > 0` (any visible `<text>` colliding with another `<text>`, icon, or image — including inside cards!)
     - `clip_violations > 0` (any `<text>` clipped outside `1920×1080`)
     - Warns on `powerpoint_warning: true` (`max_visible_words > 26`).
   - **Visually inspect** `audit_contact_sheet.jpg` AND the full-res `qa_keyframes/*.png` before shipping.
5. **EXPRESSIVE DOCUMENTARY PACING, NATURAL INTONATION & BREATHING ROOM.**
   - Write spoken scripts like a great documentary narrator — short punchy sentences, rhetorical questions (`?`), contrasts, and explicit **`<pause s="0.7"/>`** tags at visual reveals and scene morphs.
   - **Primary Voice (`--tts gemini`, default `Iapetus`):** Use Gemini 3.8 TTS (`gemini-3.8-flash-tts` with automatic `gemini-3.8-flash-lite-tts` fallback) in cohesive studio takes (~2,600 chars) with calm, natural conversational documentary phrasing (zero theatrics, zero robotic pitch-shifting). Never use Edge TTS (`--tts edge`) when the user has vetoed it; keep `--tts piper` strictly as a 100%-offline CPU fallback.
   - Keep background music `"off"` or `"drop"` on ~35–45% of cues so narration leads cleanly at **+13.2 dB**.

---

## Stage API (`G`) Available Inside `choreography.js`

Define `function buildTimeline(svgRoot, tl, G, THEME)`:

- **Timing:** `G.at('bookmark_or_word', offsetS, fallbackS)`
- **Spatial Camera:** `G.camSet('#cam', cx, cy, zoom, rotDeg)` · `G.camTo(tl, '#cam', cx, cy, zoom, rotDeg, dur, t, ease)`
- **Visual Morphing & Motion:**
  - `G.morphPath(tl, '#pathId', fromD, toD, dur, t, ease)` — smooth Flubber SVG-to-SVG shape morph
  - `G.flyAlong(tl, '#propId', bezierD, dur, t, { autoRotate: true })` — curved GSAP MotionPath flight
  - `G.sketch('#parent', 'circle' | 'rectangle' | 'line' | 'path', args, opts)` — organic Rough.js hand-drawn ink/highlight
- **Real Assets & Editorial Props:**
  - `G.svgAsset('key', { id, x, y, width, height, color, opacity, rotate })`
  - `G.photoLayer('key', { id, x, y, width, height, opacity, clipId, filter })`
  - `G.dossierCard({ id, x, y, width, height, kicker, title, excerptLines, highlightIdx, stampText })`
  - `G.highlighterSweep(tl, '#id-hl', t)` · `G.stampSlam(tl, '#id-stamp', t)` · `G.analogWobble(tl, '#id', t0, t1)`
- **Layout Safety:**
  - `G.fitText('#textId', maxWidthPx)` (or automatic `data-fit-width="..."` attribute)
  - `G.connect('#from', '#to', { parentSel, fromSide, toSide, color, width, arrow: true })`
  - `G.calloutIn(tl, '#group', '#line', t, dur)` · `G.vacate(tl, '#group', t, dur)`

---

## Authoring & Build Commands

```bash
# 1. Discover real icons & archival imagery first
syllaburn assets-search "courthouse"

# 2. Verify 100% academic coverage_checklist mapping before rendering
syllaburn check-coverage path/to/episode.json

# 3. Render & visually audit a single act (hard-fails on overflow, overlap, or clipping)
syllaburn render-scene path/to/act_01 --tts piper --out output/act_01 --html-only

# 4. Compile full multi-act chapter episode + 1080p MP4
syllaburn render-episode path/to/episode.json --tts piper --out output/chapter_01

# 5. Build 3D CD-tower shelf & Offline Mobile PWA (iPhone Safari + Android)
syllaburn build-shelf output --pwa --out output/course_pwa --title "Course Title"
syllaburn serve output/course_pwa
```
