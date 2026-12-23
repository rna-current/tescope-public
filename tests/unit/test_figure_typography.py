"""Figure typography controls (font family, weight, slant, text color).

Requirements (2026-12-16): Auto/preset font plus the fonts the figure
renderer can use; a saved family missing on another computer stays
requested, falls back visibly and is named in the metadata; bold/italic
and a text color independent of series/lane colors; Apply redraws
without re-running; YAML round trip and old-project defaults; Reset to
preset restores the new controls; settings reach PNG/SVG/PDF exports of
profile, heatmap and subset-comparison figures; numerical tables never
change. Uses the synthetic golden fixture (SIMULATED test data).
"""

from __future__ import annotations

import json
import logging
import os

import pytest

from tescope.config.io import load_config, save_config
from tescope.config.model import AnalysisConfig, RepeatSelection, TrackConfig
from tescope.core.analysis import run_analysis
from tescope.core.loci import locus_ids, subset_result
from tescope.export.figures import save_figure
from tescope.export.tables import export_tables
from tescope.plotting.plotstyle import PlotStyleConfig, PlotStyleError
from tescope.plotting.profiles import (
    build_figure,
    build_heatmap,
    build_subset_comparison,
)
from tescope.plotting.style import STYLE, available_font_families

# matplotlib ships DejaVu Serif, so this family exists on every platform
BUNDLED_SERIF = "DejaVu Serif"
MISSING = "TEscope Nonexistent Sans"
TYPO = dict(font_family=BUNDLED_SERIF, font_weight="bold",
            font_style="italic", text_color="#aa0000")


def _cfg(golden_dir, **style) -> AnalysisConfig:
    cfg = AnalysisConfig(
        assembly="testasm", repeat=RepeatSelection(name="TST1"),
        tracks=[TrackConfig(file=golden_dir["bigwig"], name="sig_a")])
    cfg.aggregation.bin_size = 100
    for k, v in style.items():
        setattr(cfg.style, k, v)
    return cfg


class TestModel:
    def test_defaults_add_nothing_to_the_render_settings(self):
        rc = PlotStyleConfig().rc_overrides()
        for key in ("font.family", "font.weight", "font.style", "text.color"):
            assert key not in rc
        assert {**STYLE, **rc}["font.family"][0] == "Arial"

    def test_requested_family_first_then_the_arial_chain(self):
        st = PlotStyleConfig(**TYPO)
        fam = st.rc_overrides()["font.family"]
        assert fam[0] == BUNDLED_SERIF
        assert fam[1:4] == ["Arial", "Liberation Sans", "DejaVu Sans"]
        assert fam[-1] == "sans-serif"  # CJK fallbacks stay in between

    def test_text_color_does_not_touch_series_or_lane_colors(self):
        st = PlotStyleConfig(**TYPO)
        rc = st.rc_overrides()
        assert rc["text.color"] == "#aa0000"
        assert "xtick.color" not in rc and "axes.edgecolor" not in rc
        assert st.series_color("sig_a", 0) == PlotStyleConfig().series_color("sig_a", 0)

    @pytest.mark.parametrize("field,value", [
        ("font_weight", "heavy"), ("font_style", "oblique"),
        ("text_color", "not-a-color")])
    def test_invalid_values_rejected(self, field, value):
        st = PlotStyleConfig(**{field: value})
        with pytest.raises(PlotStyleError):
            st.validate()

    def test_reset_to_preset_restores_typography_defaults(self):
        for preset in ("screen", "publication", "presentation"):
            fresh = PlotStyleConfig.preset_defaults(preset)
            assert (fresh.font_family, fresh.font_weight, fresh.font_style,
                    fresh.text_color) == ("", "normal", "normal", "")

    def test_unavailable_family_is_kept_and_falls_back(self, caplog):
        assert MISSING not in available_font_families()
        st = PlotStyleConfig(font_family=MISSING)
        info = st.typography()
        assert info["requested_family"] == MISSING
        assert info["fallback_used"] is True
        assert info["effective_font"]["family"] != MISSING
        assert st.to_dict()["font_family"] == MISSING  # request retained
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib.figure import Figure

        with caplog.at_level(logging.WARNING, logger="matplotlib.font_manager"):
            import matplotlib as mpl

            with mpl.rc_context({**STYLE, **st.rc_overrides()}):
                fig = Figure()
                fig.subplots().set_title("x")
                from matplotlib.backends.backend_agg import FigureCanvasAgg

                FigureCanvasAgg(fig).draw()
        assert not [r for r in caplog.records if MISSING in r.getMessage()]


def test_effective_family_is_read_from_the_face_when_the_list_misses_it(
        monkeypatch):
    """CI 49731515790 (Windows, py3.10): the findfont path did not match
    the font-list entry, and the file stem was reported as the family."""
    from matplotlib.font_manager import FontProperties, fontManager

    from tescope.plotting.style import resolve_font

    real = fontManager.findfont(
        FontProperties(family=[BUNDLED_SERIF], weight="bold", style="italic"))
    # 1) the same file spelled differently (as on Windows) is still matched
    head, tail = os.path.split(str(real))
    respelled = os.path.join(head, ".", tail)  # plain str: mpl 3.10 has no FontPath
    monkeypatch.setattr(fontManager, "findfont", lambda *a, **k: respelled)
    assert resolve_font([BUNDLED_SERIF], "bold", "italic")["family"] == BUNDLED_SERIF
    # 2) absent from the list altogether: the family is read from the face
    monkeypatch.setattr(fontManager, "findfont", lambda *a, **k: real)
    monkeypatch.setattr(fontManager, "ttflist", [])
    eff = resolve_font([BUNDLED_SERIF], "bold", "italic")
    assert eff["family"] == BUNDLED_SERIF
    assert eff["file"] == "DejaVuSerif-BoldItalic.ttf"


class TestProjectFiles:
    def test_yaml_round_trip(self, golden_dir, tmp_path):
        cfg = _cfg(golden_dir, **TYPO)
        path = tmp_path / "p.yaml"
        save_config(cfg, path)
        back = load_config(path)
        for k, v in TYPO.items():
            assert getattr(back.style, k) == v

    def test_missing_family_survives_a_round_trip(self, golden_dir, tmp_path):
        cfg = _cfg(golden_dir, font_family=MISSING)
        path = tmp_path / "p.yaml"
        save_config(cfg, path)
        assert load_config(path).style.font_family == MISSING

    def test_old_project_without_the_keys_gets_defaults(self, golden_dir, tmp_path):
        import yaml

        path = tmp_path / "old.yaml"
        save_config(_cfg(golden_dir), path)
        d = yaml.safe_load(path.read_text(encoding="utf-8"))
        for k in TYPO:
            d["style"].pop(k)
        path.write_text(yaml.safe_dump(d), encoding="utf-8")
        st = load_config(path).style
        assert (st.font_family, st.font_weight, st.font_style, st.text_color) \
            == ("", "normal", "normal", "")


class TestExports:
    @pytest.fixture()
    def styled(self, golden_dir, golden_store):
        return run_analysis(_cfg(golden_dir, **TYPO), store=golden_store)

    def _figures(self, res):
        ids = list(locus_ids(res.copies))[:2]
        sub = subset_result(res, ids)
        return {
            "profile": build_figure(res, mode="stacked"),
            "heatmap": build_heatmap(res, next(iter(res.continuous_tracks()))),
            "subset": build_subset_comparison(res, sub, compare=True),
        }

    def test_svg_pdf_png_and_metadata_carry_the_typography(self, styled, tmp_path):
        for name, fig in self._figures(styled).items():
            stem = tmp_path / name
            written = save_figure(fig, stem, ["svg", "pdf", "png"], styled)
            assert {p.suffix for p in written} >= {".svg", ".pdf", ".png", ".json"}
            svg = stem.with_suffix(".svg").read_text(encoding="utf-8")
            assert f"font-family: '{BUNDLED_SERIF}'" in svg or \
                f'font-family:"{BUNDLED_SERIF}"' in svg or BUNDLED_SERIF in svg
            assert "font-weight: 700" in svg or "font-weight:bold" in svg \
                or "font-weight: bold" in svg
            assert "font-style: italic" in svg or "font-style:italic" in svg
            assert "#aa0000" in svg.lower()
            pdf = stem.with_suffix(".pdf").read_bytes()
            assert b"DejaVuSerif-BoldItalic" in pdf
            meta = json.loads(stem.with_suffix(".figure.json").read_text(encoding="utf-8"))
            typo = meta["typography"]
            assert typo["requested_family"] == BUNDLED_SERIF
            assert typo["effective_font"]["family"] == BUNDLED_SERIF
            assert typo["fallback_used"] is False
            assert meta["config"]["style"]["text_color"] == "#aa0000"

    def test_metadata_names_the_fallback(self, golden_dir, golden_store, tmp_path):
        res = run_analysis(_cfg(golden_dir, font_family=MISSING),
                           store=golden_store)
        save_figure(build_figure(res, mode="stacked"), tmp_path / "f",
                    ["png"], res)
        typo = json.loads((tmp_path / "f.figure.json").read_text(encoding="utf-8"))["typography"]
        assert typo["requested_family"] == MISSING
        assert typo["fallback_used"] is True
        assert typo["effective_font"]["family"] != MISSING

    def test_numerical_tables_do_not_depend_on_typography(
            self, golden_dir, golden_store, tmp_path):
        plain = run_analysis(_cfg(golden_dir), store=golden_store)
        styled = run_analysis(_cfg(golden_dir, **TYPO), store=golden_store)
        a = export_tables(plain, tmp_path / "plain")
        b = export_tables(styled, tmp_path / "styled")
        names = sorted(p.name for p in a if p.suffix == ".tsv")
        assert names and names == sorted(p.name for p in b if p.suffix == ".tsv")
        for n in names:
            assert (tmp_path / "plain" / n).read_bytes() == \
                (tmp_path / "styled" / n).read_bytes(), n


@pytest.fixture(scope="module")
def qapp():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])


class TestDialog:
    def _dialog(self, style):
        from tescope.gui.widgets.style_dialog import PlotStyleDialog

        return PlotStyleDialog(style, ["sig_a"])

    def test_controls_round_trip_into_the_style(self, qapp):
        st = PlotStyleConfig()
        dlg = self._dialog(st)
        assert dlg.font_combo.currentData() == ""  # Auto
        dlg.font_combo.setCurrentIndex(dlg.font_combo.findData(BUNDLED_SERIF))
        dlg.weight_combo.setCurrentText("bold")
        dlg.slant_combo.setCurrentText("italic")
        dlg.text_color_hex.setText("#AA0000")
        dlg._collect()
        assert (st.font_family, st.font_weight, st.font_style, st.text_color) \
            == (BUNDLED_SERIF, "bold", "italic", "#aa0000")
        assert BUNDLED_SERIF in dlg.effective_font_label.text()

    def test_colour_buttons_show_their_auto_label_in_full(self, qapp):
        """Scripted GUI run on the rc4 Linux bundle: the 44 px colour button
        showed only "ut" of "auto" (also the series/lane buttons, as in rc3)."""
        from PySide6.QtGui import QFont

        from tescope.gui.theme import apply_theme
        from tescope.gui.widgets.style_dialog import _ColorButton

        apply_theme(qapp)  # the real style sheet adds padding and border
        dlg = self._dialog(PlotStyleConfig())
        dlg.show()
        qapp.processEvents()
        buttons = dlg.findChildren(_ColorButton)
        assert dlg.text_color_btn in buttons
        for scale in (1.0, 1.5):
            font = QFont(dlg.font())
            font.setPointSizeF(font.pointSizeF() * scale)
            dlg.setFont(font)
            qapp.processEvents()
            for b in buttons:
                if b.text() == "auto":
                    # the label rectangle the style actually draws into
                    from PySide6.QtWidgets import QStyle, QStyleOptionButton

                    opt = QStyleOptionButton()
                    b.initStyleOption(opt)
                    inner = b.style().subElementRect(
                        QStyle.SubElement.SE_PushButtonContents, opt, b)
                    need = b.fontMetrics().horizontalAdvance("auto")
                    assert inner.width() >= need, (scale, inner.width(), need)
        dlg.close()
        qapp.setStyleSheet("")

    def test_only_renderer_fonts_are_listed(self, qapp):
        dlg = self._dialog(PlotStyleConfig())
        listed = {dlg.font_combo.itemData(i)
                  for i in range(1, dlg.font_combo.count())}
        assert listed == set(available_font_families())

    def test_missing_saved_family_stays_selected_and_is_explained(self, qapp):
        st = PlotStyleConfig(font_family=MISSING)
        dlg = self._dialog(st)
        assert dlg.font_combo.currentData() == MISSING
        assert "not installed" in dlg.font_combo.currentText()
        assert "not installed on this computer" in dlg.effective_font_label.text()
        dlg._collect()
        assert st.font_family == MISSING

    @pytest.mark.parametrize("name", [
        "TEscope RC4 Missing Typeface 764329",
        "TEscopeMissingTypefaceWithAVeryLongUnbrokenName_0123456789_abcdefghij",
        "An Extremely Long Requested Font Family Name " * 3,
    ])
    @pytest.mark.parametrize("scale", [1.0, 1.25, 1.5])
    def test_missing_font_notice_is_never_clipped(self, qapp, name, scale):
        """RC4-02 / RC4-LINUX-UI-01: the notice got the height of its text
        laid out at a wider width (word-wrap policy replaced) and was cut
        off. Its allocated height must cover its wrapped text at its real
        width, the dialog must stay on screen, the full requested name must
        be readable (notice + combo tooltip), and the request is saved."""
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        base = app.font()
        f = app.font()
        f.setPointSizeF(base.pointSizeF() * scale)
        app.setFont(f)
        try:
            st = PlotStyleConfig(font_family=name.strip(), font_weight="bold",
                                 font_style="italic")
            dlg = self._dialog(st)
            dlg.tabs.setCurrentIndex(2)
            dlg.show()
            qapp.processEvents()
            lab = dlg.effective_font_label
            assert lab.height() >= lab.heightForWidth(lab.width())
            assert lab.text().startswith(f"'{name.strip()}' is not installed")
            assert name.strip() in dlg.font_combo.toolTip()
            avail = dlg.screen().availableGeometry()
            assert dlg.frameGeometry().width() <= avail.width()
            assert dlg.frameGeometry().height() <= avail.height()
            # reachable: inside the page, which scrolls when it must
            page = dlg.tabs.currentWidget()
            bottom = lab.mapTo(page.widget(), lab.rect().bottomLeft()).y()
            assert bottom <= page.widget().height()
            assert (page.widget().height() <= page.viewport().height()
                    or page.verticalScrollBar().maximum() > 0)
            dlg._collect()
            assert st.font_family == name.strip()
            dlg.close()
        finally:
            app.setFont(base)

    def test_small_screen_pages_scroll_instead_of_clipping(self, qapp):
        dlg = self._dialog(PlotStyleConfig(font_family=MISSING))
        dlg.tabs.setCurrentIndex(2)
        dlg.show()
        dlg.resize(dlg.width(), 300)
        qapp.processEvents()
        page = dlg.tabs.currentWidget()
        assert page.verticalScrollBar().maximum() > 0
        lab = dlg.effective_font_label
        assert lab.height() >= lab.heightForWidth(lab.width())
        dlg.close()

    def test_long_family_names_do_not_widen_the_dialog(self, qapp):
        plain = self._dialog(PlotStyleConfig()).sizeHint().width()
        long_name = "An Extremely Long Requested Font Family Name " * 3
        wide = self._dialog(PlotStyleConfig(font_family=long_name)).sizeHint().width()
        assert wide <= plain + 5

    def test_invalid_hex_is_rejected(self, qapp):
        dlg = self._dialog(PlotStyleConfig())
        dlg.text_color_hex.setText("#GG0000")
        with pytest.raises(PlotStyleError):
            dlg._collect()

    def test_reset_restores_the_new_controls(self, qapp):
        st = PlotStyleConfig(**TYPO)
        dlg = self._dialog(st)
        dlg._reset()
        assert dlg.font_combo.currentData() == ""
        assert dlg.weight_combo.currentText() == "normal"
        assert dlg.slant_combo.currentText() == "normal"
        assert dlg.text_color_hex.text() == ""
        assert (st.font_family, st.font_weight, st.font_style, st.text_color) \
            == ("", "normal", "normal", "")


class TestWithResultOwnership:
    """Styling never re-runs the analysis, never invalidates a valid
    result, and can never re-enable exports for a cleared result (X01)."""

    @pytest.fixture()
    def window(self, qapp, golden_dir, tmp_path, monkeypatch):
        from PySide6.QtWidgets import QMessageBox

        from tescope.core.reference.store import ReferenceStore
        from tescope.gui.main_window import MainWindow

        store = ReferenceStore(cache_dir=tmp_path / "cache")
        store.add_custom("first_custom", golden_dir["out"],
                         chrom_sizes_path=golden_dir["chrom_sizes"])
        w = MainWindow(store=store)
        w.questions = []
        monkeypatch.setattr(QMessageBox, "question",
                            lambda *a, **k: w.questions.append(a[2])
                            or QMessageBox.Cancel)
        for kind in ("warning", "critical", "information"):
            monkeypatch.setattr(QMessageBox, kind, lambda *a, **k: QMessageBox.Ok)
        yield w
        w.close()

    def _run(self, window, qapp, golden_dir):
        import time

        cfg = AnalysisConfig(
            assembly="first_custom", repeat=RepeatSelection(name="TST1"),
            tracks=[TrackConfig(file=golden_dir["bigwig"], name="sig")])
        assert window.apply_config(cfg)
        window.run_analysis()
        deadline = time.monotonic() + 60
        while not window.run_btn.isEnabled():
            qapp.processEvents()
            assert time.monotonic() < deadline
            time.sleep(0.01)
        qapp.processEvents()
        assert window.results.result is not None

    def test_styling_a_valid_result_keeps_it_and_exports_without_prompt(
            self, window, qapp, golden_dir, monkeypatch, tmp_path):
        from PySide6.QtWidgets import QFileDialog

        from tescope.gui.widgets.style_dialog import PlotStyleDialog

        self._run(window, qapp, golden_dir)
        shown = window.results.result
        dlg = PlotStyleDialog(shown.config.style, ["sig"],
                              on_apply=lambda: (window.results.redraw(),
                                                window.results._redraw_heatmap()))
        dlg.font_combo.setCurrentIndex(dlg.font_combo.findData(BUNDLED_SERIF))
        dlg.weight_combo.setCurrentText("bold")
        dlg._apply()
        assert window.results.result is shown  # not re-run, not cleared
        title = window.results._current_fig.get_suptitle() and \
            window.results._current_fig._suptitle
        assert title.get_fontfamily()[0] == BUNDLED_SERIF
        assert title.get_fontweight() == "bold"
        out = tmp_path / "e"
        out.mkdir()
        monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                            lambda *a, **k: str(out))
        window.results._export_data()
        assert (out / "analysis.yaml").exists()
        assert not window.questions

    def test_styling_cannot_reenable_exports_of_a_cleared_result(
            self, window, qapp, golden_dir):
        self._run(window, qapp, golden_dir)
        combo = window.selection.genome.combo
        combo.setCurrentIndex(combo.findData("mm39"))
        assert window.results.result is None
        assert not window.results.style_btn.isEnabled()
        window.results._open_style_dialog()  # guarded: no dialog, no result
        window.results.redraw()
        assert not window.results.export_data_btn.isEnabled()
        assert not window.results.export_fig_btn.isEnabled()
