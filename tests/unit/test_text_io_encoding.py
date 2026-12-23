"""Every text-mode file read or write in the package and its tests names its
encoding (XVAL Windows run, 2026-12-22).

Without ``encoding=`` Python uses the locale encoding. That is UTF-8 on
Linux and macOS, so the omission never shows there, but CP949 on a Korean
Windows host: four tests failed reading UTF-8 SVG, PyInstaller-spec and
workflow files. This static check runs on every OS, so a new omission is
caught on Linux CI too.

Checked calls: ``<x>.read_text()``, ``<x>.write_text()``, builtin
``open()`` in text mode, ``gzip.open()`` in text mode and
``subprocess.run/check_output/Popen(text=True)``.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCANNED = ("src", "tests")


def text_io_without_encoding(tree: ast.AST) -> list[tuple[int, str]]:
    found = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call) or any(k.arg == "encoding" for k in n.keywords):
            continue
        f = n.func
        kw = {k.arg: k.value for k in n.keywords}
        if isinstance(f, ast.Attribute) and f.attr in ("read_text", "write_text"):
            found.append((n.lineno, f.attr))
        elif isinstance(f, ast.Name) and f.id == "open":
            mode = n.args[1] if len(n.args) > 1 else kw.get("mode")
            if not (isinstance(mode, ast.Constant) and "b" in str(mode.value)):
                found.append((n.lineno, "open"))
        elif (isinstance(f, ast.Attribute) and f.attr == "open"
              and isinstance(f.value, ast.Name) and f.value.id == "gzip"):
            mode = n.args[1] if len(n.args) > 1 else kw.get("mode")
            if isinstance(mode, ast.Constant) and "t" in str(mode.value):
                found.append((n.lineno, "gzip.open"))
        elif (isinstance(f, ast.Attribute) and f.attr in ("run", "check_output", "Popen")
              and any(isinstance(kw.get(k), ast.Constant) and kw[k].value is True
                      for k in ("text", "universal_newlines"))):
            found.append((n.lineno, f"subprocess.{f.attr}(text=True)"))
    return found


def test_scanner_flags_each_kind_of_omission():
    planted = (
        "p.read_text()\n"
        "p.write_text('x')\n"
        "open(p)\n"
        "open(p, 'w')\n"
        "gzip.open(p, 'wt')\n"
        "subprocess.run(['x'], text=True)\n"
        # compliant or binary: not flagged
        "p.read_text(encoding='utf-8')\n"
        "open(p, 'rb')\n"
        "gzip.open(p, 'rb')\n"
        "subprocess.run(['x'], text=True, encoding='utf-8')\n"
        "pyBigWig.open(p)\n"
    )
    assert [line for line, _ in text_io_without_encoding(ast.parse(planted))] == [
        1, 2, 3, 4, 5, 6]


def test_package_and_tests_name_the_encoding_of_text_io():
    problems = []
    for top in SCANNED:
        for p in sorted((ROOT / top).rglob("*.py")):
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
            problems += [f"{p.relative_to(ROOT).as_posix()}:{line} {what}"
                         for line, what in text_io_without_encoding(tree)]
    assert not problems, "text I/O without encoding=:\n" + "\n".join(problems)
