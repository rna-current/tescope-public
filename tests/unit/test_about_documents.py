"""D03 (2026-12-15): About resources must be readable without a desktop
helper or a file-type association.

Linux 0.2.2rc2 bundle: all four buttons failed (bundle LD_LIBRARY_PATH
leaked into xdg-open/gio). Windows 0.2.2rc2: How to cite reached the OS
app chooser for .cff (ENV-01). The buttons now open an in-app viewer
with the exact file text; the desktop hand-off is secondary.

Offscreen widget tests + environment unit tests. The packaged-app check
is the frozen-binary retest, not these.
"""

from __future__ import annotations

import os
import sys

import pytest

from tescope.gui.external import restore_system_library_path


class TestChildLibraryPath:
    def test_frozen_linux_restores_callers_value(self):
        env = {"LD_LIBRARY_PATH": "/b/_internal", "LD_LIBRARY_PATH_ORIG": "/opt/x"}
        assert restore_system_library_path(env, frozen=True,
                                           platform="linux") == "restored"
        assert env["LD_LIBRARY_PATH"] == "/opt/x"

    def test_frozen_linux_without_caller_value_drops_bundle_path(self):
        env = {"LD_LIBRARY_PATH": "/b/_internal", "PATH": "/usr/bin"}
        assert restore_system_library_path(env, frozen=True,
                                           platform="linux") == "removed"
        assert "LD_LIBRARY_PATH" not in env and env["PATH"] == "/usr/bin"

    @pytest.mark.parametrize("frozen,platform", [
        (False, "linux"), (True, "win32"), (True, "darwin")])
    def test_other_cases_untouched(self, frozen, platform):
        env = {"LD_LIBRARY_PATH": "/keep"}
        assert restore_system_library_path(env, frozen=frozen,
                                           platform=platform) == "unchanged"
        assert env == {"LD_LIBRARY_PATH": "/keep"}


pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QDesktopServices, QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture()
def no_desktop(monkeypatch):
    calls = []
    monkeypatch.setattr(QDesktopServices, "openUrl",
                        staticmethod(lambda url: calls.append(url) or True))
    return calls


def _docs(tmp_path):
    files = {
        "License (MIT)": tmp_path / "LICENSE.txt",
        "How to cite": tmp_path / "CITATION.cff",
        "Help": tmp_path / "OFFLINE_HELP.md",
        "Third-party notices": tmp_path / "THIRD-PARTY-NOTICES.txt",
    }
    for i, p in enumerate(files.values()):
        # trailing spaces, CRLF, non-ASCII: shown and copied unchanged
        p.write_bytes(f"doc {i}  \r\nline two — ünï\n\n".encode())
    return files


class TestAboutOpensDocumentsInApp:
    def test_each_button_shows_exact_text_without_desktop(
            self, qapp, tmp_path, monkeypatch, no_desktop):
        import tescope.gui.widgets.about_dialog as ad

        files = _docs(tmp_path)
        monkeypatch.setattr(ad, "_local_resources", lambda: files)
        dlg = ad.AboutDialog()
        opened = []
        orig = ad.AboutDialog.show_document
        monkeypatch.setattr(ad.AboutDialog, "show_document",
                            lambda self, t, p: opened.append(orig(self, t, p)))
        for label in files:
            btn = next(b for b in dlg.findChildren(QPushButton)
                       if b.text() == label)
            btn.click()
        assert [v.path for v in opened] == list(files.values())
        for viewer, path in zip(opened, files.values()):
            raw = path.read_bytes().decode("utf-8")
            # QPlainTextEdit normalises line breaks to \n only
            assert viewer.text.toPlainText() == raw.replace("\r\n", "\n")
            assert viewer.text.isReadOnly()
            viewer.close()
        assert no_desktop == [], "no desktop hand-off unless asked for"
        dlg.close()

    def test_copy_all_copies_the_document(self, qapp, tmp_path, no_desktop):
        from tescope.gui.widgets.about_dialog import DocumentViewer

        p = tmp_path / "CITATION.cff"
        p.write_text("cff-version: 1.2.0\ntitle: TEscope\n", encoding="utf-8")
        v = DocumentViewer("How to cite", p)
        v.copy_all()
        got = QGuiApplication.clipboard().text()
        if sys.platform == "win32":
            # Windows clipboard text uses CRLF line ends (Qt converts on
            # the way in); only that conversion is tolerated
            got = got.replace("\r\n", "\n")
        assert got == p.read_text(encoding="utf-8")
        v.close()

    def test_default_app_is_optional_and_failure_is_explained(
            self, qapp, tmp_path, monkeypatch):
        from PySide6.QtWidgets import QMessageBox

        from tescope.gui.widgets.about_dialog import DocumentViewer

        p = tmp_path / "CITATION.cff"
        p.write_text("x\n", encoding="utf-8")
        monkeypatch.setattr(QDesktopServices, "openUrl",
                            staticmethod(lambda url: False))
        shown = []
        monkeypatch.setattr(QMessageBox, "information",
                            lambda *a, **k: shown.append(a[2]) or QMessageBox.Ok)
        v = DocumentViewer("How to cite", p)
        v.open_external()
        assert shown and "Copy all" in shown[0]
        v.close()

    def test_packaged_resources_are_byte_exact_in_viewer(self, qapp, no_desktop):
        from tescope.gui.widgets.about_dialog import (
            DocumentViewer,
            _local_resources,
        )

        res = _local_resources()
        for label in ("License (MIT)", "How to cite", "Help"):
            assert label in res, label
            v = DocumentViewer(label, res[label])
            raw = res[label].read_bytes().decode("utf-8")
            assert v.text.toPlainText() == raw.replace("\r\n", "\n")
            v.close()
