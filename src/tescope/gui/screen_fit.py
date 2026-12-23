"""Keep top-level windows inside the available screen (RC5-02,
RC5-LINUX-UI-01, RC5-LINUX-UI-02).

rc5 opened the main window at a fixed 1280x820 logical px and never looked
at the screen: at 150 % scaling a 1920x1080 display offers about
1280x690 logical px (taskbar excluded), so the restored window was taller
than the screen (Windows, Linux) and, with the old single-row controls,
also wider. Dialogs were placed by the window manager relative to their
parent and could open with the title bar or the buttons off screen.

These helpers size a window to ``min(preferred, available)`` (never below
its own minimum), place it fully inside the available geometry of the
screen it is on, and repeat that when the window moves to another screen
or that screen's available geometry changes (resolution, scaling or
taskbar change). Maximized and full-screen windows are left to the
window manager.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, QTimer
from PySide6.QtGui import QGuiApplication

# frame (title bar + borders) allowance before the native frame exists
_FRAME = QSize(16, 40)


def available_rect(widget) -> QRect:
    scr = None
    try:
        scr = widget.screen()
    except Exception:  # noqa: BLE001 - not yet on a screen
        scr = None
    scr = scr or QGuiApplication.primaryScreen()
    if scr is None:
        return QRect(0, 0, 1280, 720)
    avail = scr.availableGeometry()
    dpr = float(scr.devicePixelRatio())
    if QGuiApplication.platformName() == "xcb":
        avail = _without_undeclared_panels(scr, avail, dpr)
    if dpr != int(dpr):
        # fractional scaling (125 %, 150 %): Qt rounds the available area,
        # the native frame margins and window positions to whole logical
        # pixels; together they let a re-fitted frame overshoot the work
        # area by 1-2 device px (X11, 150 %, after a screen-size change).
        # rc7 Windows DWM still measured a one-device-pixel overshoot.
        # Reserve two logical pixels for independently rounded work-area,
        # position and decoration bounds. Native Windows acceptance is required.
        avail = avail.adjusted(2, 2, -2, -2)
    return avail


def _without_undeclared_panels(scr, avail: QRect, dpr: float) -> QRect:
    """X11: remove full-length edge panels that declare no strut (Linux
    W03: Xfce top panel over the title bar). See ``x11_panels``."""
    from . import x11_panels

    docks = x11_panels.dock_rects()
    if not docks:
        return avail
    geo = scr.geometry()
    origin = (geo.x(), geo.y())
    logical = [x11_panels.native_to_logical(d, origin, dpr) for d in docks]
    left, top, right, bottom = x11_panels.panel_insets(
        (geo.x(), geo.y(), geo.width(), geo.height()),
        (avail.x(), avail.y(), avail.width(), avail.height()),
        logical,
    )
    if not (left or top or right or bottom):
        return avail
    return avail.adjusted(left, top, -right, -bottom)


def _frame_extra(widget) -> QSize:
    fg, g = widget.frameGeometry(), widget.geometry()
    extra = QSize(fg.width() - g.width(), fg.height() - g.height())
    if extra.width() <= 0 and extra.height() <= 0:
        return QSize(_FRAME)
    return extra


def fitted_size(widget, preferred: QSize) -> QSize:
    """``preferred`` limited to the available screen (client area)."""
    avail = available_rect(widget).size() - _frame_extra(widget)
    size = preferred.boundedTo(avail)
    return size.expandedTo(widget.minimumSizeHint().boundedTo(avail))


def bound_size(widget) -> None:
    """Shrink a non-maximized window that is larger than its screen's
    available area (never below its own minimum)."""
    if widget.isMaximized() or widget.isFullScreen():
        return
    avail = available_rect(widget)
    size = widget.size().boundedTo(avail.size() - _frame_extra(widget))
    size = size.expandedTo(widget.minimumSize())
    if size != widget.size():
        widget.resize(size)


def place_inside(widget) -> None:
    """Move/shrink a non-maximized window so its frame lies on screen."""
    if widget.isMaximized() or widget.isFullScreen():
        return
    bound_size(widget)
    avail = available_rect(widget)
    extra = _frame_extra(widget)
    size = widget.size()
    fg = widget.frameGeometry()
    w = min(fg.width(), avail.width()) if fg.width() > 0 else size.width() + extra.width()
    h = min(fg.height(), avail.height()) if fg.height() > 0 else size.height() + extra.height()
    x = min(max(fg.x(), avail.left()), avail.right() + 1 - w)
    y = min(max(fg.y(), avail.top()), avail.bottom() + 1 - h)
    if QPoint(x, y) != fg.topLeft():
        widget.move(x, y)


def center_on_available(widget, size: QSize | None = None) -> None:
    avail = available_rect(widget)
    size = size or widget.size()
    extra = _frame_extra(widget)
    x = avail.x() + max(0, (avail.width() - size.width() - extra.width()) // 2)
    y = avail.y() + max(0, (avail.height() - size.height() - extra.height()) // 2)
    widget.move(x, y)


def fit_on_first_show(widget) -> None:
    """Call from a top-level dialog's ``showEvent``: the first show limits
    the dialog to the available screen and centres it there (a fixed
    initial size and window-manager placement let the How to cite /
    License / notices viewer and the Locus Inspector open taller than a
    1366x768 screen at 125 % or under an edge panel); every show keeps it
    inside, and a ``ScreenTracker`` re-fits it on screen changes."""
    tracker = getattr(widget, "_screen_fit_tracker", None)
    if tracker is None:
        if not (widget.isMaximized() or widget.isFullScreen()):
            size = fitted_size(widget, widget.size())
            widget.resize(size)
            center_on_available(widget, size)
        tracker = ScreenTracker(widget)
        widget._screen_fit_tracker = tracker
    place_inside(widget)
    # again once the window manager has added the real frame
    tracker.place_later(150)


class ScreenTracker(QObject):
    """Re-fit ``widget`` when it changes screen or its screen changes.

    Moving to another screen (e.g. dragging to a smaller or differently
    scaled monitor) only shrinks a window that no longer fits; its position
    is left to the user, who may be dragging it. A change of the screen's
    own available area (resolution, scaling, taskbar) also moves the
    window back inside.

    The tracker is a child of the widget: its signal connections and
    queued re-fits end with the widget (a re-fit must never run on a
    window that has already been destroyed). It reaches the widget through
    Qt's parent link only: a Python reference back to the widget would
    form a widget <-> tracker cycle, so a closed dialog would be freed by
    the cycle collector, possibly on an analysis worker thread, which
    destroys Qt widgets outside the GUI thread (CI crash, rc6 build)."""

    def __init__(self, widget):
        super().__init__(widget)
        self._screen = None
        widget.installEventFilter(self)
        handle = widget.windowHandle()
        if handle is not None:
            handle.screenChanged.connect(self._on_screen)
            self._on_screen(handle.screen(), refit=False)

    def eventFilter(self, watched, event):  # noqa: N802 - Qt override
        # Restoring can reintroduce pre-fit native geometry. Recheck once
        # decorations settle, but never intercept ordinary move events.
        if event.type() == QEvent.WindowStateChange:
            self.place_later(150)
        return super().eventFilter(watched, event)

    def _on_screen(self, screen, refit: bool = True) -> None:
        if self._screen is not None:
            try:
                self._screen.availableGeometryChanged.disconnect(self._refit)
            except (RuntimeError, TypeError):
                pass
        self._screen = screen
        if screen is not None:
            screen.availableGeometryChanged.connect(self._refit)
        if refit:  # after the geometry change that moved it has finished
            QTimer.singleShot(0, self, self._bound)

    def _widget(self):
        return self.parent()

    def _bound(self) -> None:
        w = self._widget()
        if w is not None:
            bound_size(w)

    def _refit(self, *_):
        QTimer.singleShot(0, self, self._place)

    def _place(self) -> None:
        w = self._widget()
        if w is not None:
            place_inside(w)

    def place_later(self, msec: int) -> None:
        """Re-place once the window manager has added the real frame."""
        QTimer.singleShot(msec, self, self._place_if_visible)

    def _place_if_visible(self) -> None:
        w = self._widget()
        if w is not None and w.isVisible():
            place_inside(w)
