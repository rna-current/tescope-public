"""RC5-02 (Windows), RC5-LINUX-UI-01 and RC5-LINUX-UI-02 (Linux), rc5 at
150 % display scaling on 1920x1080:

* the restored main window was larger than the screen (fixed 1280x820
  logical px and, from the single-row Profile/Loci controls, a 1348 px
  minimum width against 1280 available);
* Windows maximized it to the 1280x672 work area anyway, squeezing the
  Style/Export figure/Export data buttons and the Y-axis combo below their
  size hints (clipped labels); the Linux window manager honoured the
  minimum, leaving Run and the export controls off screen;
* the Linux Style dialog took the whole available height before the
  window manager added its title bar, so the title bar and Close/Apply
  ended up outside the screen.

Each case runs ``gui_geometry_probe.py`` in a fresh process on Qt's
offscreen platform with emulated screens (logical size = physical size /
scale; height reduced by a taskbar) and checks: the window frame lies on
the screen when restored, maximized and at its minimum size; every key
control is visible, inside the window and at least as wide as its size
hint (no truncated label) also at both splitter extremes; a window moved
to a smaller screen shrinks to fit; the Style dialog with a long missing
family name lies on the screen with Close/Apply inside it.

These are layout-rule checks with Qt's own offscreen font metrics, not a
rendering on Windows, Linux or macOS desktops (native fonts, styles, window
managers and real DPI differ). Observed GUI acceptance needs the retests.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

PROBE = Path(__file__).with_name("gui_geometry_probe.py")


def _screen(name, x, w, h, dpr):
    return {"name": name, "x": x, "y": 0, "width": w, "height": h,
            "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": dpr}


# logical available area = physical / scale, minus a 40-48 px taskbar
CASES = {
    "1920x1080@100": [_screen("A", 0, 1920, 1040, 1.0)],
    "1920x1080@125": [_screen("A", 0, 1536, 826, 1.25)],
    "1920x1080@150": [_screen("A", 0, 1280, 688, 1.5)],
    "1366x768@100": [_screen("A", 0, 1366, 728, 1.0)],
    "1366x768@125": [_screen("A", 0, 1093, 582, 1.25)],
    "dual_1920@150+1366@125": [_screen("A", 0, 1280, 688, 1.5),
                               _screen("B", 1280, 1093, 582, 1.25)],
}
FONT_PT = {"default": 0, "large12pt": 12}


def _run(tmp_path, screens, font_pt) -> dict:
    cfg = tmp_path / "screens.json"
    cfg.write_text(json.dumps({"synchronousWindowSystemEvents": True,
                               "windowFrameMargins": True, "screens": screens}), encoding="utf-8")
    # relative path: Qt splits platform arguments at ':' (Windows "C:\\...")
    # the probe writes UTF-8 and the parent decodes UTF-8: with the locale
    # default a Korean Windows host (CP949) can garble paths in a traceback
    env = {**os.environ, "QT_QPA_PLATFORM": f"offscreen:configfile={cfg.name}",
           "TESCOPE_CACHE_DIR": str(tmp_path / "cache"),
           "PYTHONIOENCODING": "utf-8"}
    env.pop("QT_SCALE_FACTOR", None)
    p = subprocess.run([sys.executable, str(PROBE), str(tmp_path / "cache"),
                        str(font_pt)], env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300, cwd=tmp_path)
    assert p.returncode == 0, p.stderr[-3000:]
    return json.loads(p.stdout.strip().splitlines()[-1])


# every screen with the default font; the tightest two also with a 12 pt
# application font (larger desktop fonts)
RUNS = [(c, "default") for c in CASES] + [
    ("1920x1080@150", "large12pt"), ("1366x768@125", "large12pt")]


@pytest.mark.parametrize("case,font", RUNS, ids=[f"{c}-{f}" for c, f in RUNS])
def test_main_window_and_style_dialog_fit_the_screen(tmp_path, case, font):
    out = _run(tmp_path, CASES[case], FONT_PT[font])
    d = out["diag"]
    if d["advance_iiii"] == d["advance_MMMM"]:
        # Qt's offscreen platform on a Windows host (CI) found no usable
        # font: every glyph measures as an em-wide box (12 px at 9 pt), so
        # text is about twice as wide as on a desktop and widths say
        # nothing about the real layout. Real Windows layout is checked on
        # a Windows desktop (rc6 retest G3-G5), not here.
        pytest.skip(f"offscreen platform has no real font metrics here "
                    f"(resolved {d['resolved_family']!r}: 'iiii' and 'MMMM' both "
                    f"{d['advance_iiii']} px)")
    # the emulated screens are in effect (not a default offscreen screen)
    assert sorted(x[0] for x in out["screens"]) == sorted(
        s["name"] for s in CASES[case])
    problems = []
    for tag, st in out["states"].items():
        if tag.startswith("style_dialog_"):
            if not st["frame_inside_screen"]:
                problems.append(f"{tag}: dialog frame {st['frame']} outside {st['avail']}")
            for b, ok in st["buttons_inside_dialog"].items():
                if not ok:
                    problems.append(f"{tag}: {b} button not inside the dialog")
            if not (st["notice_has_full_name"] and st["notice_wraps"]):
                problems.append(f"{tag}: missing-font notice incomplete")
            continue
        if tag.startswith("moved_to_"):
            if not st["frame_fits_screen"]:
                problems.append(f"{tag}: frame {st['frame']} larger than {st['avail']}")
        elif not st["frame_inside_screen"]:
            problems.append(f"{tag}: frame {st['frame']} outside {st['avail']}")
        for k, ok in st["rows"].items():
            if k.endswith("_fit") or k == "stacked":
                if not ok:
                    problems.append(f"{tag}: control rows {k} failed {st['rows']}")
        for name, wd in st["widgets"].items():
            if not (wd["visible"] and wd["inside_window"] and wd["not_squeezed"]):
                problems.append(f"{tag}: {name} {wd}")
    if problems:
        problems += [f"style={out['diag']['style']} font={out['diag']['font']}",
                     *out["diag"]["min_tree"]]
    assert not problems, "\n".join(problems)
    n_screens = len(CASES[case])
    assert sum(t.startswith("style_dialog_") for t in out["states"]) == n_screens
    assert sum(t.startswith("moved_to_") for t in out["states"]) == n_screens - 1
