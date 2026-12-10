<p align="center">
  <img src="docs/syllacette-sp-banner.png" alt="SyllaCette SP — Syllabus to Visual-Metaphor Cassette Console" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/GSAP-3.13-88CE02" alt="GSAP 3.13" />
  <img src="https://img.shields.io/badge/TTS-Gemini%20%7C%20Piper-F59E0B" alt="Gemini & Piper TTS" />
  <img src="https://img.shields.io/badge/PWA-1--File%20Offline-0F172A" alt="1-File Offline PWA" />
  <img src="https://img.shields.io/badge/license-MIT-22C55E" alt="MIT License" />
</p>

**SyllaCette SP** (*By Lesistius*) compiles academic syllabi, slide decks (`.pdf`, `.docx`, `.pptx`, `.md`, `.txt`), and lecture recordings in any language into synchronized **GSAP 3.13 visual-metaphor explainers**, studio-grade neural voiceovers, and a tactile **Apple × Game Boy Advance SP** offline cassette console.

---

## Features

- **Visual-Metaphor Motion Stage (GSAP 3.13 + Flubber + Rough.js)** — Single continuous `#cam` camera rig across a 4-zone `7680×1080` world with `DrawSVG`, `MotionPath`, Flubber SVG morphing, Rough.js ink overlays, Iconify vectors, and exact `<bookmark/>` audio sync.
- **Tactile Cassette Console (11 GBA SP Colorways)** — Landscape-locked hardware shell on pitch-black `#000000` with a 1:1 squircle chapter switcher, N-sided 3D prism chapter & cassette rack rotation, tactile press-in cassettes, `×0.25–×3` playback speed dial (`×1`, `×1.25`, `×1.5`, `×2`, `×3`, `×0.25`, `×0.50`, `×0.75`), and 11 switchable Game Boy Advance / SP shells (*Indigo, Arctic, Glacier, Fuchsia, Black, Spice, Platinum, Gold, Target Red, Midnight Blue, Jet Black*).
- **Studio Neural Narration & Disk Caching** — Supports **Gemini TTS (`Iapetus`)** with automatic multi-model quota fallback and content-hash `.wav` caching (`--tts gemini`), local offline CPU **Piper ONNX** (`--tts piper`), **Chatterbox Multilingual** (`--tts chatterbox`), or external audio tracks (`--audio-file`) with cached `faster-whisper` word alignment.
- **Single-File Offline HTML & Mobile PWA** — `--single-file` bundles all chapters, deduplicated assets, GSAP/Flubber/Rough.js, and compact 56 kbps mono MP3 narration into one portable `.html` file; `--pwa` emits a 4-file Service Worker PWA (`index.html`, `sw.js`, `manifest.webmanifest`, `icon.png`) for full Airplane Mode playback on iPhone Safari and Android Chrome.
- **Zero-Overlap Visual QA & Academic Coverage Gate** — Automated Playwright scrubbing verifies `0 overlaps`, `0 overflows`, `0 clips`, and `0 console errors`, generates a 16-frame contact sheet + full-res 1080p keyframes, and validates 100% `coverage_checklist` completion before compilation.

---

## Installation

Requires Python 3.10+.

```bash
git clone https://github.com/LESISTIUS-MH/SyllaBurn.git
cd SyllaBurn
pip install -e .
python -m playwright install chromium   # required for visual QA and 1080p MP4 export
```

Optional extras:

```bash
pip install -e ".[dev]"      # pytest
pip install -e ".[whisper]"  # faster-whisper audio alignment
pip install -e ".[gemini]"   # Google GenAI SDK
```

For Gemini TTS, place your API key in a local `.env` file (gitignored):

```env
GEMINI_API_KEY=your_api_key_here
```

---

## CLI Usage

`syllacette`, `syllaburn`, and `chapter-explained` all invoke the CLI.

### 1. Ingest a source document

```bash
syllacette ingest path/to/chapter.pdf --out chapter_digest.json
```

### 2. Render a single cassette scene

```bash
# Interactive HTML + automated visual QA (Gemini Iapetus voice)
syllacette render-scene path/to/scene_dir --tts gemini --out output/c1 --html-only

# 1080p MP4 with local offline Piper voiceover
syllacette render-scene path/to/scene_dir --tts piper --voice en_US-ryan-medium --out output/c1 --fps 24

# Custom external voiceover track
syllacette render-scene path/to/scene_dir --audio-file narration.mp3 --out output/c1
```

### 3. Validate coverage and compile a multi-cassette chapter

```bash
syllacette check-coverage path/to/episode.json
syllacette render-episode path/to/episode.json --tts gemini --out output/chapter_01 --html-only
```

### 4. Build the SyllaCette SP Offline Console & Mobile PWA

```bash
# Single-file offline console (desktop & Android Chrome)
syllacette build-shelf output --single-file --out output/course_syllacette_sp.html --title "Course Title"

# 4-file Offline Mobile PWA (iPhone Safari & Android — works in Airplane Mode)
syllacette build-shelf output --pwa --out output/course_pwa --title "Course Title"

# Classic Three.js 3D CD-Tower style (optional)
syllacette build-shelf output --style cd --single-file --out output/cd_shelf.html --title "Course Title"

# Preview over local Wi-Fi
syllacette serve output/course_pwa
```

#### Installing Offline on iPhone (Safari PWA)

iOS restricts JavaScript inside the Files/WhatsApp local preview. To run a course completely offline on iPhone:

1. Build a PWA folder with `syllacette build-shelf output --pwa --out output/course_pwa`.
2. Host `course_pwa/` on any static HTTPS host (e.g. [Netlify Drop](https://app.netlify.com/drop) or Cloudflare Pages).
3. Open the URL once in **Safari** on iPhone, wait for the offline cache badge, then tap **Share → Add to Home Screen**. All cassettes, graphics, and audio are cached locally for full Airplane Mode playback in landscape.

---

## AI Agent Authoring Skill

SyllaCette SP includes a complete agent authoring specification at [`skills/chapter-explained/SKILL.md`](skills/chapter-explained/SKILL.md) covering the visual-metaphor craft standard, one-cassette-at-a-time workflow, statutory/citation formatting rules, `coverage_checklist` contract, and GSAP choreography API (`G.at`, `G.svgAsset`, `G.morphPath`, `G.sketch`, `G.flyAlong`, `G.camTo`, `G.vacate`).

---

## Repository Structure

```text
├── docs/                                # SyllaCette SP banner and icon assets
├── skills/chapter-explained/SKILL.md    # AI agent authoring specification
├── spec/editorial-grammar.json          # Pacing, typography, and audio-mix defaults
├── src/chapter_explained/
│   ├── align.py                         # Word-level <bookmark/> & cached Whisper alignment
│   ├── assets.py                        # Iconify SVG & Wikimedia/Openverse fetcher
│   ├── audio_mix.py                     # Procedural SFX & ducked ambient mix
│   ├── audit.py                         # Zero-overlap Playwright QA & 1080p keyframes
│   ├── chatterbox_tts.py                # Chatterbox Multilingual TTS client
│   ├── choreography.py                  # GSAP single-timeline scene compiler
│   ├── cli.py                           # CLI entrypoint
│   ├── episode.py                       # Multi-cassette compiler & coverage validator
│   ├── gemini_tts.py                    # Gemini TTS (Iapetus) + multi-model fallback + WAV cache
│   ├── gsap_vendor.py                   # GSAP 3.13 + Flubber + Rough.js local inliner
│   ├── ingest.py                        # PDF, DOCX, PPTX, Markdown extractor
│   ├── piper_tts.py                     # Local ONNX Piper TTS + disk cache
│   ├── renderer.py                      # Multi-worker Chromium -> FFmpeg renderer
│   ├── shelf.py                         # SyllaCette SP console, 3D CD shelf & PWA compiler
│   ├── three_vendor.py                  # Three.js UMD local inliner
│   └── templates/                       # cassette_console.html, cd_shelf.html, choreo_stage.html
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
