"""X02 (2026-12-16 Windows GUI review of 0.2.2rc3): left-panel values clipped.

At the default 1392x851 window on Windows the last digit of "Copies 60"
and the end of "installed" were cut off; maximised (1536x816) they were
readable, restored they were cut again. Cause: the sidebar is a
vertical-only scroll area whose fixed 400 px minimum ignored the vertical
scrollbar and the platform font metrics, so its viewport could become
narrower than the content's minimum width and the right edge was clipped.

These are offscreen geometry checks (Qt "offscreen" platform, its own
font metrics). They verify the layout rule — content never wider than the
visible viewport, value column wide enough for its text — at several
window sizes, after maximise/restore, at the splitter minimum, with a long
FASTA path and with a larger font. They are NOT evidence of the rendered
result on Windows, macOS or Linux desktops; that needs the observed GUI
retest (DPI scaling, native fonts and native styles differ).
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea, QSplitter  # noqa: E402

from tescope.config.model import (  # noqa: E402
    AnalysisConfig,
    RepeatSelection,
    SequenceConfig,
    TrackConfig,
)
from tescope.core.reference.store import ReferenceStore  # noqa: E402

ASM = "first_custom"


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture()
def window(qapp, golden_dir, tmp_path):
    from tescope.gui.main_window import MainWindow

    store = ReferenceStore(cache_dir=tmp_path / "cache")
    store.add_custom(ASM, golden_dir["out"],
                     chrom_sizes_path=golden_dir["chrom_sizes"],
                     notes="synthetic golden dataset (test fixture)")
    w = MainWindow(store=store)
    long_dir = tmp_path.joinpath(
        *["a_rather_long_directory_name_for_consensus_libraries"] * 4)
    long_dir.mkdir(parents=True)
    fasta = long_dir / "consensus_library_with_a_long_file_name.fa"
    fasta.write_text(">TST1\nACGT\n", encoding="utf-8")  # path display only; never analysed here
    cfg = AnalysisConfig(
        assembly=ASM, repeat=RepeatSelection(name="TST1"),
        tracks=[TrackConfig(file=str(golden_dir["bigwig"]), name="sig")],
        sequence=SequenceConfig(enabled=True, source="fasta",
                                path=str(fasta)))
    assert w.apply_config(cfg)
    w.show()
    yield w
    w.close()


def _settle(qapp):
    for _ in range(4):
        qapp.processEvents()


def _assert_nothing_clipped(window, where: str):
    scroll = window.findChild(QScrollArea, "leftScroll")
    viewport = scroll.viewport()
    content = scroll.widget()
    assert content.width() <= viewport.width(), (
        f"{where}: sidebar content {content.width()} px wider than its "
        f"visible viewport {viewport.width()} px")
    tree = window.selection.te.tree
    header = tree.header()
    right = header.sectionViewportPosition(1) + header.sectionSize(1)
    assert right <= tree.viewport().width(), f"{where}: Copies column cut"
    leaf = tree.currentItem()
    assert leaf is not None and leaf.text(1)
    needed = tree.fontMetrics().horizontalAdvance(leaf.text(1))
    assert header.sectionSize(1) >= needed, f"{where}: count text wider than column"
    status = window.selection.genome.status
    assert status.text().endswith("installed")
    edge = status.mapTo(content, status.rect().topRight()).x()
    assert edge < viewport.width(), f"{where}: '{status.text()}' cut"
    assert status.width() >= status.sizeHint().width(), f"{where}: status squeezed"


def _drag_to_just_below_minimum(splitter):
    """Drag the handle a little past the sidebar's minimum width (dragging
    it far enough collapses the sidebar entirely — hidden, not clipped —
    which Qt allows by design and rc3 also allowed)."""
    sidebar = splitter.widget(0)
    target = max(sidebar.minimumSizeHint().width(), sidebar.minimumWidth()) - 20
    splitter.moveSplitter(target, 1)


def test_reported_window_sizes_and_restore(window, qapp):
    for size, where in (((1392, 851), "default"), ((1536, 816), "maximised"),
                        ((1392, 851), "restored")):
        window.resize(*size)
        _settle(qapp)
        _assert_nothing_clipped(window, where)


def test_smallest_window_and_splitter_minimum(window, qapp):
    window.resize(400, 400)  # clamps to the window's minimum size
    _settle(qapp)
    _assert_nothing_clipped(window, "window minimum")
    window.resize(1392, 851)
    _settle(qapp)
    splitter = window.findChild(QSplitter)
    _drag_to_just_below_minimum(splitter)
    _settle(qapp)
    _assert_nothing_clipped(window, "splitter minimum")


def test_larger_font_recomputes_the_minimum(window, qapp):
    font = QFont(window.font())
    font.setPointSizeF(font.pointSizeF() * 1.4)  # e.g. a larger UI font/DPI
    window.setFont(font)
    _settle(qapp)
    window.resize(1392, 851)
    _settle(qapp)
    splitter = window.findChild(QSplitter)
    _drag_to_just_below_minimum(splitter)
    _settle(qapp)
    _assert_nothing_clipped(window, "larger font, splitter minimum")


def test_long_unbroken_user_text_does_not_widen_the_sidebar(window, qapp, tmp_path):
    """Found in the rc4 scripted-input GUI run (Linux bundle, Xvnc): adding
    the feature file ``fixture_reference_mismatch.tsv`` widened the window
    from 1424 to 1471 px, because the sidebar minimum now follows its
    content and a file name is one unbreakable word. A long enough name
    (or repeat name) would push the window past the screen edge. User text
    in sidebar labels must wrap instead, and still be shown in full."""
    window.resize(1392, 851)
    _settle(qapp)
    scroll = window.findChild(QScrollArea, "leftScroll")
    before = scroll.minimumSizeHint().width()
    stem = "_".join(["feature_annotation_file"] * 6)
    long_file = tmp_path / f"{stem}.tsv"
    long_file.write_text("# display only\n", encoding="utf-8")
    long_dir = tmp_path.joinpath("x" * 120)  # no break opportunity at all
    long_dir.mkdir()
    ann = window.selection.annotation
    ann.set_feature_file_entries([{"path": str(long_file)}])
    window.selection.sequence.set_path(str(long_dir / ("y" * 90 + ".fa")))
    window.selection.sequence.set_status(f"Verified: {stem}#LINE/L1", True)
    ann.set_status(f"Imported {stem}.tsv", True)
    window.selection.te.selected_label.setText("Selected: " + "Z" * 100)
    _settle(qapp)
    after = scroll.minimumSizeHint().width()
    assert after <= before + 4, (
        f"sidebar minimum grew from {before} to {after} px for long user text")
    _assert_nothing_clipped(window, "long user text")
    # the full text is still what the labels report (and what tests compare)
    assert f"{stem}.tsv" in ann.files_label.text()
    assert window.selection.te.selected_label.text() == "Selected: " + "Z" * 100
