"""Hand files and links to the desktop without leaking the frozen bundle's
library path into the launched programs.

D03 (2026-12-15, Rocky Linux 10.1, 0.2.2rc2 bundle): every About button
failed with ``Failed to execute child process "gio-launch-desktop"``.
Cause: the PyInstaller bootloader runs the app with
``LD_LIBRARY_PATH=<bundle>/_internal``; Qt opens files through
``xdg-open`` → ``exo-open``/``gio``, which inherited that variable and
loaded the bundle's GLib (built on Ubuntu, where the helper lives in
``/usr/lib/x86_64-linux-gnu/glib-2.0/``) instead of the host's
(``/usr/libexec/gio-launch-desktop`` on Rocky). The dynamic loader reads
``LD_LIBRARY_PATH`` once at process start, so restoring the caller's
value afterwards changes only what *child* processes see, never how the
running app resolves its own libraries.
"""

from __future__ import annotations

import os
import sys

_VAR = "LD_LIBRARY_PATH"
_ORIG = "LD_LIBRARY_PATH_ORIG"  # PyInstaller saves the caller's value here


def restore_system_library_path(environ=None, *, frozen=None,
                                platform=None) -> str:
    """Give child processes the library path the user launched us with.

    Only acts in a frozen Linux build. Returns what was done ("restored",
    "removed" or "unchanged") for diagnostics and tests.
    """
    env = os.environ if environ is None else environ
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    platform = sys.platform if platform is None else platform
    if not frozen or not platform.startswith("linux"):
        return "unchanged"
    if _ORIG in env:
        env[_VAR] = env[_ORIG]
        return "restored"
    if _VAR in env:
        del env[_VAR]
        return "removed"
    return "unchanged"


def open_external(target: str) -> bool:
    """Open a local file path or URL with the desktop's default handler."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    url = QUrl(target) if "://" in target else QUrl.fromLocalFile(target)
    return bool(QDesktopServices.openUrl(url))
