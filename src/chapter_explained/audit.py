"""Automated 0.5s pairwise overlap auditor + full-res 1920x1080 PNG visual QA + frame-fill check."""

from __future__ import annotations

import io
import math
import os
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from .renderer import _find_chromium_executable

OVERLAP_AUDIT_JS = r"""
() => {
  window.__ovlAuditAt = function(t, minPen = 10) {
    window.anim.seek(t);
    const root = document.getElementById('world') || document.getElementById('scene-svg');
    const sb = root.getBoundingClientRect();
    const sc = sb.width / 1920;
    const cands = [];

    // Inspect visible text-bearing blocks & marked props inside #world or #scene-svg
    root.querySelectorAll('text, [data-audit-box], [data-prop]').forEach(el => {
      let cur = el;
      let effOpacity = 1;
      while (cur && cur !== root.parentElement) {
        const cs = getComputedStyle(cur);
        if (cs.visibility === 'hidden' || cs.display === 'none') return;
        effOpacity *= parseFloat(cs.opacity || '1');
        if (effOpacity < 0.25) return;
        cur = cur.parentElement;
      }
      const b = el.getBoundingClientRect();
      if (b.width < 12 || b.height < 12) return;
      if (b.right < sb.left || b.left > sb.right || b.bottom < sb.top || b.top > sb.bottom) return;
      cands.push({
        el, b,
        id: el.id || (el.textContent || '').trim().slice(0, 24) || el.tagName,
        ok: el.getAttribute('data-ovl-ok') || (el.closest('[data-ovl-ok]')?.getAttribute('data-ovl-ok') || ''),
      });
    });

    const violations = [];
    for (let i = 0; i < cands.length; i++) {
      for (let j = i + 1; j < cands.length; j++) {
        const A = cands[i], B = cands[j];
        if (A.el.contains(B.el) || B.el.contains(A.el)) continue;
        if (A.ok && A.ok === B.ok) continue;
        if (A.el.closest('[data-callout-group]') && A.el.closest('[data-callout-group]') === B.el.closest('[data-callout-group]')) continue;
        const L = Math.max(A.b.left, B.b.left), R = Math.min(A.b.right, B.b.right);
        const T = Math.max(A.b.top, B.b.top), Bo = Math.min(A.b.bottom, B.b.bottom);
        const w = (R - L) / sc, h = (Bo - T) / sc;
        if (w > minPen && h > minPen) {
          violations.push({ t: +t.toFixed(2), a: A.id, b: B.id, pen_px: Math.round(Math.min(w, h)) });
        }
      }
    }
    return violations;
  };
}
"""


def _estimate_empty_bg_pct(im: Image.Image) -> float:
    """Estimate fraction of frame dominated by uniform background color (catches >45% empty desert)."""
    small = np.asarray(im.resize((240, 135)), dtype=np.float32)
    # Sample top-center and outer margins as background proxy
    border = np.vstack([small[2, :, :], small[-3, :, :], small[:, 2, :], small[:, -3, :]])
    bg_med = np.median(border, axis=0)
    dist = np.sqrt(np.sum((small - bg_med) ** 2, axis=2))
    return round(100.0 * float(np.mean(dist < 18.0)), 1)


def audit_scene_player(
    player_html: Path,
    out_sheet: Path,
    cues: dict[str, float] | None = None,
    step_s: float = 0.5,
    save_fullres_dir: Path | None = None,
    fullres_count: int = 6,
) -> dict[str, Any]:
    """Run 0.5s overlap sweep + save 6 full-res 1920x1080 PNG keyframes + contact sheet + empty-space check."""
    from playwright.sync_api import sync_playwright

    exe = _find_chromium_executable()
    if not exe:
        raise RuntimeError("No Chromium browser found for visual audit.")

    url = player_html.resolve().as_uri() + "?render=1"
    all_violations: list[dict[str, Any]] = []
    console_errors: list[str] = []
    fullres_files: list[str] = []
    empty_pcts: list[dict[str, Any]] = []

    with sync_playwright() as p:
        launch_kwargs: dict[str, Any] = {"headless": True, "args": ["--no-sandbox"]}
        if not (p.chromium.executable_path and os.path.exists(p.chromium.executable_path)):
            launch_kwargs["executable_path"] = exe

        browser = p.chromium.launch(**launch_kwargs)
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page.on("pageerror", lambda err: console_errors.append(str(err)))
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

        page.goto(url, wait_until="load")
        page.wait_for_function("() => window.__STAGE_READY === true && !!window.anim", timeout=15000)
        page.evaluate(OVERLAP_AUDIT_JS)

        dur = float(page.evaluate("() => window.anim.duration"))
        t = 0.5
        while t <= dur:
            v = page.evaluate("(t) => window.__ovlAuditAt(t, 10)", t)
            all_violations.extend(v)
            t += step_s

        # Build key visual moments from cues
        moments: list[tuple[str, float]] = []
        if cues:
            for name, ct in sorted(cues.items(), key=lambda kv: kv[1]):
                moments.append((name, min(max(0.15, ct + 0.55), max(0.2, dur - 0.15))))
        if not moments:
            moments = [(f"m{i+1}", (i / 11.0) * max(0.2, dur - 0.15)) for i in range(12)]

        if len(moments) > 16:
            idxs = [int(round(i * (len(moments) - 1) / 15)) for i in range(16)]
            moments = [moments[i] for i in idxs]

        # Select 6 evenly distributed key moments for FULL-RES 1920x1080 PNG inspection
        fullres_indices = set(
            int(round(i * (len(moments) - 1) / max(1, fullres_count - 1)))
            for i in range(min(fullres_count, len(moments)))
        )
        if save_fullres_dir:
            save_fullres_dir.mkdir(parents=True, exist_ok=True)

        cols = 4
        rows = max(1, math.ceil(len(moments) / cols))
        tw, th = 480, 270
        canvas = Image.new("RGB", (cols * tw, rows * th), (18, 18, 22))
        draw = ImageDraw.Draw(canvas)

        for idx, (lbl, mt) in enumerate(moments):
            page.evaluate("(t) => window.anim.seek(t)", mt)
            png_bytes = page.screenshot(type="png")
            im = Image.open(io.BytesIO(png_bytes)).convert("RGB")
            empty_pct = _estimate_empty_bg_pct(im)
            empty_pcts.append({"label": lbl, "t": round(mt, 2), "empty_bg_pct": empty_pct})

            if save_fullres_dir and idx in fullres_indices:
                fp = save_fullres_dir / f"qa_{len(fullres_files)+1:02d}_{lbl}.png"
                fp.write_bytes(png_bytes)
                fullres_files.append(str(fp))

            tile = im.resize((tw, th), Image.LANCZOS)
            r, c = divmod(idx, cols)
            canvas.paste(tile, (c * tw, r * th))
            tag = f"{idx + 1}. {lbl} ({mt:.1f}s)"
            draw.rectangle([c * tw + 6, r * th + 6, c * tw + min(tw - 8, 18 + len(tag) * 7), r * th + 28], fill=(16, 16, 20))
            draw.text((c * tw + 12, r * th + 11), tag, fill=(255, 255, 255))

        out_sheet.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(out_sheet, quality=92)
        browser.close()

    dedup: dict[str, dict[str, Any]] = {}
    for v in all_violations:
        k = f"{v['a']}|{v['b']}"
        if k not in dedup or v["pen_px"] > dedup[k]["pen_px"]:
            dedup[k] = v

    avg_empty = round(sum(x["empty_bg_pct"] for x in empty_pcts) / max(1, len(empty_pcts)), 1)
    return {
        "duration_s": round(dur, 2),
        "console_errors": console_errors,
        "overlap_violations": sorted(dedup.values(), key=lambda x: -x["pen_px"]),
        "avg_empty_bg_pct": avg_empty,
        "frame_fill_details": empty_pcts,
        "fullres_keyframes": fullres_files,
        "contact_sheet": str(out_sheet),
        "passed": len(console_errors) == 0 and len(dedup) == 0,
    }
