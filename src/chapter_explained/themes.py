"""Visual worlds, editorial grammar loading, and storyboard validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = REPO_ROOT / "spec" / "editorial-grammar.json"

DEFAULT_THEMES: dict[str, dict[str, Any]] = {
    "charcoal_lab": {
        "background": "#15171A",
        "surface": "#1F2329",
        "texture": "film_grain_crosshatch",
        "ink": "#F3F4F6",
        "muted_ink": "#9CA3AF",
        "accent_primary": "#00D4B8",
        "accent_secondary": "#FF6B57",
        "highlight_text": "#0B1114",
        "font_display": "Space Grotesk, Inter, Segoe UI, system-ui, sans-serif",
        "font_serif": "Newsreader, Georgia, Times New Roman, serif",
        "font_mono": "JetBrains Mono, Cascadia Code, Consolas, monospace",
    },
    "archival_paper": {
        "background": "#F5F2EB",
        "surface": "#FFFFFF",
        "texture": "graph_paper_grain",
        "ink": "#18181B",
        "muted_ink": "#52525B",
        "accent_primary": "#2563EB",
        "accent_secondary": "#DC2626",
        "highlight_text": "#FFFFFF",
        "font_display": "Space Grotesk, Inter, Segoe UI, system-ui, sans-serif",
        "font_serif": "Newsreader, Georgia, Times New Roman, serif",
        "font_mono": "JetBrains Mono, Cascadia Code, Consolas, monospace",
    },
    "blueprint_matrix": {
        "background": "#10121A",
        "surface": "#191C2B",
        "texture": "binary_dot_matrix",
        "ink": "#F8FAFC",
        "muted_ink": "#94A3B8",
        "accent_primary": "#7C3AED",
        "accent_secondary": "#38BDF8",
        "highlight_text": "#FFFFFF",
        "font_display": "Space Grotesk, Inter, Segoe UI, system-ui, sans-serif",
        "font_serif": "Newsreader, Georgia, Times New Roman, serif",
        "font_mono": "JetBrains Mono, Cascadia Code, Consolas, monospace",
    },
    "editorial_botanical": {
        "background": "#F6EFE6",
        "surface": "#FFFDF9",
        "texture": "warm_paper_speckle",
        "ink": "#1C1917",
        "muted_ink": "#57534E",
        "accent_primary": "#15803D",
        "accent_secondary": "#C2410C",
        "highlight_text": "#FFFFFF",
        "font_display": "Space Grotesk, Inter, Segoe UI, system-ui, sans-serif",
        "font_serif": "Newsreader, Georgia, Times New Roman, serif",
        "font_mono": "JetBrains Mono, Cascadia Code, Consolas, monospace",
    },
}

VALID_PRIMITIVES = {
    "kinetic_hook",
    "title_card",
    "section_question",
    "source_highlight",
    "quote_headline",
    "line_chart",
    "bar_chart",
    "scale_callout",
    "matrix_2x2",
    "timeline",
    "abstraction_ladder",
    "causal_flow",
    "proportional_compare",
    "comparison_split",
    "data_table_leader",
    "code_or_formula",
    "radial_venn_gauge",
    "icon_summary_strip",
}

VALID_SFX = {"none", "whoosh", "pop", "highlighter", "tick", "sting", "chime"}
VALID_MUSIC = {"on", "off", "swell", "drop"}


def load_grammar() -> dict[str, Any]:
    if SPEC_PATH.exists():
        return json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    return {"visual_worlds": DEFAULT_THEMES}


def get_theme(name: str) -> dict[str, Any]:
    grammar = load_grammar()
    worlds = grammar.get("visual_worlds", DEFAULT_THEMES)
    return worlds.get(name, DEFAULT_THEMES["charcoal_lab"])


def validate_storyboard(data: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for a storyboard dict against empirical craft rules."""
    errors: list[str] = []
    warnings: list[str] = []

    if not data.get("title"):
        errors.append("Missing top-level 'title'.")
    beats = data.get("beats")
    if not isinstance(beats, list) or len(beats) < 3:
        errors.append("'beats' must be a list of at least 3 scenes.")
        return errors, warnings

    theme = data.get("theme", "charcoal_lab")
    if theme not in DEFAULT_THEMES:
        warnings.append(f"Unknown theme '{theme}'; falling back to 'charcoal_lab'.")

    types_used: set[str] = set()
    music_off_count = 0
    has_title = False
    has_question = False
    prev_type = None

    for idx, beat in enumerate(beats):
        bid = beat.get("id", f"beat_{idx}")
        btype = beat.get("type")
        if btype not in VALID_PRIMITIVES:
            errors.append(f"[{bid}] Invalid primitive type '{btype}'.")
        else:
            types_used.add(btype)
            if btype == "title_card":
                has_title = True
                if idx == 0:
                    warnings.append(f"[{bid}] title_card is at beat 0; empirical grammar recommends a cold open first.")
            if btype == "section_question":
                has_question = True
            if btype == prev_type and btype not in ("kinetic_hook", "code_or_formula", "line_chart"):
                warnings.append(f"[{bid}] Repeated primitive '{btype}' back-to-back.")
            prev_type = btype

        if not beat.get("narration") and btype != "title_card":
            warnings.append(f"[{bid}] Empty narration on '{btype}'.")

        sfx = beat.get("sfx", "none")
        if sfx not in VALID_SFX:
            warnings.append(f"[{bid}] Unknown sfx '{sfx}'.")

        music = beat.get("music", "on")
        if music not in VALID_MUSIC:
            warnings.append(f"[{bid}] Unknown music mode '{music}'.")
        if music in ("off", "drop"):
            music_off_count += 1

        if not isinstance(beat.get("props"), dict):
            errors.append(f"[{bid}] Missing 'props' object.")

    if not has_title:
        warnings.append("No 'title_card' scene found.")
    if len(beats) >= 8 and not has_question:
        warnings.append("No 'section_question' re-hook beat found (recommended every ~60-90s).")
    if len(beats) >= 8 and len(types_used) < 5:
        warnings.append(f"Only {len(types_used)} distinct visual primitives used; aim for >=6 for editorial variety.")
    if len(beats) >= 6 and (music_off_count / len(beats)) < 0.2:
        warnings.append("Music bed is active on >80% of beats; empirical target is ~55-60% active with intentional dropouts.")

    return errors, warnings
