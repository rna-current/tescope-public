"""D01 (2026-12-15 Linux GUI validation of 0.2.2rc2): opening a project whose
assembly is not installed must never leave the previously selected assembly
in charge.

Observed in the frozen rc2 bundle: with the custom assembly ``demo``
installed and selected, opening a project that asks for an unknown custom
assembly kept ``demo``/``L1demo`` selected, Run analysed the 60 demo
records and Save wrote ``assembly: demo``. Cause: GenomePanel.set_current
ignored names absent from the assembly list. Built-in but uninstalled
assemblies (mm39) were listed and therefore already handled.

Offscreen widget tests; they do not replace the observed GUI retest.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import yaml  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from tescope.config.model import AnalysisConfig, RepeatSelection, TrackConfig  # noqa: E402
from tescope.core.analysis import run_analysis  # noqa: E402
from tescope.core.reference.store import ReferenceStore  # noqa: E402

FIRST = "first_custom"            # installed, plays the role of 'demo'
MISSING = "tescope_missing_custom_d01"
MISSING_2 = "tescope_missing_custom_d01_b"


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture()
def store(golden_dir, tmp_path):
    """Own store per test: recovery tests install into it."""
    s = ReferenceStore(cache_dir=tmp_path / "cache")
    s.add_custom(FIRST, golden_dir["out"],
                 chrom_sizes_path=golden_dir["chrom_sizes"],
                 notes="synthetic golden dataset (test fixture)")
    return s


@pytest.fixture()
def window(qapp, store, monkeypatch):
    from tescope.gui.main_window import MainWindow

    w = MainWindow(store=store)
    w.warnings = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda *a, **k: w.warnings.append(a[2]) or QMessageBox.Ok)
    yield w
    w.close()


def _cfg(golden_dir, assembly: str) -> AnalysisConfig:
    return AnalysisConfig(
        assembly=assembly, repeat=RepeatSelection(name="TST1"),
        tracks=[TrackConfig(file=str(golden_dir["bigwig"]), name="sig")])


def _show_valid_result(window, golden_dir, store):
    assert window.apply_config(_cfg(golden_dir, FIRST)) is True
    result = run_analysis(window.collect_config(), store=store)
    window.results.show_result(result)
    assert window.results.result is not None


def _no_analysis_started(window, monkeypatch):
    started = []
    import tescope.gui.main_window as mw
    monkeypatch.setattr(mw, "AnalysisWorker",
                        lambda *a, **k: started.append(a) or pytest.fail(
                            "analysis must not start for a missing reference"))
    window.run_analysis()
    return started


class TestMissingCustomAfterInstalledCustom:
    def test_previous_assembly_is_not_kept(self, window, golden_dir, store):
        _show_valid_result(window, golden_dir, store)
        found = window.apply_config(_cfg(golden_dir, MISSING))
        assert found is False
        genome = window.selection.genome
        assert genome.current() == MISSING, "requested identity must be selected"
        assert "not installed" in genome.combo.currentText()
        assert not genome.fetch_btn.isEnabled(), "a custom name cannot be downloaded"
        assert window.selection.te.current_repeat() == ""
        assert window.selection.te.tree.topLevelItemCount() == 0, \
            "the previous assembly's repeats must not stay selectable"
        assert window.results.result is None, "stale result must be dropped"
        assert window._repeat_annotation is None

    def test_run_is_blocked_with_actionable_message(
            self, window, golden_dir, store, monkeypatch):
        _show_valid_result(window, golden_dir, store)
        window.apply_config(_cfg(golden_dir, MISSING))
        assert _no_analysis_started(window, monkeypatch) == []
        msg = window.warnings[-1]
        assert MISSING in msg and "Import custom" in msg
        assert window.results.result is None

    def test_save_keeps_requested_identity(self, window, golden_dir, store,
                                           tmp_path, monkeypatch):
        window.apply_config(_cfg(golden_dir, FIRST))
        window.apply_config(_cfg(golden_dir, MISSING))
        out = tmp_path / "saved.yaml"
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *a, **k: (str(out), ""))
        window.save_project()
        saved = yaml.safe_load(out.read_text(encoding="utf-8"))
        assert saved["assembly"] == MISSING      # never FIRST
        assert saved["repeat"]["name"] == "TST1"

    def test_open_project_warns_and_names_the_fix(self, window, golden_dir,
                                                   tmp_path, monkeypatch):
        from tescope.config.io import save_config

        window.apply_config(_cfg(golden_dir, FIRST))
        path = tmp_path / "missing.yaml"
        save_config(_cfg(golden_dir, MISSING), path)
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            lambda *a, **k: (str(path), ""))
        window.open_project()
        assert window.selection.genome.current() == MISSING
        assert len(window.warnings) == 1
        msg = window.warnings[0]
        assert MISSING in msg and "Import custom" in msg
        assert "previously selected assembly" in msg

    def test_second_missing_custom_replaces_the_first(self, window, golden_dir):
        window.apply_config(_cfg(golden_dir, MISSING))
        window.apply_config(_cfg(golden_dir, MISSING_2))
        combo = window.selection.genome.combo
        names = [combo.itemData(i) for i in range(combo.count())]
        assert window.selection.genome.current() == MISSING_2
        assert MISSING not in names and names.count(MISSING_2) == 1
        assert FIRST in names


class TestMissingBuiltIn:
    def test_uninstalled_builtin_is_selected_and_downloadable(
            self, window, golden_dir, store, monkeypatch):
        _show_valid_result(window, golden_dir, store)
        assert window.apply_config(_cfg(golden_dir, "mm39")) is False
        genome = window.selection.genome
        assert genome.current() == "mm39"
        assert genome.fetch_btn.isEnabled()
        assert window.selection.te.current_repeat() == ""
        assert window.results.result is None
        assert _no_analysis_started(window, monkeypatch) == []
        assert "Download annotation" in window.warnings[-1]


class TestValidProjectAndRecovery:
    def test_valid_project_reopens_after_a_missing_one(self, window, golden_dir,
                                                       store):
        window.apply_config(_cfg(golden_dir, MISSING))
        assert window.apply_config(_cfg(golden_dir, FIRST)) is True
        assert window.selection.genome.current() == FIRST
        assert window.selection.te.current_repeat() == "TST1"
        result = run_analysis(window.collect_config(), store=store)
        assert result.config.assembly == FIRST and result.n_selected > 0

    def test_importing_the_requested_reference_recovers(self, window, golden_dir,
                                                        store, monkeypatch):
        window.apply_config(_cfg(golden_dir, MISSING))
        # what Import custom… does in its worker, then the GUI completion slot
        store.add_custom(MISSING, golden_dir["out"],
                         chrom_sizes_path=golden_dir["chrom_sizes"],
                         notes="synthetic golden dataset (test fixture)")
        window._on_fetch_done(MISSING)
        assert window.selection.genome.current() == MISSING
        assert "not installed" not in window.selection.genome.combo.currentText()
        assert window.selection.te.current_repeat() == "TST1"
        cfg = window.collect_config()
        assert cfg.assembly == MISSING and cfg.repeat.name == "TST1"
        result = run_analysis(cfg, store=store)
        assert result.config.assembly == MISSING and result.n_selected > 0

    def test_import_dialog_suggests_the_requested_name(self, window, golden_dir,
                                                       monkeypatch):
        from PySide6.QtWidgets import QInputDialog

        window.apply_config(_cfg(golden_dir, MISSING))
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            lambda *a, **k: ("/nonexistent/x.out", ""))
        seen = {}

        def fake_get_text(*a, **k):
            seen.update(k)
            return "", False
        monkeypatch.setattr(QInputDialog, "getText", fake_get_text)
        window._import_custom()
        assert seen.get("text") == MISSING
