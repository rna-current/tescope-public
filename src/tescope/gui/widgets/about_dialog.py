"""Compact About dialog: modest top logo, full-width text, and
resource buttons that are shown ONLY when their destination resolves
(no nonfunctional links, no developer-machine paths displayed).

Resource resolution is layered so installed builds keep working
offline: packaged resources (``tescope.resources`` — license,
citation, offline help; present in wheels AND in frozen bundles via
the PyInstaller ``datas`` entry) → files shipped next to the frozen
executable (THIRD-PARTY-NOTICES.txt) → source-checkout extras
(docs/).

Each button opens the document INSIDE the app (read-only, exact file
text, Copy all). Handing the file to the desktop is a secondary action:
on Linux the frozen 0.2.2rc2 build could not launch the desktop helper
(D03), and on Windows a ``.cff`` file has no default application, so the
citation was unreadable without an association (ENV-01, 2026-12-15).
"""

from __future__ import annotations

import sys
from importlib import resources as importlib_resources
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from tescope import __version__

from ..theme.icons import branding_logo_pixmap

REPO_URL = "https://github.com/rna-current/tescope-public"  # pyproject [project.urls]


def _packaged(name: str) -> Path | None:
    """A packaged tescope.resources file as a real filesystem path
    (wheel installs and PyInstaller onedir bundles ship real files)."""
    try:
        p = importlib_resources.files("tescope.resources") / name
        with importlib_resources.as_file(p) as real:
            if real.exists():
                return Path(real)
    except Exception:
        pass
    froot = _frozen_root()
    if froot is not None:  # frozen fallback: datas land under _MEIPASS
        cand = froot / "tescope/resources" / name
        if cand.exists():
            return cand
    return None


def _source_root() -> Path | None:
    """Repo root when running from a source checkout; None when frozen
    or installed without the repository files."""
    root = Path(__file__).resolve().parents[4]
    return root if (root / "pyproject.toml").exists() else None


def _frozen_root() -> Path | None:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return None


def _local_resources() -> dict[str, Path]:
    """Resource label -> existing file, resolved in layers (packaged →
    frozen-bundle extras → source checkout). Only existing entries are
    returned, so no button is ever a dead end."""
    out: dict[str, Path] = {}
    for label, name in (("License (MIT)", "LICENSE.txt"),
                        ("How to cite", "CITATION.cff"),
                        ("Help", "OFFLINE_HELP.md")):
        p = _packaged(name)
        if p is not None:
            out[label] = p
    froot = _frozen_root()
    if froot is not None:
        for cand in (froot / "THIRD-PARTY-NOTICES.txt",
                     froot.parent / "THIRD-PARTY-NOTICES.txt"):
            if cand.exists():
                out["Third-party notices"] = cand
                break
    root = _source_root()
    if root is not None:
        if (root / "docs/index.md").exists():
            out["Documentation"] = root / "docs/index.md"
        if (root / "packaging/dist/TEscope/THIRD-PARTY-NOTICES.txt").exists() \
                and "Third-party notices" not in out:
            out["Third-party notices"] = (
                root / "packaging/dist/TEscope/THIRD-PARTY-NOTICES.txt")
    return out


def read_document(path: Path) -> str:
    """The file's text exactly as shipped (UTF-8; undecodable bytes, which
    the bundled documents do not contain, are shown as U+FFFD)."""
    return Path(path).read_bytes().decode("utf-8", errors="replace")


class DocumentViewer(QDialog):
    """Read-only viewer for one bundled document: exact text, Copy all,
    and an optional hand-off to the system's default application."""

    def __init__(self, title: str, path: Path, parent=None):
        super().__init__(parent)
        self.path = Path(path)
        self.setWindowTitle(f"{title} — TEscope")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 10)
        where = QLabel(f"File: {self.path.name}")
        where.setObjectName("hintLabel")
        where.setToolTip(str(self.path))
        lay.addWidget(where)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        try:
            content = read_document(self.path)
        except OSError as e:
            content = f"Cannot read {self.path}: {e}"
        # Copy all hands over THIS string, not the widget's re-serialised
        # text (QPlainTextEdit.toPlainText normalises line ends)
        self._content = content
        self.text.setPlainText(content)
        lay.addWidget(self.text, 1)
        row = QHBoxLayout()
        self.copy_btn = QPushButton("Copy all")
        self.copy_btn.setAutoDefault(False)
        self.copy_btn.clicked.connect(self.copy_all)
        row.addWidget(self.copy_btn)
        self.external_btn = QPushButton("Open in default app")
        self.external_btn.setAutoDefault(False)
        self.external_btn.setToolTip(
            "Hand the file to the application your system associates with "
            "it (optional; the text above is the complete document)")
        self.external_btn.clicked.connect(self.open_external)
        row.addWidget(self.external_btn)
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)
        self.resize(760, 560)

    def showEvent(self, event):  # noqa: N802 - Qt override
        super().showEvent(event)
        from ..screen_fit import fit_on_first_show

        fit_on_first_show(self)

    def copy_all(self) -> None:
        QGuiApplication.clipboard().setText(self._content)
        self.copy_btn.setText("Copied")

    def open_external(self) -> None:
        from ..external import open_external

        if not open_external(str(self.path)):
            QMessageBox.information(
                self, "No default application",
                "The system did not open this file. Its complete text is "
                "shown in this window; use Copy all to copy it.")


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About TEscope")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 12)
        layout.setSpacing(10)

        logo = branding_logo_pixmap()
        if not logo.isNull():
            label = QLabel()
            pm = logo.scaledToWidth(230, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(1.0)
            label.setPixmap(pm)
            label.setAlignment(Qt.AlignHCenter)
            layout.addWidget(label)

        text = QLabel(
            f"<b>TEscope {__version__}</b> — fragment-aware visualization "
            "of genomic signals on transposable element consensus "
            "coordinates.<br><br>"
            "Developer: Hongseok Ha<br>"
            "License: MIT &nbsp;·&nbsp; "
            f'Repository: <a href="{REPO_URL}">github.com/rna-current/'
            "tescope-public</a><br><br>"
            "Your data stay on this machine; network access is used only "
            "to download public reference annotation and — when you "
            "request them — public Dfam consensus features/sequences."
        )
        text.setWordWrap(True)
        text.setOpenExternalLinks(True)
        text.setTextInteractionFlags(Qt.TextBrowserInteraction)
        layout.addWidget(text)

        resources = _local_resources()
        if resources:
            # two per row: four buttons in one 430-px row clipped the
            # longest label ("Third-party notices") on Windows
            grid = QGridLayout()
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(6)
            for i, (label, path) in enumerate(resources.items()):
                btn = QPushButton(label)
                btn.setAutoDefault(False)
                btn.setMinimumWidth(
                    btn.fontMetrics().horizontalAdvance(label) + 36)
                btn.clicked.connect(
                    lambda _=False, t=label, p=path: self.show_document(t, p))
                grid.addWidget(btn, i // 2, i % 2)
            layout.addLayout(grid)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
        self.setMinimumWidth(430)
        self.adjustSize()
        self.setFixedSize(self.sizeHint().expandedTo(self.minimumSize()))

    def show_document(self, title: str, path: Path) -> DocumentViewer:
        viewer = DocumentViewer(title, path, self)
        viewer.open()  # window-modal over About; About stays usable after
        return viewer
