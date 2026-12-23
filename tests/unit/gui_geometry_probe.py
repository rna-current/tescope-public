"""Geometry probe for test_gui_screen_fit.py (run in a subprocess: the
screen layout and scale factor are fixed when QApplication starts).

argv: <cache dir> <font point size or 0>. Prints one JSON document with
every check; the test asserts on it. Uses only Qt's offscreen platform
and its own font metrics: a layout-rule check, NOT a rendering on any
desktop.
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QApplication, QDialogButtonBox

    app = QApplication([])
    if len(sys.argv) > 2 and float(sys.argv[2]) > 0:
        f = app.font()
        f.setPointSizeF(float(sys.argv[2]))
        app.setFont(f)

    from tescope.core.reference.store import ReferenceStore
    from tescope.gui.main_window import MainWindow
    from tescope.gui.widgets.style_dialog import PlotStyleDialog
    from tescope.plotting.plotstyle import PlotStyleConfig

    def settle(n: int = 4) -> None:
        for _ in range(n):
            app.processEvents()

    out: dict = {"screens": [], "states": {}}
    for s in app.screens():
        g = s.availableGeometry()
        out["screens"].append([s.name(), g.x(), g.y(), g.width(), g.height(),
                               s.devicePixelRatio()])

    w = MainWindow(store=ReferenceStore(cache_dir=sys.argv[1]))
    r = w.results
    r.setCurrentIndex(0)
    key = {
        "run": w.run_btn, "style": r.style_btn, "export_figure": r.export_fig_btn,
        "export_data": r.export_data_btn, "y_axis": r.yaxis_combo,
        "view": r.mode_combo, "normalize": r.norm_combo,
        "fasta": r.fasta_btn, "search_hits": r.hits_combo,
    }

    def inside(a: QRect, b: QRect) -> bool:
        return b.contains(a.topLeft()) and b.contains(a.bottomRight())

    def snapshot(tag: str) -> None:
        settle()
        scr = w.screen()
        avail = scr.availableGeometry()
        frame = w.frameGeometry()
        st = {"screen": scr.name(), "avail": [avail.x(), avail.y(), avail.width(), avail.height()],
              "frame": [frame.x(), frame.y(), frame.width(), frame.height()],
              "frame_inside_screen": inside(frame, avail),
              "min": [w.minimumSizeHint().width(), w.minimumSizeHint().height()],
        "frame_fits_screen": frame.width() <= avail.width() and frame.height() <= avail.height(),
              "widgets": {}}
        win = w.rect()
        for name, wid in key.items():
            tl = wid.mapTo(w, wid.rect().topLeft())
            rect = QRect(tl, wid.size())
            st["widgets"][name] = {
                "visible": wid.isVisibleTo(w),
                "inside_window": inside(rect, win),
                "not_squeezed": wid.width() >= wid.sizeHint().width()
                and wid.height() >= min(wid.sizeHint().height(), wid.minimumSizeHint().height()),
                "rect": [rect.x(), rect.y(), rect.width(), rect.height()],
                "hint": [wid.sizeHint().width(), wid.sizeHint().height()],
            }
        # wrapped rows get their full height and never overlap what follows
        rows = [r.controls_row, r.nav_row, r.profile_canvas]
        geo = [x.geometry() for x in rows]
        st["rows"] = {
            "controls_lines_fit": r.controls_row.height() >= r.controls_row.heightForWidth(
                r.controls_row.width()),
            "nav_lines_fit": r.nav_row.height() >= r.nav_row.heightForWidth(r.nav_row.width()),
            "stacked": geo[0].bottom() < geo[1].top() and geo[1].bottom() < geo[2].top(),
            "controls_height": r.controls_row.height(), "nav_height": r.nav_row.height(),
        }
        la = w.results.loci_tab.actions_row
        st["rows"]["loci_lines_fit"] = (la.width() == 0 or la.height() >= la.heightForWidth(la.width()))
        out["states"][tag] = st

    w.show()
    settle(8)
    snapshot("restored_first_show")
    w.showMaximized()
    snapshot("maximized")
    w.showNormal()
    snapshot("restored_again")

    # splitter: sidebar at its minimum, then results at its minimum
    sp = w.splitter
    total = sum(sp.sizes())
    sp.setSizes([0, total])
    snapshot("splitter_sidebar_min")
    sp.setSizes([total, 0])
    snapshot("splitter_results_min")
    sp.setSizes([total // 3, total - total // 3])

    # the window's own minimum size
    w.resize(w.minimumSizeHint())
    snapshot("minimum_size")
    # diagnostics (printed by the test only on failure): what sets the
    # window's minimum width on this platform/style/font
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QWidget

    def tree(x, depth=0):
        rows = []
        for c in x.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
            m = c.minimumSizeHint().width()
            if c.isVisibleTo(w) and max(m, c.minimumWidth()) >= 200:
                txt = ""
                for attr in ("text", "currentText", "title"):
                    f = getattr(c, attr, None)
                    if callable(f):
                        try:
                            txt = str(f())[:60]
                        except Exception:  # noqa: BLE001
                            pass
                        break
                rows.append(f"{'  ' * depth}{type(c).__name__}#{c.objectName()} "
                            f"minHint={m} min={c.minimumWidth()} hint={c.sizeHint().width()} {txt!r}")
                rows += tree(c, depth + 1)
        return rows

    from PySide6.QtGui import QFontInfo, QFontMetrics

    fmx = QFontMetrics(app.font())
    out["diag"] = {"style": app.style().name(), "font": [app.font().family(),
                   app.font().pointSizeF()], "min_tree": tree(w),
                   "resolved_family": QFontInfo(app.font()).family(),
                   "advance_iiii": fmx.horizontalAdvance("iiii"),
                   "advance_MMMM": fmx.horizontalAdvance("MMMM")}

    # move to every other screen (multi-monitor placement / screen change)
    # (a window sized for one screen arrives on a smaller one)
    for s in [x for x in app.screens() if x is not w.screen()]:
        w.showNormal()
        w.resize(1280, 820)
        g = s.availableGeometry()
        w.move(g.x() + 40, g.y() + 40)
        w.windowHandle().setScreen(s)
        settle(8)
        snapshot(f"moved_to_{s.name()}")

    # Style dialog with a long, unbroken missing family name
    long_name = "TEscopeMissingTypefaceWithAVeryLongUnbrokenName_0123456789_abcdefghij"
    for s in app.screens():
        w.windowHandle().setScreen(s)
        g = s.availableGeometry()
        w.move(g.x() + 10, g.y() + 10)
        settle()
        dlg = PlotStyleDialog(PlotStyleConfig(font_family=long_name), ["sig_a"],
                              parent=w)
        dlg.tabs.setCurrentIndex(2)  # Text & axes: the missing-font notice
        dlg.show()
        settle(8)
        avail = dlg.screen().availableGeometry()
        fr = dlg.frameGeometry()
        bb = dlg.findChild(QDialogButtonBox)
        btns = {}
        for role, name in ((QDialogButtonBox.Close, "close"),
                           (QDialogButtonBox.Apply, "apply")):
            b = bb.button(role)
            tl = b.mapTo(dlg, b.rect().topLeft())
            btns[name] = inside(QRect(tl, b.size()), dlg.rect()) and b.isVisibleTo(dlg)
        note = dlg.effective_font_label
        out["states"][f"style_dialog_{s.name()}"] = {
            "screen": dlg.screen().name(),
            "avail": [avail.x(), avail.y(), avail.width(), avail.height()],
            "frame": [fr.x(), fr.y(), fr.width(), fr.height()],
            "frame_inside_screen": inside(fr, avail),
            "buttons_inside_dialog": btns,
            "notice_has_full_name": long_name in note.text(),
            "notice_wraps": note.wordWrap(),
        }
        dlg.close()
        dlg.deleteLater()
        settle()

    print(json.dumps(out))
    w.close()


if __name__ == "__main__":
    main()
