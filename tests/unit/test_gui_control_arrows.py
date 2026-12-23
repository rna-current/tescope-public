"""OBS-ARROWS: combo boxes and spin boxes must show their arrows.

Cause: the theme stylesheet styles ``QComboBox::drop-down`` and the
spin-box up/down buttons; Qt then draws no arrow for those sub-controls,
so in both themes a combo box looked like a text field and the spin
steppers were invisible (observed on Linux offscreen and on a real macOS
display). The theme now supplies themed SVG chevrons.

Offscreen pixel checks; they do not replace looking at the controls on a
real macOS/Windows display.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QComboBox, QSpinBox  # noqa: E402

from tescope.gui.theme import apply_theme  # noqa: E402
from tescope.gui.theme.theme import DARK, LIGHT, arrow_image, build_qss  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
THEMES = {"light": LIGHT, "dark": DARK}


@pytest.fixture(scope="module", autouse=True)
def _dispose_leftover_windows():
    """A theme switch re-polishes every live widget; dispose of windows left
    by earlier GUI test modules first (same reason as the toolbar test)."""
    from PySide6.QtCore import QCoreApplication, QEvent

    app = QApplication.instance() or QApplication([])
    for w in app.topLevelWidgets():
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    yield


@pytest.fixture()
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app
    apply_theme(app, "light")


@pytest.mark.parametrize("name", THEMES)
@pytest.mark.parametrize("direction", ["up", "down"])
@pytest.mark.parametrize("disabled", [False, True], ids=["enabled", "disabled"])
def test_arrow_assets_exist_and_use_theme_tokens(name, direction, disabled):
    t = THEMES[name]
    path = Path(arrow_image(t, direction, disabled))
    assert path.is_file(), path
    stroke = re.search(r'stroke="(#[0-9A-Fa-f]{6})"', path.read_text(encoding="utf-8")).group(1)
    expected = t["text_disabled"] if disabled else t["text_secondary"]
    assert stroke.lower() == expected.lower()


@pytest.mark.parametrize("name", THEMES)
def test_stylesheet_points_every_arrow_at_an_existing_image(name):
    qss = build_qss(THEMES[name])
    for sub in ("QComboBox::down-arrow", "QSpinBox::up-arrow", "QSpinBox::down-arrow"):
        assert sub in qss
    urls = re.findall(r'url\("([^"]+)"\)', qss)
    assert len(urls) >= 4
    for u in urls:
        assert Path(u).is_file(), u


def test_frozen_bundle_ships_the_arrow_images():
    spec = (ROOT / "packaging" / "tescope-gui.spec").read_text(encoding="utf-8")
    assert '"../src/tescope/gui/theme/controls"' in spec


def _arrow_ink(widget, half=None) -> str:
    """Colour of the pixel that contrasts most with the field, in the
    arrow column; ``half`` limits the search to the top or bottom half."""
    img = widget.grab().toImage()
    bg = img.pixelColor(img.width() // 2, img.height() // 2).lightness()
    h = img.height()
    rows = {None: range(2, h - 2), "top": range(2, h // 2),
            "bottom": range(h // 2, h - 2)}[half]
    best = max((abs(img.pixelColor(x, y).lightness() - bg), x, y)
                for x in range(img.width() - 20, img.width() - 2) for y in rows)
    assert best[0] > 40, "no arrow drawn"
    return img.pixelColor(best[1], best[2]).name()


@pytest.mark.parametrize("name", THEMES)
def test_rendered_arrows_follow_state(qapp, name):
    t = THEMES[name]
    apply_theme(qapp, name)
    combo, combo_off, spin = QComboBox(), QComboBox(), QSpinBox()
    for c in (combo, combo_off):
        c.addItems(["stacked"])
    combo_off.setEnabled(False)
    spin.setRange(0, 5)
    spin.setValue(5)  # at the maximum: up is "off", down is available
    for w in (combo, combo_off, spin):
        w.resize(140, 30)
        w.show()
    qapp.processEvents()
    try:
        assert _arrow_ink(combo) == t["text_secondary"].lower()
        assert _arrow_ink(combo_off) == t["text_disabled"].lower()
        assert _arrow_ink(spin, "top") == t["text_disabled"].lower()
        assert _arrow_ink(spin, "bottom") == t["text_secondary"].lower()
    finally:
        for w in (combo, combo_off, spin):
            w.close()
