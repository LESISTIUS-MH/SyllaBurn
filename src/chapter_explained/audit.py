"""Automated 0.5s visual QA auditor: pairwise overlaps, text-box overflow, viewport clipping,
anti-PowerPoint word density, full-res 1920x1080 PNG keyframes, and contact sheet."""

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
  window.__ovlAuditAt = function(t, minPen = 8) {
    window.anim.seek(t);
    const root = document.getElementById('world') || document.getElementById('scene-svg');
    const sb = root.getBoundingClientRect();
    const sc = sb.width / 1920;

    function isVisible(el) {
      let cur = el;
      let effOpacity = 1;
      while (cur && cur !== root.parentElement) {
        const cs = getComputedStyle(cur);
        if (cs.visibility === 'hidden' || cs.display === 'none') return false;
        effOpacity *= parseFloat(cs.opacity || '1');
        if (effOpacity < 0.25) return false;
        cur = cur.parentElement;
      }
      return true;
    }

    const cands = [];
    const textEls = [];
    let visibleWords = 0;

    // 1. Inspect ALL visible text elements, icons/assets (excluding full-screen backdrops), and marked props
    root.querySelectorAll('text, [data-audit-box], [data-prop], g[data-asset], image[data-asset]').forEach(el => {
      if (!isVisible(el)) return;
      const b = el.getBoundingClientRect();
      const bw = b.width / sc, bh = b.height / sc;
      if (bw < 10 || bh < 10) return;
      if (b.right < sb.left || b.left > sb.right || b.bottom < sb.top || b.top > sb.bottom) return;

      const isText = el.tagName.toLowerCase() === 'text';
      // Skip giant full-bleed background photos/textures (they intentionally sit behind foreground elements)
      if (!isText && bw > 1400 && bh > 700) return;
      // Skip wrapper groups that contain <text> children (we audit their leaf <text> directly!)
      if (!isText && el.querySelector('text')) return;

      const ok = el.getAttribute('data-ovl-ok') || (el.closest('[data-ovl-ok]')?.getAttribute('data-ovl-ok') || '');
      const label = el.id || (el.textContent || '').trim().slice(0, 28) || el.getAttribute('data-asset') || el.tagName;
      const rec = { el, b, isText, id: label, ok };
      cands.push(rec);
      if (isText) {
        textEls.push(rec);
        const words = (el.textContent || '').trim().split(/\s+/).filter(Boolean);
        visibleWords += words.length;
      }
    });

    const overlaps = [];
    for (let i = 0; i < cands.length; i++) {
      for (let j = i + 1; j < cands.length; j++) {
        const A = cands[i], B = cands[j];
        if (A.el.contains(B.el) || B.el.contains(A.el)) continue;
        if (A.ok && A.ok === B.ok) continue;
        // Never allow two non-text icons to spam unless at least one side is <text> or explicitly marked [data-prop]/[data-audit-box]
        if (!A.isText && !B.isText && !A.el.hasAttribute('data-audit-box') && !B.el.hasAttribute('data-audit-box')) continue;

        const L = Math.max(A.b.left, B.b.left), R = Math.min(A.b.right, B.b.right);
        const T = Math.max(A.b.top, B.b.top), Bo = Math.min(A.b.bottom, B.b.bottom);
        const w = (R - L) / sc, h = (Bo - T) / sc;
        if (w > minPen && h > minPen) {
          overlaps.push({ t: +t.toFixed(2), a: A.id, b: B.id, pen_px: Math.round(Math.min(w, h)) });
        }
      }
    }

    // 2. Strict text-vs-enclosing-rect overflow check + viewport edge clipping check
    const overflows = [];
    const clips = [];
    for (const T of textEls) {
      if (T.ok && T.ok.includes('allow-overflow')) continue;
      const tl = (T.b.left - sb.left) / sc;
      const tr = (T.b.right - sb.left) / sc;
      const tt = (T.b.top - sb.top) / sc;
      const tb = (T.b.bottom - sb.top) / sc;

      // Viewport edge clip check (> 6px outside 1920x1080)
      const clipPx = Math.round(Math.max(-tl, tr - 1920, -tt, tb - 1080));
      if (clipPx > 6) {
        clips.push({ t: +t.toFixed(2), text: T.id, clip_px: clipPx });
      }

      // Check nearest parent group's direct card <rect> container (width < 1650, height < 920)
      const parentG = T.el.parentElement;
      if (parentG && parentG.tagName.toLowerCase() === 'g') {
        const rects = Array.from(parentG.children).filter(ch => ch.tagName.toLowerCase() === 'rect' && isVisible(ch));
        // Find the largest enclosing/overlapping card rect in the same <g>
        let bestBox = null;
        let bestArea = 0;
        for (const rEl of rects) {
          const rb = rEl.getBoundingClientRect();
          const rw = rb.width / sc, rh = rb.height / sc;
          if (rw < 60 || rh < 28 || (rw > 1650 && rh > 920)) continue;
          // Text center vertically inside this rect (or overlapping it by >= 40% height)
          const cy = (T.b.top + T.b.bottom) * 0.5;
          if (cy >= rb.top - 4 && cy <= rb.bottom + 4 && T.b.left < rb.right && T.b.right > rb.left) {
            const area = rw * rh;
            if (area > bestArea) {
              bestArea = area;
              bestBox = { rb, id: rEl.id || parentG.id || 'rect' };
            }
          }
        }
        if (bestBox) {
          const ovRight = Math.round((T.b.right - bestBox.rb.right) / sc);
          const ovLeft = Math.round((bestBox.rb.left - T.b.left) / sc);
          const ovBot = Math.round((T.b.bottom - bestBox.rb.bottom) / sc);
          const ovTop = Math.round((bestBox.rb.top - T.b.top) / sc);
          const maxOv = Math.max(ovRight, ovLeft, ovBot, ovTop);
          if (maxOv > 6) {
            overflows.push({ t: +t.toFixed(2), text: T.id, box: bestBox.id, overflow_px: maxOv });
          }
        }
      }
    }

    return { overlaps, overflows, clips, visibleWords };
  };
}
"""


def _estimate_empty_bg_pct(im: Image.Image) -> float:
    """Estimate fraction of frame dominated by uniform background color."""
    small = np.asarray(im.resize((240, 135)), dtype=np.float32)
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
    """Run 0.5s overlap, overflow, viewport-clip, and word-density sweep + 6 full-res 1080p keyframes."""
    from playwright.sync_api import sync_playwright

    exe = _find_chromium_executable()
    if not exe:
        raise RuntimeError("No Chromium browser found for visual audit.")

    url = player_html.resolve().as_uri() + "?render=1"
    all_overlaps: list[dict[str, Any]] = []
    all_overflows: list[dict[str, Any]] = []
    all_clips: list[dict[str, Any]] = []
    max_visible_words = 0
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
            res = page.evaluate("(t) => window.__ovlAuditAt(t, 8)", t)
            all_overlaps.extend(res.get("overlaps", []))
            all_overflows.extend(res.get("overflows", []))
            all_clips.extend(res.get("clips", []))
            max_visible_words = max(max_visible_words, int(res.get("visibleWords", 0)))
            t += step_s

        moments: list[tuple[str, float]] = []
        if cues:
            for name, ct in sorted(cues.items(), key=lambda kv: kv[1]):
                moments.append((name, min(max(0.15, ct + 0.55), max(0.2, dur - 0.15))))
        if not moments:
            moments = [(f"m{i+1}", (i / 11.0) * max(0.2, dur - 0.15)) for i in range(12)]

        if len(moments) > 16:
            idxs = [int(round(i * (len(moments) - 1) / 15)) for i in range(16)]
            moments = [moments[i] for i in idxs]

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

    dedup_ovl: dict[str, dict[str, Any]] = {}
    for v in all_overlaps:
        k = f"{v['a']}|{v['b']}"
        if k not in dedup_ovl or v["pen_px"] > dedup_ovl[k]["pen_px"]:
            dedup_ovl[k] = v

    dedup_ovf: dict[str, dict[str, Any]] = {}
    for v in all_overflows:
        k = f"{v['text']}|{v['box']}"
        if k not in dedup_ovf or v["overflow_px"] > dedup_ovf[k]["overflow_px"]:
            dedup_ovf[k] = v

    dedup_clip: dict[str, dict[str, Any]] = {}
    for v in all_clips:
        k = v["text"]
        if k not in dedup_clip or v["clip_px"] > dedup_clip[k]["clip_px"]:
            dedup_clip[k] = v

    avg_empty = round(sum(x["empty_bg_pct"] for x in empty_pcts) / max(1, len(empty_pcts)), 1)
    return {
        "duration_s": round(dur, 2),
        "console_errors": console_errors,
        "overlap_violations": sorted(dedup_ovl.values(), key=lambda x: -x["pen_px"]),
        "overflow_violations": sorted(dedup_ovf.values(), key=lambda x: -x["overflow_px"]),
        "clip_violations": sorted(dedup_clip.values(), key=lambda x: -x["clip_px"]),
        "max_visible_words": max_visible_words,
        "powerpoint_warning": max_visible_words > 26,
        "avg_empty_bg_pct": avg_empty,
        "frame_fill_details": empty_pcts,
        "fullres_keyframes": fullres_files,
        "contact_sheet": str(out_sheet),
        "passed": (
            len(console_errors) == 0
            and len(dedup_ovl) == 0
            and len(dedup_ovf) == 0
            and len(dedup_clip) == 0
        ),
    }
