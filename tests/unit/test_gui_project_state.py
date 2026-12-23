"""Regression tests for the 2026-11 GUI validation findings (offscreen).

APP-01 project reopen restores relative FASTA / user feature file
APP-02 locus selection / applied subset must not leak into another project
APP-03 a stale TE search must not block restoring the project's repeat
APP-04 numeric columns of the locus table sort numerically
APP-05 the subset comparison plot gets the height its panels need
APP-06 an export failure is always shown (never swallowed)
APP-07 About dialog buttons show their whole label
LT-01..LT-06 Windows feature-strip GUI report, 2026-12-18 (Loci minimum
             height, provider/required and feature-file SHA-256 round
             trip, stale cursor readout)
"""

from __future__ import annotations

import hashlib
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import yaml  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton  # noqa: E402

from tescope.config.io import load_config, save_config  # noqa: E402
from tescope.config.model import AnalysisConfig, RepeatSelection, TrackConfig  # noqa: E402
from tescope.core.analysis import run_analysis  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def window(qapp, golden_store):
    from tescope.gui.main_window import MainWindow

    w = MainWindow(store=golden_store)
    yield w
    w.close()


def _cfg(golden_dir, **kw) -> AnalysisConfig:
    return AnalysisConfig(
        assembly="testasm", repeat=RepeatSelection(name=kw.get("repeat", "TST1")),
        tracks=[TrackConfig(file=str(golden_dir["bigwig"]), name="sig"),
                TrackConfig(file=str(golden_dir["bedgraph"]), name="second signal")])


def _show_with_subset(window, golden_dir, golden_store, n=2):
    cfg = _cfg(golden_dir)
    window.apply_config(cfg)
    result = run_analysis(window.collect_config(), store=golden_store)
    window.results.show_result(result)
    tab = window.results.loci_tab
    ids = [tab.model.locus_id_at(r) for r in range(n)]
    tab._select_ids(ids)
    tab._apply_subset(compare=True)
    assert tab.subset is not None
    return ids


# ---------------------------------------------------------------- APP-02
class TestNoStateLeakBetweenProjects:
    def test_subset_and_selection_do_not_reach_the_next_project(
            self, window, golden_dir, golden_store):
        ids = _show_with_subset(window, golden_dir, golden_store)
        a = window.collect_config()
        assert a.loci.selected == ids and a.loci.subset_applied is True

        project_b = _cfg(golden_dir)          # no loci section at all
        assert window.apply_config(project_b) is True
        assert window.results.result is None, "old result must be dropped"
        tab = window.results.loci_tab
        assert tab.subset is None and tab.model is None
        b = window.collect_config()
        assert b.loci.selected == []
        assert b.loci.subset_applied is False
        assert b.loci.estimates_file == ""

        # and after running project B nothing reappears
        result_b = run_analysis(b, store=golden_store)
        window.results.show_result(result_b)
        assert tab.subset is None and tab.selected_locus_ids() == []
        out = window.collect_config()
        assert out.loci.selected == [] and out.loci.subset_applied is False

    def test_cursor_readout_does_not_survive_project_switch(
            self, window, golden_dir, golden_store):
        window.apply_config(_cfg(golden_dir))
        result = run_analysis(window.collect_config(), store=golden_store)
        window.results.show_result(result)
        window.results.cursor_label.setText("base 2,297 | feature: old result")

        window.apply_config(_cfg(golden_dir, repeat="TST2"))

        assert window.results.cursor_label.text() == \
            window.results._cursor_help_text

    def test_cursor_readout_does_not_survive_a_new_result(
            self, window, golden_dir, golden_store):
        window.apply_config(_cfg(golden_dir))
        window.results.show_result(
            run_analysis(window.collect_config(), store=golden_store))
        window.results.cursor_label.setText("base 2,297 | feature: old result")
        # a run of the same project replaces the result without clearing it
        window.results.show_result(
            run_analysis(window.collect_config(), store=golden_store))
        assert window.results.cursor_label.text() == \
            window.results._cursor_help_text

    def test_cleared_result_detaches_the_navigator(
            self, window, golden_dir, golden_store):
        window.apply_config(_cfg(golden_dir))
        window.results.show_result(
            run_analysis(window.collect_config(), store=golden_store))
        assert window.results.navigator.result is not None
        window.apply_config(_cfg(golden_dir, repeat="TST2"))
        assert window.results.navigator.result is None
        assert window.results.navigator.canvas is None

    def test_the_new_projects_own_saved_subset_is_restored(
            self, window, golden_dir, golden_store):
        first = _show_with_subset(window, golden_dir, golden_store, n=2)
        tab = window.results.loci_tab
        other = [tab.model.locus_id_at(r) for r in (3, 4, 5)]
        assert not set(other) & set(first)
        project_b = _cfg(golden_dir)
        project_b.loci.selected = list(other)
        project_b.loci.subset_applied = True
        window.apply_config(project_b)
        b = window.collect_config()
        assert b.loci.selected == other and b.loci.subset_applied is True
        window.results.show_result(run_analysis(b, store=golden_store))
        assert tab.subset is not None
        assert sorted(tab.subset.locus_ids) == sorted(other)

    def test_locus_filter_text_and_sort_are_reset(self, window, golden_dir, golden_store):
        _show_with_subset(window, golden_dir, golden_store)
        tab = window.results.loci_tab
        tab.search_edit.setText("chr1")
        tab.table.sortByColumn(3, Qt.DescendingOrder)
        window.apply_config(_cfg(golden_dir))
        assert tab.search_edit.text() == ""
        assert tab.table.horizontalHeader().sortIndicatorSection() == -1


# ---------------------------------------------------------------- APP-03
class TestStaleSearchDoesNotBlockRestore:
    def test_search_is_cleared_and_repeat_selected(self, window, golden_dir):
        window.selection.genome.set_current("testasm")
        te = window.selection.te
        te.search.setText("TST2")            # user was browsing another family
        assert te.tree.findItems("TST1", Qt.MatchExactly | Qt.MatchRecursive, 0) == []
        assert window.apply_config(_cfg(golden_dir, repeat="TST1")) is True
        assert te.search.text() == ""
        assert te.current_repeat() == "TST1"
        assert te.selected_label.text() == "Selected: TST1"
        window.collect_config().validate()   # "repeat.name is required" is gone

    def test_unknown_repeat_clears_selection_and_label(self, window, golden_dir):
        window.apply_config(_cfg(golden_dir, repeat="TST1"))
        te = window.selection.te
        assert te.current_repeat() == "TST1"
        assert window.apply_config(_cfg(golden_dir, repeat="NOT_A_REPEAT")) is False
        assert te.current_repeat() == ""
        assert te.selected_label.text() == "No repeat selected"

    def test_assembly_change_resets_the_selected_label(self, window, golden_dir):
        window.apply_config(_cfg(golden_dir))
        window.selection.te.set_hierarchy(None)
        assert window.selection.te.selected_label.text() == "No repeat selected"


# ---------------------------------------------------------------- APP-01
class TestProjectReopenRestoresRelativeInputs:
    def test_relative_fasta_and_feature_file_survive_open_and_collect(
            self, window, golden_dir, tmp_path, monkeypatch):
        proj = tmp_path / "pack"
        (proj / "inputs").mkdir(parents=True)
        fasta = proj / "inputs" / "TST1_consensus.fa"
        fasta.write_text(">TST1\n" + "ACGT" * 250 + "\n", encoding="utf-8")
        feats = proj / "inputs" / "user_features.tsv"
        feats.write_text("name\tstart\tend\nORF1\t100\t400\nORF2\t500\t900\n", encoding="utf-8")
        doc = {
            "assembly": "testasm", "repeat": {"name": "TST1"},
            "tracks": [{"file": str(golden_dir["bigwig"]), "name": "sig"}],
            "annotations": {"enabled": True,
                            "provider": "none",
                            "user_features_file": "inputs/user_features.tsv",
                            "feature_files": [
                                {"path": "inputs/user_features.tsv"}]},
            "sequence": {"enabled": True, "source": "fasta",
                         "path": "inputs/TST1_consensus.fa"},
        }
        cfg_file = proj / "config_sequence.yaml"
        cfg_file.write_text(yaml.safe_dump(doc), encoding="utf-8")
        monkeypatch.chdir(tmp_path)          # GUI cwd != project directory
        window.apply_config(load_config(cfg_file))

        panel = window.selection.annotation
        assert panel.project_features_file() == str(feats.resolve())
        assert "user_features.tsv (project)" in panel.files_label.text()
        assert window.selection.sequence.path() == str(fasta.resolve())

        out = window.collect_config()
        assert out.annotations.user_features_file == str(feats.resolve())
        assert out.annotations.enabled is True
        assert out.annotations.provider == "none"
        assert out.annotations.feature_files == [{
            "path": str(feats.resolve()),
            "sha256": hashlib.sha256(feats.read_bytes()).hexdigest(),
        }]
        assert out.sequence.path == str(fasta.resolve())
        assert os.path.exists(out.sequence.path)

        # saved project keeps both, and a later project does not inherit them
        saved = tmp_path / "roundtrip.yaml"
        save_config(out, saved)
        again = load_config(saved)
        assert again.annotations.user_features_file == str(feats.resolve())
        assert again.sequence.path == str(fasta.resolve())
        window.apply_config(_cfg(golden_dir))
        nxt = window.collect_config()
        assert nxt.annotations.user_features_file == ""

    def test_user_feature_file_features_reach_the_analysis(
            self, window, golden_dir, golden_store, tmp_path):
        feats = tmp_path / "user_features.tsv"
        feats.write_text("name\tstart\tend\nORF1\t100\t400\nORF2\t500\t900\n", encoding="utf-8")
        cfg = _cfg(golden_dir)
        cfg.annotations.enabled = True
        cfg.annotations.user_features_file = str(feats)
        window.apply_config(cfg)
        result = run_analysis(window.collect_config(), store=golden_store)
        names = {f.name for f in result.features.user_features} \
            if hasattr(result.features, "user_features") else \
            {f.name for f in getattr(result, "user_features", [])}
        assert {"ORF1", "ORF2"} <= names


# ------------------------------------------------------- LT-04 / LT-05
def _feature_project(tmp_path, golden_dir, annotations: dict):
    proj = tmp_path / "proj"
    proj.mkdir()
    feats = proj / "features.tsv"
    feats.write_text("name\tstart\tend\nORF1\t100\t400\n", encoding="utf-8")
    doc = {"assembly": "testasm", "repeat": {"name": "TST1"},
           "tracks": [{"file": str(golden_dir["bigwig"]), "name": "sig"}],
           "annotations": {"enabled": True, **annotations}}
    cfg_file = proj / "project.yaml"
    cfg_file.write_text(yaml.safe_dump(doc), encoding="utf-8")
    return cfg_file, feats


class TestProjectAnnotationRoundTrip:
    def test_provider_none_and_required_survive_save_and_reopen(
            self, window, golden_dir, tmp_path):
        cfg_file, _ = _feature_project(
            tmp_path, golden_dir, {"provider": "none", "required": True})
        window.apply_config(load_config(cfg_file))
        saved = tmp_path / "saved.yaml"
        save_config(window.collect_config(), saved)
        doc = yaml.safe_load(saved.read_text(encoding="utf-8"))
        assert doc["annotations"]["provider"] == "none"
        assert doc["annotations"]["required"] is True
        window.apply_config(load_config(saved))
        again = window.collect_config()
        assert again.annotations.provider == "none"
        assert again.annotations.required is True

    def test_new_project_keeps_the_model_defaults(self, window):
        from tescope.config.model import AnnotationConfig

        out = window.collect_config()
        assert out.annotations.provider == AnnotationConfig().provider
        assert out.annotations.required is AnnotationConfig().required

    def test_path_only_feature_file_gets_its_sha256_on_save(
            self, window, golden_dir, tmp_path):
        cfg_file, feats = _feature_project(
            tmp_path, golden_dir, {"feature_files": [{"path": "features.tsv"}]})
        window.apply_config(load_config(cfg_file))
        saved = tmp_path / "saved.yaml"
        save_config(window.collect_config(), saved)
        entry = yaml.safe_load(saved.read_text(encoding="utf-8"))["annotations"]["feature_files"][0]
        assert entry["sha256"] == hashlib.sha256(feats.read_bytes()).hexdigest()
        assert "changed" not in window.selection.annotation.files_label.text()

    def test_recorded_sha256_is_kept_and_a_mismatch_is_shown(
            self, window, golden_dir, tmp_path):
        recorded = "0" * 64
        cfg_file, feats = _feature_project(
            tmp_path, golden_dir,
            {"feature_files": [{"path": "features.tsv", "sha256": recorded}]})
        window.apply_config(load_config(cfg_file))
        panel = window.selection.annotation
        current = hashlib.sha256(feats.read_bytes()).hexdigest()
        assert panel.changed_feature_files() == {
            str(feats.resolve()): (recorded, current)}
        assert "changed since attached" in panel.files_label.text()
        assert current in panel.files_label.toolTip()
        out = window.collect_config()
        assert out.annotations.feature_files[0]["sha256"] == recorded

    def test_open_project_reports_a_changed_feature_file(
            self, window, golden_dir, tmp_path, monkeypatch):
        cfg_file, _ = _feature_project(
            tmp_path, golden_dir,
            {"feature_files": [{"path": "features.tsv", "sha256": "1" * 64}]})
        from PySide6.QtWidgets import QFileDialog

        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            staticmethod(lambda *a, **k: (str(cfg_file), "")))
        window.open_project()
        assert "changed since attached" in window.status_label.text()
        assert window.status_label.property("state") == "warn"
        # the status line elides on the right: the warning must lead,
        # not follow a long project path
        assert window.status_label.text().startswith("1 feature file(s) changed")

    def test_feature_file_restored_after_open_gets_its_sha256_on_save(
            self, window, golden_dir, tmp_path):
        cfg_file, feats = _feature_project(
            tmp_path, golden_dir, {"feature_files": [{"path": "features.tsv"}]})
        content = feats.read_bytes()
        feats.unlink()
        window.apply_config(load_config(cfg_file))
        feats.write_bytes(content)  # e.g. a network drive reconnected
        saved = tmp_path / "saved.yaml"
        save_config(window.collect_config(), saved)
        entry = yaml.safe_load(saved.read_text(encoding="utf-8"))["annotations"]["feature_files"][0]
        assert entry["sha256"] == hashlib.sha256(content).hexdigest()

    def test_missing_feature_file_stays_path_only(
            self, window, golden_dir, tmp_path):
        cfg_file, feats = _feature_project(
            tmp_path, golden_dir, {"feature_files": [{"path": "features.tsv"}]})
        feats.unlink()
        window.apply_config(load_config(cfg_file))
        entry = window.collect_config().annotations.feature_files[0]
        assert entry == {"path": str(feats.resolve())}
        assert window.selection.annotation.changed_feature_files() == {}


# ---------------------------------------------------------------- APP-04
class TestNumericSorting:
    def test_length_column_sorts_numerically_both_ways(
            self, window, golden_dir, golden_store):
        window.apply_config(_cfg(golden_dir))
        window.results.show_result(
            run_analysis(window.collect_config(), store=golden_store))
        tab = window.results.loci_tab
        col = next(i for i in range(tab.model.columnCount())
                   if tab.model.headerData(i, Qt.Horizontal) == "Length (bp)")

        def lengths():
            return [int(tab.proxy.index(r, col).data(Qt.DisplayRole))
                    for r in range(tab.proxy.rowCount())]

        unsorted = lengths()
        assert len(set(unsorted)) > 1
        tab.table.sortByColumn(col, Qt.AscendingOrder)
        assert lengths() == sorted(unsorted)
        tab.table.sortByColumn(col, Qt.DescendingOrder)
        assert lengths() == sorted(unsorted, reverse=True)

    def test_sort_role_returns_native_types(self, window, golden_dir, golden_store):
        window.apply_config(_cfg(golden_dir))
        window.results.show_result(
            run_analysis(window.collect_config(), store=golden_store))
        m = window.results.loci_tab.model
        for c in range(m.columnCount()):
            v = m.data(m.index(0, c), Qt.UserRole)
            assert type(v) in (int, float, bool, str), (c, type(v))


# ---------------------------------------------------------------- APP-05
class TestSubsetPlotLayout:
    def test_canvas_height_scales_with_tracks(self, window, golden_dir, golden_store):
        from tescope.gui.widgets import loci as loci_mod

        window.resize(1392, 1000)
        window.show()
        tab = window.results.loci_tab
        window.results.setCurrentWidget(tab)
        QApplication.processEvents()
        _show_with_subset(window, golden_dir, golden_store)
        QApplication.processEvents()
        n_tracks = len(tab.canvas.canvas.figure.axes) // 2
        assert n_tracks == 2
        need = loci_mod._CANVAS_BASE_H + loci_mod._CANVAS_PER_TRACK_H * n_tracks
        # the PREFERRED plot share follows the tracks; the minimum is the
        # fixed scrollable viewport, so the window minimum does not grow
        # with the track count (Windows LT-01)
        assert tab._split.sizes()[1] >= need
        assert tab.canvas.minimumHeight() == loci_mod._CANVAS_MIN_VIEW_H
        tab._clear_subset()
        assert tab.canvas.minimumHeight() == 0

    def test_window_minimum_fits_a_150pct_full_hd_work_area(
            self, window, golden_dir, golden_store):
        """LT-01: 1920x1080 at 150 % leaves 1280x672 logical px (taskbar
        excluded). With the compare plot shown and the Loci action
        buttons wrapped onto two rows, the window minimum plus a title
        bar must fit; before the fix the plot minimum grew by 125 px per
        track and the frame ended 38 physical px below the work area."""
        from tescope.gui.screen_fit import _FRAME
        from tescope.gui.widgets import loci as loci_mod

        window.resize(840, 600)
        window.show()
        _show_with_subset(window, golden_dir, golden_store)
        tab = window.results.loci_tab
        window.results.setCurrentWidget(tab)
        for _ in range(4):
            QApplication.processEvents()
        # the narrow window wraps the Loci action buttons onto two rows
        assert tab.actions_row.height() >= 2 * tab.compare_btn.height()
        assert window.minimumSizeHint().height() + _FRAME.height() <= 672
        assert tab.canvas.minimumHeight() == loci_mod._CANVAS_MIN_VIEW_H

    def test_compare_plot_minimum_does_not_depend_on_track_count(
            self, window, golden_dir, golden_store):
        _show_with_subset(window, golden_dir, golden_store)
        tab = window.results.loci_tab
        two = tab.canvas.minimumHeight()
        tab._fit_canvas(6, strip=True)
        assert tab.canvas.minimumHeight() == two

    def test_table_gets_the_space_back_without_a_subset(
            self, window, golden_dir, golden_store):
        window.resize(1392, 852)
        window.show()
        _show_with_subset(window, golden_dir, golden_store)
        QApplication.processEvents()
        tab = window.results.loci_tab
        window.results.setCurrentWidget(tab)
        QApplication.processEvents()
        with_subset = tab._split.sizes()
        assert with_subset[1] >= tab.canvas.minimumHeight() > 0
        # project switch: no subset any more -> the table dominates again
        window.apply_config(_cfg(golden_dir))
        window.results.show_result(
            run_analysis(window.collect_config(), store=golden_store))
        window.results.setCurrentWidget(tab)
        QApplication.processEvents()
        table_h, canvas_h = tab._split.sizes()
        assert table_h > 2 * canvas_h, (table_h, canvas_h)

    def test_long_track_names_are_wrapped(self):
        from tescope.plotting.profiles import _wrap_label

        assert "\n" in _wrap_label("H3K9me3 fold change over control")
        assert _wrap_label("sig") == "sig"

    def test_subset_figure_axes_do_not_overlap_at_default_size(
            self, window, golden_dir, golden_store):
        window.resize(1392, 852)
        window.show()
        _show_with_subset(window, golden_dir, golden_store)
        QApplication.processEvents()
        fig = window.results.loci_tab.canvas.canvas.figure
        fig.canvas.draw()
        boxes = [ax.get_tightbbox(fig.canvas.get_renderer()) for ax in fig.axes]
        for upper, lower in zip(boxes, boxes[1:]):
            assert lower.y1 <= upper.y0 + 1.0, "stacked panels overlap"
        assert min(ax.get_window_extent().height for ax in fig.axes[::2]) >= 45


# ---------------------------------------------------------------- APP-06
class TestExportFailuresAreShown:
    @pytest.mark.parametrize("exc", [ModuleNotFoundError("No module named "
                                                         "'matplotlib.backends.backend_svg'"),
                                     RuntimeError("boom")])
    def test_profile_export_reports_any_exception(
            self, window, golden_dir, golden_store, tmp_path, monkeypatch, exc):
        from PySide6.QtWidgets import QFileDialog

        from tescope.gui.widgets import results as results_mod

        window.apply_config(_cfg(golden_dir))
        window.results.show_result(
            run_analysis(window.collect_config(), store=golden_store))
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *a, **k: (str(tmp_path / "fig.svg"), "SVG (*.svg)"))

        def boom(*a, **k):
            raise exc

        monkeypatch.setattr(results_mod, "save_figure", boom)
        shown = []
        monkeypatch.setattr(QMessageBox, "critical",
                            lambda *a, **k: shown.append(a[2]) or QMessageBox.Ok)
        monkeypatch.setattr(QMessageBox, "information",
                            lambda *a, **k: shown.append("SUCCESS") or QMessageBox.Ok)
        window.results._export_figure()
        assert len(shown) == 1 and shown[0] != "SUCCESS"
        assert "SVG export failed" in shown[0]

    @pytest.mark.parametrize("fmt", ["svg", "pdf", "png"])
    def test_profile_export_writes_each_format(
            self, window, golden_dir, golden_store, tmp_path, monkeypatch, fmt):
        from PySide6.QtWidgets import QFileDialog

        window.apply_config(_cfg(golden_dir))
        window.results.show_result(
            run_analysis(window.collect_config(), store=golden_store))
        target = tmp_path / f"figure.{fmt}"
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *a, **k: (str(target), f"{fmt.upper()} (*.{fmt})"))
        monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: QMessageBox.Ok)
        window.results._export_figure()
        assert target.stat().st_size > 0
        assert (tmp_path / "figure.figure.json").exists()


# ---------------------------------------------------------------- APP-07
class TestAboutDialogButtons:
    def test_every_button_is_wide_enough_for_its_label(self, qapp, monkeypatch, tmp_path):
        from tescope.gui.widgets import about_dialog as ad

        files = {}
        for label in ("License (MIT)", "How to cite", "Help", "Third-party notices"):
            f = tmp_path / (label.replace(" ", "_") + ".txt")
            f.write_text("x", encoding="utf-8")
            files[label] = f
        monkeypatch.setattr(ad, "_local_resources", lambda: files)
        dlg = ad.AboutDialog()
        dlg.show()
        QApplication.processEvents()
        buttons = [b for b in dlg.findChildren(QPushButton) if b.text() in files]
        assert len(buttons) == 4
        for b in buttons:
            text_w = b.fontMetrics().horizontalAdvance(b.text())
            assert b.width() >= text_w + 16, (b.text(), b.width(), text_w)
            assert b.geometry().right() <= dlg.width()
        dlg.close()
