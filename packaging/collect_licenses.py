#!/usr/bin/env python
"""Generate THIRD-PARTY-NOTICES.txt for binary bundles.

Collects the license metadata and full license texts of every distribution
installed in the build environment (which is what PyInstaller freezes into
the bundle) so LGPL/BSD/MIT notice obligations are met in one file.

Usage (after `uv sync --extra gui`, before/after PyInstaller):
    python packaging/collect_licenses.py dist/TEscope/THIRD-PARTY-NOTICES.txt
"""

from __future__ import annotations

import re
import sys
from importlib.metadata import distributions
from pathlib import Path


class NoticeTextError(RuntimeError):
    """A licence text could not be reproduced exactly."""


def read_license_text(path: Path) -> str:
    """The licence file's text exactly as its package ships it.

    Decoded explicitly as UTF-8 (a UTF-8 byte-order mark is dropped; UTF-16
    with a BOM is accepted). rc4 used ``read_text(errors="replace")`` with
    the build machine's locale encoding: on the Windows runner (cp1252) the
    UTF-8 curly quotes of the CC0 text became mojibake plus seven U+FFFD
    (RC4-04). Undecodable bytes are an ERROR here, never replaced: legal
    text is not guessed or silently altered.
    """
    raw = Path(path).read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise NoticeTextError(
            f"{path}: licence text is not valid UTF-8 ({e}); refusing to "
            "guess its encoding — review this file manually") from None


# UTF-8 bytes shown through cp1252/latin-1 (e.g. "â€œ" for a curly quote)
_MOJIBAKE = re.compile(
    "[\u00c2-\u00f4][\u0080-\u00bf\u0152\u0153\u0160\u0161\u0178\u017d"
    "\u017e\u0192\u02c6\u02dc\u2013\u2014\u2018-\u201e\u2020-\u2022"
    "\u2026\u2030\u2039\u203a\u20ac\u2122\ufffd]+")


def notice_text_problems(text: str) -> list[str]:
    """Replacement characters or mojibake in generated notices."""
    problems = []
    n = text.count("\ufffd")
    if n:
        problems.append(f"{n} U+FFFD replacement character(s)")
    for m in _MOJIBAKE.finditer(text):
        run = m.group(0)
        try:
            run.replace("\ufffd", "\x9d").encode("cp1252", errors="strict")
            is_moj = True
        except UnicodeEncodeError:
            try:
                run.encode("latin-1")
                is_moj = True
            except UnicodeEncodeError:
                is_moj = False
        if is_moj:
            line = text.count("\n", 0, m.start()) + 1
            problems.append(f"line {line}: mojibake {run!r}")
    return problems

EXCLUDE = {
    # build/dev-only tools, not frozen into the application bundle
    "pyinstaller",
    "pyinstaller-hooks-contrib",
    "altgraph",
    "pytest",
    "pytest-cov",
    "coverage",
    "ruff",
    "pluggy",
    "iniconfig",
}

HEADER = """\
TEscope third-party notices
===========================

TEscope itself is distributed under the MIT License (see LICENSE).

This binary distribution bundles the following third-party Python
packages and shared libraries. PySide6/Shiboken6 (Qt for Python) are
used under the terms of the LGPL-3.0 license via dynamic linking; the
complete corresponding license texts are reproduced below. Reference
annotation data is NOT bundled — it is downloaded by each user directly
from its public source (see the documentation, "Reference data").

The PyInstaller bootloader embedded in the executable is licensed under
GPL 2.0 with the Bootloader Exception, which permits distributing the
bundled application under its own license.
"""


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("THIRD-PARTY-NOTICES.txt")
    parts = [HEADER]
    for d in sorted(distributions(), key=lambda d: d.metadata["Name"].lower()):
        name = d.metadata["Name"]
        if name.lower() in EXCLUDE or name.lower() == "tescope":
            continue
        lic = d.metadata.get("License-Expression") or d.metadata.get("License") or ""
        classifiers = [
            v for k, v in d.metadata.items() if k == "Classifier" and v.startswith("License")
        ]
        if classifiers and (not lic or len(lic) > 100):
            lic = "; ".join(c.split("::")[-1].strip() for c in classifiers)
        parts.append(f"\n{'=' * 72}\n{name} {d.version}  —  {lic.splitlines()[0] if lic else 'see text below'}\n{'=' * 72}\n")
        texts = []
        if d.files:
            for f in d.files:
                fname = f.name.lower()
                if "license" in fname or "copying" in fname or fname == "notice":
                    try:
                        texts.append(read_license_text(Path(d.locate_file(f))))
                    except OSError:
                        pass
        if texts:
            parts.append("\n\n".join(texts))
        elif lic and len(lic) > 100:
            parts.append(lic)
        else:
            parts.append(f"(license: {lic or 'see project metadata'})")
    text = "\n".join(parts)
    problems = notice_text_problems(text)
    if problems:
        raise NoticeTextError("generated notices are not exact:\n  "
                              + "\n  ".join(problems[:20]))
    out.parent.mkdir(parents=True, exist_ok=True)
    # UTF-8, no newline translation: TEscope's own text is LF on every OS
    # (rc4 wrote CRLF on Windows in text mode); each licence file keeps the
    # line ends it ships with (some Windows wheels ship CRLF licence files)
    out.write_text(text, encoding="utf-8", newline="\n")
    # re-read the written bytes: what ships must decode back to the same text
    if out.read_bytes().decode("utf-8") != text:
        raise NoticeTextError(f"{out}: written bytes do not round-trip")
    n = sum(1 for p in parts if p.startswith("\n" + "=" * 72))
    print(f"wrote {out} ({n} packages)")


if __name__ == "__main__":
    main()
