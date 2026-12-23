"""X11 only: keep windows clear of edge panels that reserve no space.

Window managers report the usable desktop area (``_NET_WORKAREA``, Qt's
``QScreen.availableGeometry()``) by subtracting the struts that panels
declare (``_NET_WM_STRUT``/``_NET_WM_STRUT_PARTIAL``). A panel can sit on
a screen edge without declaring one: on the Xfce/KasmVNC desktop used for
the rc7 Linux check, the 26 px top panel (``xfce4-panel``, position
locked at the top, full length) published no strut, so the work area was
the whole screen and TEscope placed its window with the title bar under
the panel (W03).

``available_rect`` in ``screen_fit`` asks this module for the dock windows
on the X server and removes, from the available area, every full-length
edge panel that the window manager's area still covers. Panels that do
reserve space, small docks/launchers (less than half the edge long, often
auto-hidden) and other platforms (Windows, macOS, Wayland) are left
alone. Any error while asking the X server gives no adjustment, which is
the previous behaviour.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import time

Rect = tuple[int, int, int, int]  # x, y, width, height

# a panel must cover at least this fraction of the screen edge it sits on
MIN_EDGE_SPAN = 0.5
# and be thinner than this fraction of the other dimension
MAX_THICKNESS = 0.25
_EDGE_SLACK = 2  # px; a panel may sit a pixel or two off the edge
_CACHE_SECONDS = 1.0


def panel_insets(screen: Rect, avail: Rect, docks: list[Rect]) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) to remove from ``avail`` so it no longer
    overlaps an edge panel of ``screen``. All rectangles in one coordinate
    system (logical px)."""
    sx, sy, sw, sh = screen
    ax, ay, aw, ah = avail
    left = top = right = bottom = 0
    for dx, dy, dw, dh in docks:
        # clip to this screen
        x0, y0 = max(dx, sx), max(dy, sy)
        x1, y1 = min(dx + dw, sx + sw), min(dy + dh, sy + sh)
        if x1 <= x0 or y1 <= y0:
            continue
        # already outside the window manager's available area
        if min(x1, ax + aw) <= max(x0, ax) or min(y1, ay + ah) <= max(y0, ay):
            continue
        w, h = x1 - x0, y1 - y0
        horizontal = w >= MIN_EDGE_SPAN * sw and h <= MAX_THICKNESS * sh
        vertical = h >= MIN_EDGE_SPAN * sh and w <= MAX_THICKNESS * sw
        if horizontal and y0 <= sy + _EDGE_SLACK:
            top = max(top, y1 - ay)
        elif horizontal and y1 >= sy + sh - _EDGE_SLACK:
            bottom = max(bottom, ay + ah - y0)
        elif vertical and x0 <= sx + _EDGE_SLACK:
            left = max(left, x1 - ax)
        elif vertical and x1 >= sx + sw - _EDGE_SLACK:
            right = max(right, ax + aw - x0)
    return max(0, left), max(0, top), max(0, right), max(0, bottom)


def native_to_logical(rect: Rect, origin: tuple[int, int], dpr: float) -> Rect:
    """Device px -> Qt logical px for a screen whose native and logical
    top-left is ``origin`` (Qt keeps screen origins unscaled), rounding
    outwards so a panel is never under-estimated."""
    import math

    ox, oy = origin
    x, y, w, h = rect
    lx0 = ox + math.floor((x - ox) / dpr)
    ly0 = oy + math.floor((y - oy) / dpr)
    lx1 = ox + math.ceil((x + w - ox) / dpr)
    ly1 = oy + math.ceil((y + h - oy) / dpr)
    return lx0, ly0, lx1 - lx0, ly1 - ly0


# -- X server query (ctypes, libxcb) ------------------------------------------

_cache: tuple[float, list[Rect]] | None = None


def dock_rects() -> list[Rect]:
    """Viewable ``_NET_WM_WINDOW_TYPE_DOCK`` windows, root coordinates in
    device px. Cached briefly (placement asks several times per show)."""
    global _cache
    now = time.monotonic()
    if _cache is not None and now - _cache[0] < _CACHE_SECONDS:
        return _cache[1]
    try:
        rects = _query_docks()
    except Exception:  # noqa: BLE001 - never let a probe break the GUI
        rects = []
    _cache = (now, rects)
    return rects


class _Cookie(ctypes.Structure):
    _fields_ = [("sequence", ctypes.c_uint)]


class _AtomReply(ctypes.Structure):
    _fields_ = [("response_type", ctypes.c_uint8), ("pad0", ctypes.c_uint8),
                ("sequence", ctypes.c_uint16), ("length", ctypes.c_uint32),
                ("atom", ctypes.c_uint32)]


class _AttrReply(ctypes.Structure):
    _fields_ = [("response_type", ctypes.c_uint8), ("backing_store", ctypes.c_uint8),
                ("sequence", ctypes.c_uint16), ("length", ctypes.c_uint32),
                ("visual", ctypes.c_uint32), ("klass", ctypes.c_uint16),
                ("bit_gravity", ctypes.c_uint8), ("win_gravity", ctypes.c_uint8),
                ("backing_planes", ctypes.c_uint32), ("backing_pixel", ctypes.c_uint32),
                ("save_under", ctypes.c_uint8), ("map_is_installed", ctypes.c_uint8),
                ("map_state", ctypes.c_uint8), ("override_redirect", ctypes.c_uint8)]


class _GeomReply(ctypes.Structure):
    _fields_ = [("response_type", ctypes.c_uint8), ("depth", ctypes.c_uint8),
                ("sequence", ctypes.c_uint16), ("length", ctypes.c_uint32),
                ("root", ctypes.c_uint32), ("x", ctypes.c_int16), ("y", ctypes.c_int16),
                ("width", ctypes.c_uint16), ("height", ctypes.c_uint16),
                ("border_width", ctypes.c_uint16)]


class _TransReply(ctypes.Structure):
    _fields_ = [("response_type", ctypes.c_uint8), ("same_screen", ctypes.c_uint8),
                ("sequence", ctypes.c_uint16), ("length", ctypes.c_uint32),
                ("child", ctypes.c_uint32), ("dst_x", ctypes.c_int16),
                ("dst_y", ctypes.c_int16)]


class _ScreenIter(ctypes.Structure):
    _fields_ = [("data", ctypes.POINTER(ctypes.c_uint32)), ("rem", ctypes.c_int),
                ("index", ctypes.c_int)]


_XCB_ATOM_WINDOW = 33
_XCB_ATOM_ATOM = 4
_MAP_VIEWABLE = 2


def _lib():
    xcb = ctypes.CDLL(ctypes.util.find_library("xcb") or "libxcb.so.1")
    libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
    vp, c = ctypes.c_void_p, ctypes.c_uint32
    xcb.xcb_connect.restype = vp
    xcb.xcb_connect.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)]
    xcb.xcb_connection_has_error.argtypes = [vp]
    xcb.xcb_disconnect.argtypes = [vp]
    xcb.xcb_get_setup.restype = vp
    xcb.xcb_get_setup.argtypes = [vp]
    xcb.xcb_setup_roots_iterator.restype = _ScreenIter
    xcb.xcb_setup_roots_iterator.argtypes = [vp]
    xcb.xcb_screen_next.argtypes = [ctypes.POINTER(_ScreenIter)]
    xcb.xcb_intern_atom.restype = _Cookie
    xcb.xcb_intern_atom.argtypes = [vp, ctypes.c_uint8, ctypes.c_uint16, ctypes.c_char_p]
    xcb.xcb_intern_atom_reply.restype = ctypes.POINTER(_AtomReply)
    xcb.xcb_intern_atom_reply.argtypes = [vp, _Cookie, vp]
    xcb.xcb_get_property.restype = _Cookie
    xcb.xcb_get_property.argtypes = [vp, ctypes.c_uint8, c, c, c, c, c]
    xcb.xcb_get_property_reply.restype = vp
    xcb.xcb_get_property_reply.argtypes = [vp, _Cookie, vp]
    xcb.xcb_get_property_value.restype = vp
    xcb.xcb_get_property_value.argtypes = [vp]
    xcb.xcb_get_property_value_length.argtypes = [vp]
    xcb.xcb_get_window_attributes.restype = _Cookie
    xcb.xcb_get_window_attributes.argtypes = [vp, c]
    xcb.xcb_get_window_attributes_reply.restype = ctypes.POINTER(_AttrReply)
    xcb.xcb_get_window_attributes_reply.argtypes = [vp, _Cookie, vp]
    xcb.xcb_get_geometry.restype = _Cookie
    xcb.xcb_get_geometry.argtypes = [vp, c]
    xcb.xcb_get_geometry_reply.restype = ctypes.POINTER(_GeomReply)
    xcb.xcb_get_geometry_reply.argtypes = [vp, _Cookie, vp]
    xcb.xcb_translate_coordinates.restype = _Cookie
    xcb.xcb_translate_coordinates.argtypes = [vp, c, c, ctypes.c_int16, ctypes.c_int16]
    xcb.xcb_translate_coordinates_reply.restype = ctypes.POINTER(_TransReply)
    xcb.xcb_translate_coordinates_reply.argtypes = [vp, _Cookie, vp]
    libc.free.argtypes = [vp]
    return xcb, libc


def _query_docks() -> list[Rect]:
    display = os.environ.get("DISPLAY")
    if not display:
        return []
    xcb, libc = _lib()
    screen_num = ctypes.c_int(0)
    conn = xcb.xcb_connect(display.encode(), ctypes.byref(screen_num))
    if not conn:
        return []
    try:
        if xcb.xcb_connection_has_error(conn):
            return []
        it = xcb.xcb_setup_roots_iterator(xcb.xcb_get_setup(conn))
        for _ in range(screen_num.value):
            xcb.xcb_screen_next(ctypes.byref(it))
        if not it.data:
            return []
        root = it.data[0]  # xcb_screen_t starts with the root window id

        def atom(name: bytes) -> int:
            r = xcb.xcb_intern_atom_reply(
                conn, xcb.xcb_intern_atom(conn, 1, len(name), name), None)
            if not r:
                return 0
            try:
                return r.contents.atom
            finally:
                libc.free(r)

        def uint32s(window: int, prop: int, typ: int) -> list[int]:
            r = xcb.xcb_get_property_reply(
                conn, xcb.xcb_get_property(conn, 0, window, prop, typ, 0, 4096), None)
            if not r:
                return []
            try:
                n = xcb.xcb_get_property_value_length(r) // 4
                if n <= 0:
                    return []
                arr = ctypes.cast(xcb.xcb_get_property_value(r),
                                  ctypes.POINTER(ctypes.c_uint32))
                return [arr[i] for i in range(n)]
            finally:
                libc.free(r)

        client_list = atom(b"_NET_CLIENT_LIST")
        wtype = atom(b"_NET_WM_WINDOW_TYPE")
        dock = atom(b"_NET_WM_WINDOW_TYPE_DOCK")
        if not (client_list and wtype and dock):
            return []
        rects: list[Rect] = []
        for win in uint32s(root, client_list, _XCB_ATOM_WINDOW):
            if dock not in uint32s(win, wtype, _XCB_ATOM_ATOM):
                continue
            a = xcb.xcb_get_window_attributes_reply(
                conn, xcb.xcb_get_window_attributes(conn, win), None)
            if not a:
                continue
            viewable = a.contents.map_state == _MAP_VIEWABLE
            libc.free(a)
            if not viewable:
                continue
            g = xcb.xcb_get_geometry_reply(conn, xcb.xcb_get_geometry(conn, win), None)
            t = xcb.xcb_translate_coordinates_reply(
                conn, xcb.xcb_translate_coordinates(conn, win, root, 0, 0), None)
            if g and t:
                rects.append((t.contents.dst_x, t.contents.dst_y,
                              g.contents.width, g.contents.height))
            for p in (g, t):
                if p:
                    libc.free(p)
        return rects
    finally:
        xcb.xcb_disconnect(conn)
