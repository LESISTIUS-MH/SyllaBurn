<p align="center">
  <img src="docs/syllaburn-banner.png" alt="SyllaBurn — Syllabus to 3D Explainer Discs" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Three.js-WebGL-000000?logo=threedotjs&logoColor=white" alt="Three.js" />
  <img src="https://img.shields.io/badge/GSAP-3.13-88CE02" alt="GSAP 3.13" />
  <img src="https://img.shields.io/badge/license-MIT-22C55E" alt="MIT License" />
</p>

**SyllaBurn** compiles academic documents (`.pdf`, `.docx`, `.pptx`, `.md`, `.txt`) in any language into synchronized GSAP 3.13 motion-graphic explainers, 1080p MP4 videos, interactive Three.js 3D CD-tower libraries, and portable single-file offline HTML bundles.

---

## Features

- **Document Ingestion** — Extracts structured sections, headings, and key metrics from PDF (PyMuPDF), DOCX, PPTX, Markdown, and plain text.
- **Open-Source Asset Pipeline** — Resolves and caches vector icons (Iconify) and CC0/CC archival imagery (Wikimedia Commons / Openverse) with Pillow duotone grading and die-cut paper cutouts.
- **GSAP 3.13 Motion Stage** — Single continuous `#cam` camera rig with `DrawSVG`, `MotionPath`, `MorphSVG`, word-level `<bookmark/>` timing, dossier cutouts, and `getBBox()` connectors.
- **Multi-Engine Neural Narration** — Local offline CPU synthesis via Piper ONNX (`--tts piper`), Chatterbox Multilingual cloud synthesis (`--tts chatterbox`), Edge TTS (`--tts edge`), or external audio tracks (`--audio-file`).
- **Multi-Act Coverage Gate** — Compiles modular acts into a unified chapter player (`episode_player.html`), lossless `episode.mp4`, and `chapters.txt`, verified against a `coverage_checklist`.
- **3D CD-Tower Library & Offline Export** — Generates a Three.js PBR WebGL studio where each chapter is a CD tower and each act is a playable jewel case + iridescent disc. Supports `--single-file` compilation into one self-contained HTML file with deduplicated assets and compressed mono MP3 audio for offline mobile playback.
- **Visual QA & Parallel Export** — Automated 0.5 s pairwise text/element overlap detection, 1080p keyframe inspection, and multi-worker Chromium-to-FFmpeg rendering.

---

## Installation

Requires Python 3.10+.

```bash
git clone https://github.com/LESISTIUS-MH/SyllaBurn.git
cd SyllaBurn
pip install -e .
python -m playwright install chromium   # required for 1080p MP4 export and visual QA
```

Optional extras:

```bash
pip install -e ".[dev]"      # pytest
pip install -e ".[whisper]"  # faster-whisper audio alignment
pip install -e ".[gemini]"   # Google GenAI SDK
```

---

## CLI Usage

Both `syllaburn` and `chapter-explained` invoke the CLI.

### 1. Ingest a source document

```bash
syllaburn ingest path/to/chapter.pdf --out chapter_digest.json
```

### 2. Search cached open-source visual assets

```bash
syllaburn assets-search "microscope"
```

### 3. Render a single scene act

```bash
# Interactive HTML + visual overlap audit
syllaburn render-scene path/to/scene_dir --out output/act_01 --html-only

# 1080p MP4 with local offline Piper voiceover
syllaburn render-scene path/to/scene_dir --tts piper --voice en_US-ryan-medium --out output/act_01 --fps 24

# Custom external voiceover track
syllaburn render-scene path/to/scene_dir --audio-file narration.mp3 --out output/act_01
```

### 4. Validate coverage and compile a multi-act chapter episode

```bash
syllaburn check-coverage path/to/episode.json
syllaburn render-episode path/to/episode.json --tts piper --voice en_US-ryan-medium --out output/chapter_01
```

### 5. Build the 3D CD-tower library & Offline Mobile PWA

```bash
# Linked local 3D shelf (desktop)
syllaburn build-shelf output --out output/cd_shelf.html --title "Course Title"

# Single-file offline HTML (desktop & Android Chrome)
syllaburn build-shelf output --single-file --out output/course_offline.html --title "Course Title"

# 4-file Offline Mobile PWA (iPhone Safari & Android — works in Airplane Mode)
syllaburn build-shelf output --pwa --out output/course_pwa --title "Course Title"

# Preview any shelf or PWA folder on your phone over local Wi-Fi
syllaburn serve output/course_pwa
```

#### Installing on iPhone (100% Offline, No Extra App)

iOS blocks JavaScript and WebGL inside the Files/WhatsApp local preview and does not open local `.html` files in Safari. To run a course completely offline on iPhone:

1. Build a PWA folder with `syllaburn build-shelf output --pwa --out output/course_pwa`.
2. Drop the `course_pwa/` folder onto any static HTTPS host (e.g. [Netlify Drop](https://app.netlify.com/drop) or Cloudflare Pages).
3. Open the URL once in **Safari** on iPhone, wait for `Offline opgeslagen ✓`, then tap **Share → Add to Home Screen**. The Service Worker caches all chapters, 3D models, and audio locally for full Airplane Mode playback.

---

## AI Agent Skill

SyllaBurn ships an authoring skill at [`skills/chapter-explained/SKILL.md`](skills/chapter-explained/SKILL.md) defining the scene schema, asset contract, coverage checklist rules, and GSAP choreography API (`G.at`, `G.svgAsset`, `G.photoLayer`, `G.dossierCard`, `G.connect`, `G.camTo`). Point your coding agent to this file when authoring new chapters from source material.

---

## Repository Structure

```text
├── docs/                                # Project banner and icon assets
├── skills/chapter-explained/SKILL.md    # AI agent authoring specification
├── spec/editorial-grammar.json          # Pacing, typography, and audio-mix defaults
├── src/chapter_explained/
│   ├── align.py                         # Word-level <bookmark/> & Whisper alignment
│   ├── assets.py                        # Iconify SVG & Wikimedia/Openverse fetcher
│   ├── audio_mix.py                     # Procedural SFX & ducked ambient mix
│   ├── audit.py                         # Overlap audit & 1080p keyframe capture
│   ├── chatterbox_tts.py                # Chatterbox Multilingual TTS client
│   ├── choreography.py                  # GSAP scene compiler
│   ├── cli.py                           # CLI entrypoint
│   ├── episode.py                       # Multi-act compiler & coverage validator
│   ├── gsap_vendor.py                   # GSAP 3.13 local cache/inliner
│   ├── ingest.py                        # PDF, DOCX, PPTX, Markdown extractor
│   ├── piper_tts.py                     # Local ONNX Piper TTS + disk cache
│   ├── renderer.py                      # Multi-worker Chromium -> FFmpeg renderer
│   ├── shelf.py                         # 3D CD-tower & --single-file offline compiler
│   ├── three_vendor.py                  # Three.js UMD local cache/inliner
│   └── templates/                       # cd_shelf.html, choreo_stage.html, episode_player.html
└── tests/test_pipeline.py               # Automated test suite
```

---

## Testing

```bash
pytest -v
```

---

## License

[MIT](LICENSE)
