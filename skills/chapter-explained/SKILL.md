---
name: chapter-explained
description: Convert any academic chapter, lecture recording, PDF, or slide deck (in any language) into a true visual-metaphor explainer (continuous GSAP 3.13 + Flubber + Rough.js spatial morphing, zero PowerPoint bullet slides), expressive documentary narration with dramatic pauses, strict anti-overflow/anti-overlap QA, 1080p MP4 export, and Three.js 3D CD-tower Offline Mobile PWA libraries.
---

# SyllaBurn — Visual-Metaphor Documentary Choreography Skill

Turn academic chapters (`.pdf`, `.docx`, `.pptx`, `.md`, or transcribed lectures in **any language**) into **visual explainers** — never animated PowerPoint slides.

Think **"Honey -> Bee -> Hive"** or the **"WW1 orange biplane flying into a map that morphs into trenches"**: the voice explains the rules while the screen *enacts* the mechanism through one continuous physical/spatial world.

---

## Non-Negotiable Pedagogy & Visual Storytelling Laws

0. **EXPLAIN FROM 0% TO 100% — ZERO ASSUMED PRIOR KNOWLEDGE.**
   - **Never** treat the video as a quick recap for someone who already knows the jargon. Teach every chapter as if the viewer is encountering the subject for the **very first time**.
   - **Concrete Reality Before Jargon:** Before naming an article, formula, or technical term (e.g., *service of process / betekening*, *notice / kennisgeving*, *forfeiture deadline / vervaltermijn*), ALWAYS explain in plain everyday language: **(a) what it literally is in the real world, (b) who performs it, (c) why the rule exists, and (d) what breaks if you get it wrong.**
   - **Visualize the Explanation Itself:** Don't just put an abstract badge on screen — depict the concrete real-world mechanism (e.g., a bailiff knocking on a house door vs. a clerk mailing a letter to a mailbox; a safe waiting-period buffer vs. a deadline cliff) so the viewer *sees* why the rule works.
   - **Give Concepts Room to Breathe:** Explaining from 0% to 100% requires proper pacing (~2–3 min per act, ~10–18 min per chapter) — never cram 6 doctrines into 60 seconds.

1. **NO POWERPOINT SLIDES & NO BULLET LISTS.**
   - **Never** lay out `<rect>` boxes filled with 3–5 bullet sentences and cross-fade to the next box.
   - **Hard screen-density ceiling:** keep **≤ 15–20 visible words** on screen at any instant (2–5 word headlines, numbers, statutory articles, or single-word labels on physical diagrams). The voice carries the explanation; the screen visualizes the mechanism.
2. **ONE CONTINUOUS PHYSICAL WORLD (Spatial Morphing & Camera Fly-Throughs).**
   - Every transition from Concept A → Subconcept B must be **physical and continuous**:
     - Fly a hero object across the `#cam` panoramic world along a curved Bezier path via **`G.flyAlong(tl, '#hero', 'M ... C ...', dur, t)`** (`MotionPathPlugin`).
     - Morph any silhouette/icon smoothly into the next concept's shape via **`G.morphPath(tl, '#shape', pathA, pathB, dur, t)`** (`flubber` + GSAP).
     - Zoom `#cam` straight *through* a door, envelope, barrier, calendar date, or magnifying lens via **`G.camTo(tl, '#cam', cx, cy, zoom, rotDeg, dur, t)`** to reveal the subconcept's world inside.
     - Add organic hand-drawn documentary sketches, callout rings, arrows, and cross-hatched highlights via **`G.sketch('#layer', 'circle'|'rectangle'|'line'|'path', args, opts)`** (`rough.js`).
   - Use real open-source assets declared in `scene.json["assets"]` (`iconify` 200k+ SVGs, `archival` Wikimedia/Openverse CC0 photos, `local_cutout` die-cut paper stickers).
3. **ZERO TEXT OVERFLOW & ZERO OVERLAPS (Mathematically Enforced).**
   - Put **`data-fit-width="<maxPx>"`** on EVERY `<text>` inside a box, badge, or banner — `choreo_stage.html` automatically calls `G.fitText()` using `getComputedTextLength()` so text **never protrudes outside its frame**.
   - Compute dynamic connectors from real rendered bounds with **`G.connect('#from', '#to', opts)`** — never guess arrow coordinates by hand.
   - Always oversize background planes by `120px` bleed (`x=-120, y=-120, w=2160, h=1320`).
   - Run **`audit.py`** (`syllaburn render-scene ... --html-only`): it **hard-fails** on:
     - `overflow_violations > 0` (any `<text>` sticking outside its `<rect>` frame)
     - `overlap_violations > 0` (any visible `<text>` colliding with another `<text>`, icon, or image — including inside cards!)
     - `clip_violations > 0` (any `<text>` clipped outside `1920×1080`)
     - Warns on `powerpoint_warning: true` (`max_visible_words > 26`).
   - **Visually inspect** `audit_contact_sheet.jpg` AND the full-res `qa_keyframes/*.png` before shipping.
4. **EXPRESSIVE DOCUMENTARY PACING & BREATHING ROOM.**
   - Write spoken scripts like a great documentary narrator — short punchy sentences, rhetorical questions (`?`), contrasts, and explicit **`<pause s="0.7"/>`** tags at visual reveals and scene morphs.
   - Both `--tts piper` (local CPU, `length_scale=1.18`, dynamic per-sentence expressiveness) and `--tts edge` (sentence-by-sentence rate/pitch prosody) automatically slow down for questions (`?`) and punchlines (`!`), and inject `0.45–0.75s` breath pauses so animations have time to land.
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
