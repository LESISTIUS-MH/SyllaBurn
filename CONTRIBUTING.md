# Contributing to SyllaCette SP

## Development Setup

```bash
git clone https://github.com/LESISTIUS-MH/SyllaCette-SP.git
cd SyllaCette-SP
pip install -e ".[dev]"
```

For headless 1080p MP4 rendering and visual QA audits:

```bash
python -m playwright install chromium
```

## Running Tests

```bash
pytest
```

## Pull Request Guidelines

- Keep changes focused and course/language-agnostic.
- Do not commit generated media (`output/`, `.mp4`, `.wav`, `.mp3`), local caches (`assets_cache/`), secrets (`.env`), or personal course files (`examples/`, `transcripts/`, `opnames*/`).
- Ensure `pytest` passes before opening a pull request.
