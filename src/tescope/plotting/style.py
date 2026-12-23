"""Publication plot style. Applied explicitly, never globally on import.

Typography policy (2026-09): **Arial-first**. Every piece of figure
text (titles, axis/tick labels, legends, annotations, support-panel
and feature-lane labels) uses the declared family chain
``Arial -> Liberation Sans -> DejaVu Sans -> installed CJK fallbacks
-> sans-serif``. Hosts without native Arial render with the first
available family (Liberation Sans is metrically Arial-compatible);
the declared preference stays Arial everywhere, including the
font-family metadata of SVG exports (svg.fonttype "none"). PDF embeds
the RESOLVED face as TrueType (fonttype 42) — i.e. real Arial where
installed, otherwise the first available fallback; this backend
limitation is documented rather than worked around by rasterizing.
"""

from __future__ import annotations

import logging
import re
from contextlib import contextmanager

import matplotlib as mpl

# Declared Latin preference chain — kept in font.family UNCONDITIONALLY
# so exports always carry the intended Arial-first declaration, even on
# hosts where Arial is absent. NOTE: the list must be font.family
# itself — the "sans-serif" alias + font.sans-serif list does NOT build
# a fallback chain (verified on mpl 3.11).
PREFERRED_FAMILIES = ("Arial", "Liberation Sans", "DejaVu Sans")

# Glyph-level CJK/etc. fallback (matplotlib >= 3.6): user-provided
# labels (track names, repeat names) containing non-Latin glyphs fall
# back to whichever of these families the host provides instead of
# rendering as boxes.
_FALLBACK_CANDIDATES = (
    "Noto Sans KR", "Noto Sans CJK KR", "Noto Sans CJK JP",
    "Noto Sans CJK SC", "Malgun Gothic", "Yu Gothic",
    "Hiragino Sans", "Microsoft YaHei", "PingFang SC",
    "Arial Unicode MS",
)


# Families whose absence is expected and reported elsewhere: the Arial
# chain, plus any user-requested figure font (style.font_family) that is
# not installed on this host — that case is recorded as a fallback in the
# figure metadata instead of a warning per draw.
_EXPECTED_MISSING: set[str] = set(PREFERRED_FAMILIES)


class _MissingPreferredFontFilter(logging.Filter):
    """Silence matplotlib's per-draw findfont warnings ONLY for families
    whose absence is expected (Arial may legitimately be absent, e.g. on
    Linux; a saved figure font may be absent on another OS); every other
    font warning passes through."""

    _pat = re.compile(
        "findfont: Font family (['\"])(.+?)\\1 not found")

    def filter(self, record: logging.LogRecord) -> bool:  # pragma: no cover
        m = self._pat.search(record.getMessage())
        return not (m and m.group(2) in _EXPECTED_MISSING)


def expect_missing_family(name: str) -> None:
    """Register a requested family whose absence is handled by fallback."""
    if name:
        _EXPECTED_MISSING.add(name)


logging.getLogger("matplotlib.font_manager").addFilter(
    _MissingPreferredFontFilter())


def _installed_fallbacks() -> list[str]:
    """CJK candidates actually present on this host — matplotlib logs a
    findfont warning for every absent family on every draw, so this
    (long) optional tail is filtered once here."""
    try:
        from matplotlib.font_manager import fontManager

        names = {f.name for f in fontManager.ttflist}
    except Exception:  # pragma: no cover - degenerate env
        return []
    return [f for f in _FALLBACK_CANDIDATES if f in names]


def font_family_chain() -> list[str]:
    """The full declared family chain used for every figure."""
    return [*PREFERRED_FAMILIES, *_installed_fallbacks(), "sans-serif"]


def available_font_families() -> list[str]:
    """Families the figure renderer (matplotlib) can actually use on this
    host — its own font list, not the GUI toolkit's. Fonts installed after
    matplotlib built its font cache appear after the cache is rebuilt."""
    try:
        from matplotlib.font_manager import fontManager

        return sorted({f.name for f in fontManager.ttflist}, key=str.casefold)
    except Exception:  # pragma: no cover - degenerate env
        return []


def is_family_available(name: str) -> bool:
    return name in set(available_font_families())


def _face_index(path) -> int:
    """Face index inside a font collection (.ttc/.otc); 0 for plain files.
    matplotlib passes collection faces as ``FontPath`` (a ``str`` that also
    carries ``face_index``), so the file name alone does not identify the
    face: batang.ttc holds Batang (0), BatangChe (1), Gungsuh, GungsuhChe."""
    try:
        return int(getattr(path, "face_index", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _face_record(path) -> dict:
    """family/style/weight/file of the ONE face the renderer opens for
    ``path``: for a collection file, the face at its face index (rc5
    matched the file name only and so reported the collection's first
    face, e.g. Batang for BatangChe — RC5-01). Never reports a file name
    as the family. ``face_index``/``postscript_name``/``collection_faces``
    identify the face unambiguously (``postscript_name`` is the name a PDF
    export embeds as its font resource)."""
    import os
    from pathlib import Path

    from matplotlib.font_manager import fontManager

    def norm(p) -> str:  # Windows case/separators; face index compared apart
        return os.path.normcase(os.path.abspath(str(p)))

    idx = _face_index(path)
    rec = None
    for f in fontManager.ttflist:
        if norm(f.fname) == norm(path) and int(getattr(f, "index", 0) or 0) == idx:
            rec = {"family": f.name, "style": f.style, "weight": f.weight}
            break
    ps, nfaces = "", 1
    try:
        from matplotlib.font_manager import get_font, ttfFontProperty

        font = get_font(path)  # FontPath keeps the face index
        ps = font.postscript_name or ""
        nfaces = int(getattr(font, "num_faces", 1) or 1)
        if rec is None:  # not in the font list under this spelling
            prop = ttfFontProperty(font)
            rec = {"family": prop.name, "style": prop.style,
                   "weight": prop.weight}
    except Exception:  # noqa: BLE001 - unreadable face: say so explicitly
        if rec is None:
            rec = {"family": "unknown", "style": "", "weight": ""}
    return {**rec, "file": Path(str(path)).name, "face_index": idx,
            "postscript_name": ps, "collection_faces": nfaces}


def face_key(face: dict) -> tuple:
    """Identity of one face (a collection holds several per file)."""
    return (face.get("file"), face.get("face_index", 0), face.get("family"))


def renderer_font_paths(families: list[str], weight: str = "normal",
                        style: str = "normal") -> list:
    """The font files the figure renderer itself builds its font from, in
    its order: for EACH family of the chain (missing ones skipped) the
    closest face of that family. The first is the PRIMARY face (all text);
    the others are used only for characters the primary face lacks
    (per-glyph fallback). Same call as matplotlib's Agg/PDF/SVG text path."""
    from matplotlib.font_manager import FontProperties, fontManager

    prop = FontProperties(family=list(families), weight=weight, style=style)
    finder = getattr(fontManager, "_find_fonts_by_props", None)
    if finder is None:  # pragma: no cover - matplotlib < 3.6
        return [fontManager.findfont(prop, fallback_to_default=True)]
    return list(finder(prop))


_WEIGHT_NUM = {"normal": 400, "regular": 400, "book": 400, "bold": 700}


def _weight_number(w) -> int:
    try:
        return int(w)
    except (TypeError, ValueError):
        return _WEIGHT_NUM.get(str(w).lower(), 400)


def style_match(requested_weight: str, requested_style: str, face: dict) -> dict:
    """How the primary face relates to the requested weight/slant.
    matplotlib never synthesizes bold or italic: when a family has no such
    face, the closest face of the SAME family is used as it is."""
    want_bold = _weight_number(requested_weight) >= 600
    have_bold = _weight_number(face.get("weight")) >= 600
    want_slant = requested_style in ("italic", "oblique")
    have_slant = face.get("style") in ("italic", "oblique")
    missing = []
    if want_bold and not have_bold:
        missing.append("bold")
    if not want_bold and have_bold:
        missing.append("regular weight")
    if want_slant and not have_slant:
        missing.append("italic")
    if not want_slant and have_slant:
        missing.append("upright")
    return {"exact": not missing,
            "not_available_in_family": missing}


def resolve_typography(families: list[str], weight: str = "normal",
                       style: str = "normal") -> dict:
    """Primary face + per-glyph fallback faces, as the renderer uses them."""
    paths = renderer_font_paths(families, weight, style)
    faces = [_face_record(p) for p in paths]
    primary = faces[0] if faces else {"family": "unknown", "style": "",
                                      "weight": "", "file": ""}
    return {"primary": primary,
            "primary_path": str(paths[0]) if paths else "",
            "style_match": style_match(weight, style, primary),
            "glyph_fallback_faces": faces[1:]}


def resolve_font(families: list[str], weight: str = "normal",
                 style: str = "normal") -> dict:
    """The PRIMARY face the renderer uses for this chain/weight/slant: the
    closest face of the first installed family (rc4 scored all families
    together and could name a fallback face such as Arial Bold Italic while
    the text was drawn with the requested family — RC4-03)."""
    return resolve_typography(families, weight, style)["primary"]


# -- raster text: outlines only (RC4-01) -----------------------------------
# Some fonts (Batang, Gulim, SimSun, MS Gothic, ...) carry embedded bitmap
# strikes for small pixel sizes. matplotlib's Agg renderer loads glyphs
# without FT_LOAD_NO_BITMAP, so at on-screen pixel sizes FreeType hands it
# the strike, which Agg does not draw: titles, ticks and labels vanished in
# the interactive view while 300-dpi exports (no strike at that size) and
# PDF/SVG were fine. TEscope therefore always loads OUTLINES for raster text,
# so the screen, PNG and PDF use the same glyph shapes.

def ensure_outline_glyphs() -> None:
    """Make Agg (screen + PNG) load outline glyphs, never bitmap strikes.
    Idempotent; affects only fonts that contain bitmap strikes."""
    try:
        from matplotlib.backends import backend_agg
    except Exception:  # pragma: no cover - degenerate env
        return
    orig = getattr(backend_agg, "get_hinting_flag", None)
    if orig is None or getattr(orig, "_tescope_outline_only", False):
        return
    try:
        from matplotlib.ft2font import LoadFlags
        no_bitmap = LoadFlags.NO_BITMAP
    except (ImportError, AttributeError):  # pragma: no cover - mpl < 3.10
        from matplotlib import ft2font
        no_bitmap = ft2font.LOAD_NO_BITMAP

    def get_hinting_flag():
        return orig() | no_bitmap

    get_hinting_flag._tescope_outline_only = True
    get_hinting_flag.__wrapped__ = orig
    backend_agg.get_hinting_flag = get_hinting_flag


ensure_outline_glyphs()

_PROBE_TEXT = "Ag0"
_PROBE_PT = (9, 12, 16, 22)  # tick .. title pixel sizes at 100-150 % screen dpi
_DRAW_CACHE: dict = {}


def family_draws_text(family: str, weight: str = "normal",
                      style: str = "normal") -> bool:
    """True when the raster renderer actually puts ink on the canvas for
    ordinary text in this family (alone, no fallback) at on-screen sizes.
    Uses matplotlib's own Agg ``draw_text`` so the check follows the same
    glyph-loading path as the interactive view and PNG export."""
    from matplotlib.backends import backend_agg

    key = (family, weight, style, backend_agg.get_hinting_flag())
    hit = _DRAW_CACHE.get(key)
    if hit is None:
        hit = _probe_family(family, weight, style)
        _DRAW_CACHE[key] = hit
    return hit


def _probe_family(family: str, weight: str, style: str) -> bool:
    """Draw "Ag0" away from the canvas origin and require ink spanning
    where the text was placed. (Bitmap-strike glyphs that Agg cannot
    position all land on the canvas origin, so "any ink" is not enough.)"""
    try:
        import numpy as np
        from matplotlib.backends.backend_agg import RendererAgg
        from matplotlib.font_manager import FontProperties

        for px in _PROBE_PT:
            x0 = 3 * px
            r = RendererAgg(10 * px, 4 * px, 72)  # 72 dpi: points == pixels
            prop = FontProperties(family=[family], weight=weight, style=style,
                                  size=px)
            gc = r.new_gc()
            r.draw_text(gc, x0, 2 * px, _PROBE_TEXT, prop, 0)
            gc.restore()
            ink = np.asarray(r.buffer_rgba())[..., 3] > 0
            xs = np.nonzero(ink.any(axis=0))[0]
            if (len(xs) == 0 or xs.min() < x0 - px / 2
                    or xs.max() - xs.min() < px):
                return False
        return True
    except Exception:  # noqa: BLE001 - unreadable/undrawable face
        return False


def glyph_fallback_report(fig) -> dict:
    """Which faces actually supplied which characters of the figure's text.

    For every visible text artist the renderer's own font list is resolved
    (``renderer_font_paths``); characters present in the primary face are
    drawn with it, any other character with the first fallback face that
    has it (matplotlib's per-glyph fallback). Returns the primary face(s)
    and, separately, the fallback faces with the characters they supplied.
    """
    from matplotlib.font_manager import get_font
    from matplotlib.text import Text

    primaries: dict[str, dict] = {}
    fallbacks: dict[str, dict] = {}
    missing: set[str] = set()
    cmaps: dict[str, set] = {}

    def cmap(p) -> set:
        k = f"{p}#{getattr(p, 'face_index', 0)}"
        if k not in cmaps:
            try:
                cmaps[k] = set(get_font(p).get_charmap())
            except Exception:  # noqa: BLE001
                cmaps[k] = set()
        return cmaps[k]

    for t in fig.findobj(Text):
        s = t.get_text() if t.get_visible() else ""
        if not s or not s.strip():
            continue
        prop = t.get_fontproperties()
        paths = renderer_font_paths(prop.get_family(), prop.get_weight(),
                                    prop.get_style())
        if not paths:
            continue
        pkey = f"{paths[0]}#{getattr(paths[0], 'face_index', 0)}"
        primaries.setdefault(pkey, _face_record(paths[0]))
        for ch in set(s):
            if ch.isspace() or ord(ch) in cmap(paths[0]):
                continue
            for p in paths[1:]:
                if ord(ch) in cmap(p):
                    k = f"{p}#{getattr(p, 'face_index', 0)}"
                    rec = fallbacks.setdefault(k, {**_face_record(p),
                                                   "characters": set()})
                    rec["characters"].add(ch)
                    break
            else:
                missing.add(ch)
    out_fb = []
    for rec in fallbacks.values():
        chars = "".join(sorted(rec.pop("characters")))
        out_fb.append({**rec, "characters": chars,
                       "codepoints": [f"U+{ord(c):04X}" for c in chars]})
    return {"primary_faces": list(primaries.values()),
            "glyph_fallback_used": out_fb,
            "characters_without_glyph": "".join(sorted(missing))}


STYLE = {
    "figure.dpi": 100,
    "savefig.dpi": 300,
    "font.family": font_family_chain(),
    "font.size": 9,
    "axes.titlesize": 10,
    "axes.labelsize": 9,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.linewidth": 0.8,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "legend.fontsize": 8,
    "legend.frameon": False,
    "lines.linewidth": 1.2,
    "svg.fonttype": "none",  # editable text in SVG
    "pdf.fonttype": 42,  # TrueType in PDF (editable in Illustrator)
}

# Colorblind-friendly default cycle (Okabe-Ito)
COLOR_CYCLE = [
    "#0072B2", "#D55E00", "#009E73", "#CC79A7",
    "#E69F00", "#56B4E9", "#F0E442", "#000000",
]


@contextmanager
def publication_style():
    with mpl.rc_context(STYLE):
        yield


def color_for(index: int, override: str = "") -> str:
    return override or COLOR_CYCLE[index % len(COLOR_CYCLE)]
