"""RC4-04: third-party notices text and Copy all fidelity.

(a) The rc4 Windows bundle's THIRD-PARTY-NOTICES.txt had the CC0 text's
UTF-8 curly quotes turned into mojibake plus seven U+FFFD: the generator
read licence files with the build machine's locale encoding (cp1252 on the
Windows runner) and errors="replace". It now decodes UTF-8 explicitly,
refuses undecodable licence text instead of altering it, rejects
replacement characters / mojibake in its output, writes UTF-8 without
newline translation, and reproduces each licence file's own line ends.

(b) Copy all: the Windows tester's pasted text had those seven U+FFFD as
spaces. Copy all hands Qt the document text itself (U+FFFD included); the
stage that turned them into spaces is outside this test (Windows
clipboard/editor; unverified on this host).
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "packaging" / "collect_licenses.py"
# CC0 1.0 sentence as shipped (UTF-8 curly quotes), e.g. by a dependency
CC0 = ("Certain owners wish to permanently relinquish those rights to a "
       "Work for the purpose of contributing to a commons of creative, "
       "cultural and scientific works (“Commons”) that the public "
       "can reliably and without fear of later claims of infringement build "
       "upon, modify, incorporate in other works, reuse and redistribute as "
       "freely as possible in any form whatsoever and for any purposes, "
       "including without limitation commercial purposes.\n")


def _mod():
    spec = importlib.util.spec_from_file_location("collect_licenses", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_licence_text_is_decoded_as_utf8_regardless_of_locale(tmp_path):
    m = _mod()
    p = tmp_path / "LICENSE"
    p.write_bytes(CC0.encode("utf-8"))
    assert m.read_license_text(p) == CC0
    p.write_bytes(b"\xef\xbb\xbf" + CC0.encode("utf-8"))  # BOM dropped
    assert m.read_license_text(p) == CC0
    p.write_bytes(CC0.encode("utf-16"))
    assert m.read_license_text(p) == CC0


def test_undecodable_licence_text_is_refused_not_replaced(tmp_path):
    m = _mod()
    p = tmp_path / "LICENSE"
    p.write_bytes("café “x”".encode("cp1252"))
    with pytest.raises(m.NoticeTextError, match="not valid UTF-8"):
        m.read_license_text(p)


def test_rc4_windows_damage_is_detected():
    m = _mod()
    # exactly what rc4's generator produced on the cp1252 Windows runner
    damaged = CC0.encode("utf-8").decode("cp1252", errors="replace")
    assert damaged.count("�") == 1 and "â€œ" in damaged
    problems = m.notice_text_problems(damaged)
    assert any("U+FFFD" in p for p in problems)
    assert any("mojibake" in p for p in problems)
    assert m.notice_text_problems(CC0) == []
    # legitimate non-ASCII text is not flagged
    assert m.notice_text_problems("Copyright © 2024 Jörg Müller, "
                                  "François — “quoted”") == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX locale override")
def test_generated_notices_are_identical_under_a_non_utf8_locale(tmp_path):
    """Root cause check: rc4's generator depended on the locale encoding."""
    env = {**os.environ, "PYTHONUTF8": "1"}
    subprocess.run([sys.executable, str(SCRIPT), str(tmp_path / "utf8.txt")],
                   check=True, env=env, capture_output=True)
    env = {**os.environ, "LC_ALL": "C", "LANG": "C", "PYTHONUTF8": "0",
           "PYTHONCOERCECLOCALE": "0"}
    subprocess.run([sys.executable, str(SCRIPT), str(tmp_path / "c.txt")],
                   check=True, env=env, capture_output=True)
    a = (tmp_path / "utf8.txt").read_bytes()
    assert a == (tmp_path / "c.txt").read_bytes()
    text = a.decode("utf-8")
    assert _mod().notice_text_problems(text) == []


@pytest.fixture(scope="module")
def qapp():
    # Qt only for the Copy all test: the generator tests above must also
    # run in CI jobs without PySide6 (a module-level importorskip skipped
    # them all, CI 49803960832)
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_copy_all_hands_over_the_exact_document_text(qapp, tmp_path, newline):
    from PySide6.QtGui import QGuiApplication

    from tescope.gui.widgets.about_dialog import DocumentViewer

    body = newline.join([
        "CC0: (“Commons”) — © café",
        "replacement � kept, no-break space, tab\tend",
        "Korean 한글, arrow →", ""])
    p = tmp_path / "NOTICES.txt"
    p.write_bytes(body.encode("utf-8"))
    v = DocumentViewer("Third-party notices", p)
    v.copy_all()
    got, want = QGuiApplication.clipboard().text(), body
    if sys.platform == "win32":
        # Windows clipboard text uses CRLF line ends (Qt converts lone LF
        # on the way in); only line-end conversion is tolerated
        got, want = got.replace("\r\n", "\n"), want.replace("\r\n", "\n")
    assert got == want
    v.close()


def test_licence_line_ends_are_kept_and_output_is_not_translated(tmp_path):
    m = _mod()
    p = tmp_path / "LICENSE"
    p.write_bytes(CC0.replace("\n", "\r\n").encode("utf-8"))  # as some wheels ship
    assert m.read_license_text(p) == CC0.replace("\n", "\r\n")
