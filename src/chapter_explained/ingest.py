"""Ingest university chapters from PDF, DOCX, PPTX, Markdown, or plain text."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any


def _extract_pdf(path: Path) -> list[dict[str, Any]]:
    import fitz  # PyMuPDF

    doc = fitz.open(str(path))
    sections: list[dict[str, Any]] = []
    for i, page in enumerate(doc):
        text = page.get_text("text").strip()
        if text:
            sections.append({"label": f"Page {i + 1}", "text": text})
    doc.close()
    return sections


def _extract_docx(path: Path) -> list[dict[str, Any]]:
    import docx

    d = docx.Document(str(path))
    sections: list[dict[str, Any]] = []
    cur_title = "Introduction"
    cur_lines: list[str] = []
    for p in d.paragraphs:
        t = p.text.strip()
        if not t:
            continue
        if p.style and p.style.name and p.style.name.lower().startswith("heading"):
            if cur_lines:
                sections.append({"label": cur_title, "text": "\n".join(cur_lines)})
                cur_lines = []
            cur_title = t
        else:
            cur_lines.append(t)
    if cur_lines:
        sections.append({"label": cur_title, "text": "\n".join(cur_lines)})
    return sections


def _extract_pptx(path: Path) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    with zipfile.ZipFile(path, "r") as zf:
        slide_names = sorted(
            (n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
            key=lambda s: int(re.search(r"(\d+)", s).group(1)),
        )
        for idx, name in enumerate(slide_names, 1):
            root = ET.fromstring(zf.read(name))
            texts = [el.text.strip() for el in root.iter() if el.tag.endswith("}t") and el.text and el.text.strip()]
            if texts:
                sections.append({"label": f"Slide {idx}", "text": "\n".join(texts)})
    return sections


def _extract_markdown_or_text(path: Path) -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    sections: list[dict[str, Any]] = []
    cur_title = path.stem.replace("_", " ").replace("-", " ").title()
    cur_lines: list[str] = []

    for line in raw.splitlines():
        m = re.match(r"^(#{1,3})\s+(.+)$", line.strip())
        if m:
            if cur_lines:
                sections.append({"label": cur_title, "text": "\n".join(cur_lines).strip()})
                cur_lines = []
            cur_title = m.group(2).strip()
        else:
            cur_lines.append(line)
    if cur_lines and "\n".join(cur_lines).strip():
        sections.append({"label": cur_title, "text": "\n".join(cur_lines).strip()})
    return sections


def ingest_chapter(path: Path) -> dict[str, Any]:
    """Read a chapter file and extract structured sections, key stats, and quotable sentences."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        sections = _extract_pdf(path)
    elif ext == ".docx":
        sections = _extract_docx(path)
    elif ext == ".pptx":
        sections = _extract_pptx(path)
    else:
        sections = _extract_markdown_or_text(path)

    full_text = "\n\n".join(f"## {s['label']}\n{s['text']}" for s in sections)
    words = re.findall(r"[A-Za-z0-9''-]+", full_text)

    # Extract notable numeric facts/percentages/years for chart & hook candidates
    stat_sentences: list[str] = []
    for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", full_text)):
        if re.search(r"\b(\d+(?:\.\d+)?%|\$[\d,.]+|\d{4}\b|\d+\s*(?:million|billion|thousand|x|times))", s, re.I):
            if 30 <= len(s) <= 220:
                stat_sentences.append(s.strip())

    return {
        "source_file": path.name,
        "title_guess": sections[0]["label"] if sections else path.stem,
        "word_count": len(words),
        "section_count": len(sections),
        "sections": sections,
        "candidate_stats": stat_sentences[:20],
        "full_text": full_text,
    }


def save_digest(digest: dict[str, Any], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(digest, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_path
