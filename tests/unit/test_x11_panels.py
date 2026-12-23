"""Linux W03 (rc7): on an Xfce/KasmVNC desktop the full-length top panel
declared no _NET_WM_STRUT, so the window manager's work area (Qt's
availableGeometry) was the whole screen and the TEscope title bar was
placed under the panel. ``x11_panels`` removes such panels from the
available area; panels that reserve space, small docks and other
platforms are left alone.

The rules are tested here without an X server; the X11 query and the
real window-manager placement are checked by the scripted X11 battery
recorded with the candidate (not an observed acceptance).
"""

from __future__ import annotations

import pytest

from tescope.gui import x11_panels as xp

SCREEN = (0, 0, 1920, 944)


def test_top_panel_without_strut_is_removed():
    # work area == whole screen (no strut), 26 px panel along the top
    assert xp.panel_insets(SCREEN, SCREEN, [(0, 0, 1920, 26)]) == (0, 26, 0, 0)


def test_panel_with_strut_is_not_removed_twice():
    avail = (0, 26, 1920, 918)  # window manager already excluded it
    assert xp.panel_insets(SCREEN, avail, [(0, 0, 1920, 26)]) == (0, 0, 0, 0)


def test_small_launcher_dock_is_ignored():
    # the Xfce bottom launcher on the same desktop: 306 px wide, auto-hide
    assert xp.panel_insets(SCREEN, SCREEN, [(807, 895, 306, 49)]) == (0, 0, 0, 0)


def test_bottom_left_right_panels():
    docks = [(0, 904, 1920, 40), (0, 0, 48, 944), (1880, 0, 40, 944)]
    assert xp.panel_insets(SCREEN, SCREEN, docks) == (48, 0, 40, 40)


def test_panel_on_another_screen_is_ignored():
    other = (1920, 0, 1366, 26)
    assert xp.panel_insets(SCREEN, SCREEN, [other]) == (0, 0, 0, 0)


def test_large_floating_window_is_not_a_panel():
    # a dock-typed window filling half the screen is not an edge panel
    assert xp.panel_insets(SCREEN, SCREEN, [(0, 0, 1920, 500)]) == (0, 0, 0, 0)


def test_partial_strut_counts_only_the_uncovered_part():
    # work area already starts at y=20; the panel reaches y=27
    avail = (0, 20, 1920, 924)
    assert xp.panel_insets(SCREEN, avail, [(0, 0, 1920, 27)]) == (0, 7, 0, 0)


@pytest.mark.parametrize(
    "dpr, expected",
    [(1.0, (0, 0, 1920, 27)), (1.25, (0, 0, 1536, 22)), (1.5, (0, 0, 1280, 18))],
)
def test_native_to_logical_rounds_outwards(dpr, expected):
    assert xp.native_to_logical((0, 0, 1920, 27), (0, 0), dpr) == expected


def test_native_to_logical_keeps_screen_origin():
    # second screen at x=1920: origin unscaled, offsets scaled
    assert xp.native_to_logical((1920, 0, 1366, 30), (1920, 0), 1.25) == (1920, 0, 1093, 24)


def test_query_failure_gives_no_adjustment(monkeypatch):
    def boom():
        raise OSError("no X server")

    monkeypatch.setattr(xp, "_query_docks", boom)
    monkeypatch.setattr(xp, "_cache", None)
    assert xp.dock_rects() == []


def test_no_display_gives_no_docks(monkeypatch):
    monkeypatch.delenv("DISPLAY", raising=False)
    assert xp._query_docks() == []
