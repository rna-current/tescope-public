"""X01 (2026-12-16 Windows GUI review of 0.2.2rc3): a previous successful
result stayed on screen and exportable after the inputs changed.

Observed with the rc3 Windows build:

A. a successful sequence run, then the uninstalled ``mm39`` chosen in the
   reference dropdown — the left panel read "mm39 / No repeat selected"
   while the plot still showed L1demo (demo) and Export data wrote the
   earlier result again;
B. a successful sequence run, then a consensus feature file declaring
   another model (L1HS) added and Run — the run was correctly refused,
   but the old plot stayed and Export data wrote the earlier result.

No wrong numbers were produced (every exported file was byte-identical to
the earlier successful export, with ``assembly: demo``); the defect is
that the shown/exported result could be mistaken for the current inputs.

Policy under test (see docs/troubleshooting.md, "Which result is shown"):
- a change of the analysed identity (reference assembly or TE) or a
  failed/refused run clears the shown result; result-dependent actions
  are disabled until a run succeeds again;
- a run that finishes after its inputs were replaced (project opened or
  identity changed meanwhile) is discarded, not shown;
- presentation changes (view, axis, normalisation, SEM, replicates,
  style) keep the result;
- other input edits without a rerun keep the result, and every export
  then asks for explicit confirmation naming the shown analysis; the
  exported provenance is always the shown result's own configuration.

Offscreen widget tests with the synthetic golden fixture (SIMULATED test
data). They do not replace the observed GUI retest.
"""

from __future__ import annotations

import os
import time

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import yaml  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from tescope.config.model import AnalysisConfig, RepeatSelection, TrackConfig  # noqa: E402
from tescope.core.reference.store import ReferenceStore  # noqa: E402

ASM = "first_custom"
UNINSTALLED_BUILTIN = "mm39"

# same shape as tests/unit/test_feature_files.py TEMPLATE; declares another
# consensus model than the analysed TST1, so the run must be refused
MISMATCH = """# tescope-features v1
# target: consensus
# reference: L1HS
# coordinates: 0-based-half-open
feature_id\tstart\tend\tstrand\tlabel\ttype\tparent_id\tsource
UTR5\t0\t100\t+\t5'UTR\tUTR\t\tliterature
"""


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture()
def store(golden_dir, tmp_path):
    s = ReferenceStore(cache_dir=tmp_path / "cache")
    s.add_custom(ASM, golden_dir["out"],
                 chrom_sizes_path=golden_dir["chrom_sizes"],
                 notes="synthetic golden dataset (test fixture)")
    return s


@pytest.fixture()
def window(qapp, store, monkeypatch):
    from tescope.gui.main_window import MainWindow

    w = MainWindow(store=store)
    w.dialogs = []
    w.answer = QMessageBox.Cancel

    def record(kind):
        def _f(*a, **k):
            w.dialogs.append((kind, a[1], a[2]))
            return w.answer if kind == "question" else QMessageBox.Ok
        return _f

    for kind in ("warning", "critical", "information", "question"):
        monkeypatch.setattr(QMessageBox, kind, record(kind))
    yield w
    w.close()


def _cfg(golden_dir) -> AnalysisConfig:
    return AnalysisConfig(
        assembly=ASM, repeat=RepeatSelection(name="TST1"),
        tracks=[TrackConfig(file=str(golden_dir["bigwig"]), name="sig")])


def _wait_for_run(window, qapp, timeout=60.0):
    """Process events until the asynchronous analysis has reported back."""
    deadline = time.monotonic() + timeout
    while not window.run_btn.isEnabled():
        qapp.processEvents()
        if time.monotonic() > deadline:
            pytest.fail("analysis did not finish")
        time.sleep(0.01)
    for _ in range(5):
        qapp.processEvents()


def _successful_run(window, qapp, golden_dir):
    assert window.apply_config(_cfg(golden_dir)) is True
    window.run_analysis()
    _wait_for_run(window, qapp)
    assert window.results.result is not None, window.dialogs
    assert window.results.result.config.assembly == ASM


def _export_data_to(window, monkeypatch, directory) -> list:
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *a, **k: str(directory))
    window.results._export_data()
    return sorted(p.name for p in directory.iterdir()) if directory.exists() else []


def _result_actions_enabled(window) -> dict:
    r = window.results
    return {
        "export_data": r.export_data_btn.isEnabled(),
        "export_figure": r.export_fig_btn.isEnabled(),
        "export_heatmap": r.heat_export_btn.isEnabled(),
        "style": r.style_btn.isEnabled(),
        "export_fasta": r.fasta_btn.isEnabled(),
        "copy_sequence": r.copy_seq_btn.isEnabled(),
    }


def _add_mismatch_feature_file(window, tmp_path):
    path = tmp_path / "fixture_reference_mismatch.tsv"
    path.write_text(MISMATCH, encoding="utf-8")
    window.selection.annotation.set_feature_file_entries([{"path": str(path)}])


class TestPathA_ManualReferenceChange:
    def test_choosing_an_uninstalled_reference_clears_the_shown_result(
            self, window, qapp, golden_dir, monkeypatch, tmp_path):
        _successful_run(window, qapp, golden_dir)
        combo = window.selection.genome.combo
        combo.setCurrentIndex(combo.findData(UNINSTALLED_BUILTIN))
        assert window.selection.genome.current() == UNINSTALLED_BUILTIN
        assert window.results.result is None
        assert window.results.profile_canvas.canvas is None
        assert window.results.qc_widget.rowCount() == 0
        assert not any(_result_actions_enabled(window).values())
        out = tmp_path / "export_a"
        out.mkdir()
        assert _export_data_to(window, monkeypatch, out) == []

    def test_choosing_another_installed_repeat_clears_the_shown_result(
            self, window, qapp, golden_dir):
        _successful_run(window, qapp, golden_dir)
        names = [n for n in window.store.hierarchy(ASM)["repeat_name"]
                 if n != "TST1"]
        assert names, "golden fixture has a second repeat"
        assert window.selection.te.select_repeat(names[0])
        assert window.results.result is None

    def test_reselecting_the_same_identity_keeps_the_result(
            self, window, qapp, golden_dir):
        _successful_run(window, qapp, golden_dir)
        shown = window.results.result
        window.selection.te.select_repeat("TST1")
        window._refresh_assemblies()  # re-emits the current assembly
        assert window.results.result is shown

    def test_recovery_after_returning_to_the_installed_reference(
            self, window, qapp, golden_dir, monkeypatch, tmp_path):
        _successful_run(window, qapp, golden_dir)
        combo = window.selection.genome.combo
        combo.setCurrentIndex(combo.findData(UNINSTALLED_BUILTIN))
        combo.setCurrentIndex(combo.findData(ASM))
        assert window.selection.te.select_repeat("TST1")
        window.run_analysis()
        _wait_for_run(window, qapp)
        assert window.results.result is not None
        assert all(v for k, v in _result_actions_enabled(window).items()
                   if k in ("export_data", "export_figure", "style"))
        out = tmp_path / "export_a_recovered"
        out.mkdir()
        files = _export_data_to(window, monkeypatch, out)
        assert "analysis.yaml" in files
        saved = yaml.safe_load((out / "analysis.yaml").read_text(encoding="utf-8"))
        assert saved["assembly"] == ASM
        assert not [d for d in window.dialogs if d[0] == "question"]


class TestPathB_FailedRun:
    def test_a_refused_run_clears_the_previous_result(
            self, window, qapp, golden_dir, monkeypatch, tmp_path):
        _successful_run(window, qapp, golden_dir)
        _add_mismatch_feature_file(window, tmp_path)
        window.run_analysis()
        _wait_for_run(window, qapp)
        failures = [d for d in window.dialogs if d[0] == "critical"]
        assert failures and "L1HS" in failures[-1][2]
        assert "no result is shown" in failures[-1][2].lower()
        assert window.results.result is None
        assert window.results.profile_canvas.canvas is None
        assert not any(_result_actions_enabled(window).values())
        out = tmp_path / "export_b"
        out.mkdir()
        assert _export_data_to(window, monkeypatch, out) == []

    def test_recovery_after_removing_the_incompatible_file(
            self, window, qapp, golden_dir, monkeypatch, tmp_path):
        _successful_run(window, qapp, golden_dir)
        _add_mismatch_feature_file(window, tmp_path)
        window.run_analysis()
        _wait_for_run(window, qapp)
        assert window.results.result is None
        window.selection.annotation.set_feature_file_entries([])
        window.run_analysis()
        _wait_for_run(window, qapp)
        assert window.results.result is not None
        out = tmp_path / "export_b_recovered"
        out.mkdir()
        files = _export_data_to(window, monkeypatch, out)
        saved = yaml.safe_load((out / "analysis.yaml").read_text(encoding="utf-8"))
        assert saved["annotations"]["feature_files"] == []
        assert "copies.tsv" in files
        assert not [d for d in window.dialogs if d[0] == "question"]


class TestAsynchronousCompletion:
    def test_a_run_finishing_after_the_reference_changed_is_discarded(
            self, window, qapp, golden_dir):
        _successful_run(window, qapp, golden_dir)
        window.run_analysis()
        # the result signal is queued; it cannot arrive before this change
        combo = window.selection.genome.combo
        combo.setCurrentIndex(combo.findData(UNINSTALLED_BUILTIN))
        _wait_for_run(window, qapp)
        assert window.results.result is None
        assert window.selection.genome.current() == UNINSTALLED_BUILTIN

    def test_a_run_finishing_after_another_project_was_opened_is_discarded(
            self, window, qapp, golden_dir):
        assert window.apply_config(_cfg(golden_dir)) is True
        window.run_analysis()
        other = _cfg(golden_dir)
        other.assembly = "tescope_missing_custom_x01"
        window.apply_config(other)
        _wait_for_run(window, qapp)
        assert window.results.result is None


class TestRetainedResultAfterOtherEdits:
    def test_presentation_changes_keep_the_result_without_a_prompt(
            self, window, qapp, golden_dir, monkeypatch, tmp_path):
        _successful_run(window, qapp, golden_dir)
        shown = window.results.result
        window.results.norm_combo.setCurrentText("zscore")
        window.results.sem_check.setChecked(False)
        window.results.mode_combo.setCurrentText("overlay")
        assert window.results.result is shown
        out = tmp_path / "export_presentation"
        out.mkdir()
        assert "analysis.yaml" in _export_data_to(window, monkeypatch, out)
        assert not [d for d in window.dialogs if d[0] == "question"]

    def test_input_edit_without_rerun_asks_and_cancel_writes_nothing(
            self, window, qapp, golden_dir, monkeypatch, tmp_path):
        _successful_run(window, qapp, golden_dir)
        window.selection.filters.len_check.setChecked(True)
        window.answer = QMessageBox.Cancel
        out = tmp_path / "export_cancel"
        out.mkdir()
        assert _export_data_to(window, monkeypatch, out) == []
        asked = [d for d in window.dialogs if d[0] == "question"]
        assert asked and "TST1" in asked[-1][2] and ASM in asked[-1][2]

    def test_confirmed_export_carries_the_shown_results_own_settings(
            self, window, qapp, golden_dir, monkeypatch, tmp_path):
        _successful_run(window, qapp, golden_dir)
        window.selection.filters.len_check.setChecked(True)
        window.answer = QMessageBox.Yes
        out = tmp_path / "export_yes"
        out.mkdir()
        assert "analysis.yaml" in _export_data_to(window, monkeypatch, out)
        saved = yaml.safe_load((out / "analysis.yaml").read_text(encoding="utf-8"))
        # the filter enabled after the run is NOT in the exported provenance
        assert saved["filters"] == window.results.result.config.to_dict()["filters"]
        assert saved["filters"] != window.collect_config().to_dict()["filters"]

    def test_figure_exports_are_guarded_too(
            self, window, qapp, golden_dir, monkeypatch, tmp_path):
        _successful_run(window, qapp, golden_dir)
        window.selection.filters.len_check.setChecked(True)
        window.answer = QMessageBox.Cancel
        target = tmp_path / "fig.png"
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *a, **k: (str(target), "PNG (*.png)"))
        window.results._export_figure()
        window.results._export_heatmap()
        window.results.profile_canvas.toolbar.save_figure()
        assert not target.exists()
        assert len([d for d in window.dialogs if d[0] == "question"]) == 3
