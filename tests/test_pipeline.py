"""Automated verification tests for the SyllaBurn pipeline."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chapter_explained.audio_mix import mix_audio_track
from chapter_explained.chatterbox_tts import VOICE_PRESETS, _chunk_sentences
from chapter_explained.episode import render_episode, validate_episode_coverage
from chapter_explained.ingest import ingest_chapter
from chapter_explained.renderer import build_interactive_player
from chapter_explained.shelf import build_cd_shelf
from chapter_explained.themes import validate_storyboard
from chapter_explained.voice import synthesize_storyboard_voice


def _sample_markdown() -> str:
    return (
        "# Neural Networks and Gradient Descent\n\n"
        "## 1. Forward Propagation\n"
        "In 1969, early perceptrons struggled with non-linearly separable data. "
        "Modern multi-layer networks propagate activations forward through weighted layers "
        "and non-linear activation functions to produce predictions.\n\n"
        "## 2. Computing Loss\n"
        "A loss function measures the discrepancy between predicted values and ground-truth labels. "
        "Minimizing this scalar objective drives parameter optimization across thousands of examples.\n\n"
        "## 3. Backpropagation\n"
        "In 1986, Rumelhart, Hinton, and Williams popularized backpropagation, applying the chain rule "
        "from calculus to propagate error gradients efficiently from the output layer back to every weight.\n\n"
        "## 4. Parameter Updates\n"
        "Stochastic gradient descent updates each weight opposite the gradient scaled by a learning rate. "
        "Over repeated epochs, the network converges toward a low-loss representation of the training data.\n"
    )


def _sample_storyboard() -> dict:
    return {
        "title": "Backpropagation, Explained",
        "course": "Machine Learning 101",
        "theme": "charcoal_lab",
        "voice": "en-US-AndrewMultilingualNeural",
        "beats": [
            {
                "id": "b1",
                "type": "kinetic_hook",
                "narration": "How does a neural network with millions of weights learn from a single mistake?",
                "props": {"lines": ["MILLIONS OF WEIGHTS", "ONE MISTAKE"]},
                "sfx": "whoosh",
                "music": "on",
            },
            {
                "id": "b2",
                "type": "title_card",
                "narration": "Backpropagation, explained.",
                "props": {"kicker": "CHAPTER 01", "headline": "BACKPROPAGATION", "subtitle": "Learning by chain rule"},
                "sfx": "sting",
                "music": "on",
            },
            {
                "id": "b3",
                "type": "scale_callout",
                "narration": "In 1986, backpropagation unlocked efficient gradient computation across deep layers.",
                "props": {"number": "1986", "label": "Chain rule popularized for deep nets"},
                "sfx": "pop",
                "music": "off",
            },
            {
                "id": "b4",
                "type": "icon_summary_strip",
                "narration": "Compute the error, propagate partial derivatives backward, and nudge every weight downhill.",
                "props": {"title": "Key Takeaway", "items": ["Forward pass", "Loss gradient", "Weight update"]},
                "sfx": "chime",
                "music": "on",
            },
        ],
    }


def test_ingest_markdown(tmp_path: Path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    md_file = tmp_path / "chapter.md"
    md_file.write_text(_sample_markdown(), encoding="utf-8")
    digest = ingest_chapter(md_file)
    assert digest["word_count"] > 100
    assert digest["section_count"] >= 4
    assert any("1986" in s or "1969" in s for s in digest["candidate_stats"])


def test_validate_storyboard():
    sb = _sample_storyboard()
    errors, warnings = validate_storyboard(sb)
    assert errors == [], f"Unexpected errors: {errors}"
    assert warnings == [], f"Unexpected warnings: {warnings}"


def test_offline_audio_and_player_build(tmp_path: Path):
    sb = _sample_storyboard()
    timed, pcm_list = synthesize_storyboard_voice(sb, work_dir=tmp_path / "_work", offline_silent=True)
    assert timed["total_duration_s"] > 5.0
    assert timed["word_count"] > 25
    assert len(pcm_list) == len(sb["beats"])

    wav_path, mp3_path = mix_audio_track(timed, pcm_list, tmp_path)
    assert wav_path.exists() and wav_path.stat().st_size > 10_000
    assert mp3_path.exists() and mp3_path.stat().st_size > 2_000

    player_path = build_interactive_player(timed, mp3_path, tmp_path, embed_audio=False)
    html = player_path.read_text(encoding="utf-8")
    assert "__CHAPTER_EXPLAINED_PAYLOAD__" not in html
    assert "Backpropagation, Explained" in html
    assert "window.renderAtTime" in html


def test_chatterbox_chunking_and_presets():
    assert "vlaams_rdh" in VOICE_PRESETS
    long_text = (
        "Gradient descent minimizes a differentiable loss function by moving opposite the gradient. "
        "Each backward pass applies the chain rule layer by layer from outputs to inputs. "
        "When learning rates are too large, optimization diverges and oscillates wildly. "
        "When learning rates are well tuned, validation error steadily drops across epochs."
    )
    chunks = _chunk_sentences(long_text, max_chars=200)
    assert len(chunks) >= 2
    assert all(len(c) <= 200 for c in chunks)

    # Verify documentary prosody segmentation & explicit <pause/> tag parsing
    from chapter_explained.align import parse_bookmarks
    from chapter_explained.piper_tts import split_prosody_segments

    raw = "<bookmark mark='a'/>Stel je voor: een conflict! <pause s='0.85'/> <bookmark mark='b'/>Welke rechter kies je? De wet legt dit duidelijk vast in zeven heldere stappen."
    text_with_pauses, bms = parse_bookmarks(raw)
    assert bms["a"] == 0 and bms["b"] == 5
    segs = split_prosody_segments(text_with_pauses)
    assert len(segs) == 3
    assert segs[0]["kind"] == "emphasis" and abs(segs[0]["pause_after_s"] - 0.85) < 0.01
    assert segs[1]["kind"] == "question" and segs[1]["pause_after_s"] >= 0.70
    assert segs[2]["kind"] == "statement" and segs[2]["pause_after_s"] == 0.0


def test_episode_coverage_and_cd_shelf_compile(tmp_path: Path):
    for aid, title, narr in (
        ("act_01", "1. Forward Pass", "<bookmark mark='start'/>Activations flow forward through weighted layers."),
        ("act_02", "2. Chain Rule", "<bookmark mark='start'/>Backpropagation applies the chain rule to compute gradients."),
    ):
        adir = tmp_path / "acts" / aid
        adir.mkdir(parents=True, exist_ok=True)
        (adir / "scene.json").write_text(
            json.dumps({"title": title, "language": "en", "theme": "charcoal_lab", "narration": narr}),
            encoding="utf-8",
        )
        (adir / "choreography.js").write_text(
            "function buildTimeline(svgRoot, tl, G, THEME){ svgRoot.innerHTML = '<g id=\"cam\"><rect x=\"0\" y=\"0\" width=\"1920\" height=\"1080\" fill=\"#111\"/><text x=\"960\" y=\"540\" fill=\"#fff\" style=\"font-size:64px\">OK</text></g>'; }",
            encoding="utf-8",
        )

    ep_path = tmp_path / "episode.json"
    ep_data = {
        "title": "Chapter 1 — Neural Networks",
        "course": "Machine Learning",
        "language": "en",
        "coverage_checklist": [
            {"id": "c1", "concept": "Forward pass layers", "act": "act_01", "keywords": ["forward", "layers"]},
            {"id": "c2", "concept": "Chain rule gradients", "act": "act_02", "keywords": ["chain rule", "gradients"]},
        ],
        "acts": [
            {"id": "act_01", "title": "1. Forward Pass", "scene_dir": "acts/act_01"},
            {"id": "act_02", "title": "2. Chain Rule", "scene_dir": "acts/act_02"},
        ],
    }
    ep_path.write_text(json.dumps(ep_data, ensure_ascii=False), encoding="utf-8")

    cov_ok = validate_episode_coverage(ep_path)
    assert cov_ok["passed"] is True and cov_ok["coverage_pct"] == 100.0

    bad_ep = tmp_path / "bad_episode.json"
    bad_data = json.loads(json.dumps(ep_data))
    bad_data["coverage_checklist"].append({"id": "c3", "concept": "Dropout", "act": "act_02", "keywords": ["dropout"]})
    bad_ep.write_text(json.dumps(bad_data), encoding="utf-8")
    cov_bad = validate_episode_coverage(bad_ep)
    assert cov_bad["passed"] is False and len(cov_bad["missing_concepts"]) == 1

    out = tmp_path / "out_ep"
    res = render_episode(ep_path, out_dir=out, offline_silent=True, html_only=True, run_audit=False)
    assert Path(res["episode_player"]).exists()
    assert Path(res["chapters_txt"]).exists()
    assert len(res["acts"]) == 2
    assert "00:00 1. Forward Pass" in Path(res["chapters_txt"]).read_text(encoding="utf-8")

    # Linked 3D CD shelf
    shelf_html = tmp_path / "cd_shelf.html"
    sres = build_cd_shelf([out], out_html=shelf_html, course_title="ML Course", inline_vendors=False)
    assert Path(sres["shelf_html"]).exists()
    assert sres["tower_count"] == 1 and sres["disc_count"] == 2
    assert "ML Course" in shelf_html.read_text(encoding="utf-8")

    # Single-file offline 3D CD shelf
    offline_html = tmp_path / "cd_shelf_offline.html"
    ores = build_cd_shelf(
        [out],
        out_html=offline_html,
        course_title="ML Offline",
        inline_vendors=False,
        single_file=True,
    )
    assert Path(ores["shelf_html"]).exists()
    assert ores["single_file"] is True and ores["disc_count"] == 2
    offline_txt = offline_html.read_text(encoding="utf-8")
    assert "data:audio/mpeg;base64," in offline_txt
    assert "stageTemplate" in offline_txt

    # Offline Mobile PWA bundle (iPhone Safari + Android Home Screen)
    pwa_dir = tmp_path / "ml_pwa"
    pres = build_cd_shelf(
        [out],
        out_html=pwa_dir,
        course_title="ML Mobile PWA",
        inline_vendors=False,
        pwa=True,
    )
    assert pres["pwa"] is True and pres["single_file"] is True
    assert (pwa_dir / "index.html").exists()
    assert (pwa_dir / "sw.js").exists()
    assert (pwa_dir / "manifest.webmanifest").exists()
    assert (pwa_dir / "icon.png").exists()
    manifest = json.loads((pwa_dir / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["name"] == "ML Mobile PWA" and manifest["display"] == "standalone"
    assert "serviceWorker" in (pwa_dir / "index.html").read_text(encoding="utf-8")


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        test_ingest_markdown(base / "ingest")
        test_validate_storyboard()
        test_chatterbox_chunking_and_presets()
        test_offline_audio_and_player_build(base / "legacy")
        test_episode_coverage_and_cd_shelf_compile(base / "ep")
    print("ALL TESTS PASSED!")
