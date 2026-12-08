"""Generate editorial storyboards from ingested chapter digests via Gemini API."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from .themes import REPO_ROOT, load_grammar, validate_storyboard

SKILL_PATH = REPO_ROOT / "skills" / "chapter-explained" / "SKILL.md"


def build_prompt(
    digest: dict[str, Any],
    target_minutes: float = 3.5,
    theme_override: str | None = None,
    language: str = "auto",
) -> str:
    grammar = load_grammar()
    skill_text = SKILL_PATH.read_text(encoding="utf-8") if SKILL_PATH.exists() else ""
    target_words = int(target_minutes * 150)
    target_beats = max(8, int(target_minutes * 3.8))

    chapter_excerpt = digest.get("full_text", "")[:28000]
    theme_hint = f"Use theme '{theme_override}'." if theme_override else "Choose the single best visual world from: charcoal_lab, archival_paper, blueprint_matrix, editorial_botanical."
    lang_hint = (
        "Match the exact language of the source chapter (e.g., Dutch if the chapter is in Dutch, English if English) for ALL narration, titles, chart labels, and highlights, and set top-level \"language\" to its ISO code (e.g. \"nl\", \"en\")."
        if language == "auto"
        else f"Write ALL narration, titles, chart labels, and highlights in language '{language}', and set top-level \"language\": \"{language}\"."
    )

    return f"""You are an award-winning editorial documentary writer and motion-graphics director creating a university course explainer video.

Follow every rule in the editorial skill below:
{skill_text}

Empirical benchmarks:
{json.dumps(grammar.get("corpus_benchmarks", {}), indent=2)}

TASK:
Transform the following university chapter into a complete, strictly valid Storyboard JSON.
- Target length: ~{target_minutes:.1f} minutes (~{target_words} spoken words across ~{target_beats} beats).
- {theme_hint}
- {lang_hint}
- Output ONLY valid JSON matching the Storyboard JSON Schema (no markdown fences, no commentary).
- Open with a compelling paradox or real-world stake (cold_open) BEFORE the title_card.
- Use at least 7 distinct visual primitives from the 18 supported types.
- Include at least 1 realistic source_highlight quoting a real thesis excerpt from the chapter.
- Include at least 1 section_question around 60% through the video.
- Set music to "off" or "drop" on at least 35% of beats for authentic editorial contrast.
- End with an icon_summary_strip tying back to the opening hook.
- ZERO references to Vox, Netflix, or copyrighted brands.

CHAPTER SOURCE ({digest.get("source_file", "chapter")}):
{chapter_excerpt}
"""


def generate_storyboard_gemini(
    digest: dict[str, Any],
    model: str = "gemini-2.5-flash",
    target_minutes: float = 3.5,
    theme_override: str | None = None,
    language: str = "auto",
) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Either set GEMINI_API_KEY, or author/edit a storyboard.json directly (e.g., via your AI coding agent using skills/chapter-explained/SKILL.md) and run `chapter-explained render storyboard.json`."
        )

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    prompt = build_prompt(digest, target_minutes=target_minutes, theme_override=theme_override, language=language)
    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.65,
        ),
    )
    raw = resp.text.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.S)
    storyboard = json.loads(raw)

    errors, warnings = validate_storyboard(storyboard)
    if errors:
        raise ValueError(f"Generated storyboard failed validation: {errors}")
    if warnings:
        storyboard.setdefault("_validation_warnings", warnings)
    return storyboard
