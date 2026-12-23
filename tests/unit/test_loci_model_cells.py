"""PERF-01: the Loci table model reads one cell from its column.

``LocusTableModel.data`` used ``self._df.iloc[row][key]``, which builds a
whole mixed-dtype row for every cell. A theme switch re-polishes the
table and requests ~10^5 cells, so the window froze for ~16 s after a
run (measured offscreen on Linux; the same code was in the candidates
tested on Windows and macOS). The model now reads ``Series.iat`` from a
cached column. XVAL G03 (2026-12-22): ``data`` also returns None for
roles it never answers before any lookup, and memoizes each cell's
display text (2.8 x 10^5 calls per theme switch with the Loci tab open).
These tests pin that every role returns exactly what the released
row-based implementation returned (value and type), cold and memoized,
so the changes are display- and sort-neutral.
"""

from __future__ import annotations

import os

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from tescope.gui.widgets.loci import LocusTableModel, _sort_key  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _table() -> pd.DataFrame:
    """Same column kinds as a real locus table (str, category, int, bool,
    float with missing evidence)."""
    n = 7
    return pd.DataFrame({
        "locus_id": [f"chr1:{i * 100}-{i * 100 + 90}(+)" for i in range(n)],
        "completeness": pd.Categorical(
            ["full_length", "five_prime_truncated", "internal_fragment",
             "full_length", "three_prime_truncated", "full_length",
             "five_prime_truncated"]),
        "consensus_coverage": [0.5, 1.0, 0.25, np.nan, 0.125, 0.75, 0.0],
        "genome_length": np.array([90, 6000, 512, 77, 1500, 6001, 3], dtype="int64"),
        "rm_id": np.array([11, 12, 13, 14, 15, 16, 17], dtype="int64"),
        "rm_id_fragments": np.array([1, 1, 2, 2, 1, 1, 3], dtype="int64"),
        "full_length": [True, False, True, False, False, True, False],
        "mean_signal": [1.5, np.nan, 3.25, 0.0, 12345.678, 1e-6, -2.0],
        "obs_bins_signal": np.array([0, 4, 60, 1, 9, 60, 2], dtype="int64"),
        "peaks_demo": np.array([0, 1, 2, 0, 3, 0, 1], dtype="int64"),
        "est_total": [np.nan, 2.5, 0.0, 1.0, np.nan, 3.0, 4.75],
        "strand": ["+", "-", "+", "+", "-", "+", "-"],
    }, index=pd.RangeIndex(10, 10 + n))


def _row_lookup(model: LocusTableModel, row: int, col: int, role):
    """Reference: ``LocusTableModel.data`` as released (230d3eb, before
    PERF-01 and the G03 role/display-cache change), copied verbatim apart
    from ``self`` -> ``model``. Independent of the code under test."""
    key = model._cols[col][0]
    val = model._df.iloc[row][key]
    if role == Qt.UserRole:  # raw value for numeric sorting
        return _sort_key(val)
    if role == Qt.DisplayRole:
        if isinstance(val, float):
            if np.isnan(val):
                return "unavailable"
            if key == "consensus_coverage":
                return f"{val:.1%}"
            return f"{val:.4g}"
        return str(val)
    if role == Qt.ToolTipRole and isinstance(val, float) and np.isnan(val):
        return ("No evidence for this locus in this column "
                "(missing/unsupported — NOT an observed zero).")
    return None


#: every role a view or its delegate asks for, plus the three with data
ALL_ROLES = {
    "display": Qt.DisplayRole, "sort": Qt.UserRole, "tooltip": Qt.ToolTipRole,
    "decoration": Qt.DecorationRole, "edit": Qt.EditRole,
    "statustip": Qt.StatusTipRole, "whatsthis": Qt.WhatsThisRole,
    "sizehint": Qt.SizeHintRole, "font": Qt.FontRole,
    "alignment": Qt.TextAlignmentRole, "background": Qt.BackgroundRole,
    "foreground": Qt.ForegroundRole, "checkstate": Qt.CheckStateRole,
    "accessibletext": Qt.AccessibleTextRole,
    "accessibledescription": Qt.AccessibleDescriptionRole,
    "userrole1": Qt.UserRole + 1,
}


@pytest.mark.parametrize("role", list(ALL_ROLES.values()), ids=list(ALL_ROLES))
def test_every_cell_matches_the_row_lookup(qapp, role):
    model = LocusTableModel(_table(), {"units": "TPM"})
    assert model.columnCount() == 10
    for _pass in ("cold", "memoized"):  # display text is cached on first read
        for r in range(model.rowCount()):
            for c in range(model.columnCount()):
                got = model.data(model.index(r, c), role)
                want = _row_lookup(model, r, c, role)
                assert type(got) is type(want), (_pass, r, model._cols[c][0])
                assert got == want or (got != got and want != want), \
                    (_pass, r, model._cols[c][0], got, want)


def test_invalid_index_is_none_for_every_role(qapp):
    from PySide6.QtCore import QModelIndex

    model = LocusTableModel(_table())
    for role in ALL_ROLES.values():
        assert model.data(QModelIndex(), role) is None


def test_raw_cell_values_keep_their_types(qapp):
    model = LocusTableModel(_table())
    for r in range(model.rowCount()):
        for key, _ in model._cols:
            old = model._df.iloc[r][key]
            new = model._column[key].iat[r]
            assert type(old) is type(new), key
            assert old == new or (old != old and new != new), key


def test_missing_evidence_is_still_unavailable_not_zero(qapp):
    model = LocusTableModel(_table())
    col = [k for k, _ in model._cols].index("mean_signal")
    assert model.data(model.index(1, col)) == "unavailable"
    assert "NOT an observed zero" in model.data(model.index(1, col), Qt.ToolTipRole)
    assert model.locus_id_at(2) == "chr1:200-290(+)"
    assert model.row_of_locus("chr1:200-290(+)") == 2
