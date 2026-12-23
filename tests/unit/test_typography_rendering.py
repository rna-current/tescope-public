"""RC4-01 / RC4-03: figure text drawing and the reported figure font.

RC4-01 (Windows rc4, Batang): titles, ticks, labels and track names were
missing from the interactive Profile/Heatmap view while 300-dpi PNG and
PDF exports were readable. Root cause reproduced here with a generated
test font that, like Batang/Gulim/SimSun, carries embedded bitmap strikes
for small pixel sizes: matplotlib 3.11's Agg text path loads the strike at
on-screen sizes and draws every glyph unpositioned at the canvas origin.
TEscope now loads outline glyphs for raster text, and a family whose text
the renderer still cannot place is replaced explicitly (never an unlabeled
plot).

RC4-03 (Windows rc4, Tw Cen MT Condensed Extra Bold + bold italic): the UI
and figure metadata named Arial Bold Italic, which only supplied the arrow
glyph; every label was drawn with Tw Cen MT. The primary face is now
resolved exactly as the renderer does (closest face of the first installed
family) and per-glyph fallback is reported separately.

The test font is DejaVu Sans (shipped with matplotlib) subset to ASCII plus
an arrow and an em dash, renamed (DejaVu/Bitstream licence: modified fonts
must be renamed) and given 1-bit EBDT/EBLC strikes for 8-32 ppem. It is
built at test time and never distributed.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import matplotlib
import numpy as np
import pytest

matplotlib.use("Agg")

from matplotlib import font_manager as fm  # noqa: E402
from matplotlib.backends import backend_agg  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from tescope.plotting import style as st  # noqa: E402
from tescope.plotting.plotstyle import PlotStyleConfig  # noqa: E402

FAMILY = "TEscope Bitmap Strike Test"
MPL_311 = tuple(int(x) for x in matplotlib.__version__.split(".")[:2]) >= (3, 11)

def _build(out: Path, ppems=range(8, 33)) -> Path:
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from matplotlib.ft2font import FT2Font, LoadFlags

    src = Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans.ttf"
    opts = subset.Options()
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    f = TTFont(str(src))
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=list(range(0x20, 0x7F)) + [0x2192, 0x2014])
    sub.subset(f)
    for rec in f["name"].names:  # rename (DejaVu/Bitstream licence: modified => renamed)
        if rec.nameID in (1, 4, 16):
            rec.string = FAMILY
        elif rec.nameID == 6:
            rec.string = FAMILY.replace(" ", "")
    buf = io.BytesIO()
    f.save(buf)
    data = buf.getvalue()
    tmp = out.with_suffix(".outline.ttf")
    tmp.write_bytes(data)
    f = TTFont(str(tmp))
    order = f.getGlyphOrder()
    cmap = {v: k for k, v in f.getBestCmap().items()}
    first, last = 1, len(order) - 1
    ft = FT2Font(str(tmp))
    eblc = ['<EBLC>', '<header version="2.0"/>']
    ebdt = ['<EBDT>', '<header version="2.0"/>']
    for si, ppem in enumerate(ppems):
        ft.set_size(ppem, 72)  # 72 dpi: points == pixels
        asc = int(round(ft.ascender * ppem / ft.units_per_EM))
        desc = int(round(ft.descender * ppem / ft.units_per_EM))
        lm = "".join(f'<{k} value="{v}"/>' for k, v in [
            ("ascender", asc), ("descender", desc), ("widthMax", ppem * 2),
            ("caretSlopeNumerator", 0), ("caretSlopeDenominator", 0),
            ("caretOffset", 0), ("minOriginSB", 0), ("minAdvanceSB", 0),
            ("maxBeforeBL", 0), ("minAfterBL", 0), ("pad1", 0), ("pad2", 0)])
        eblc += [f'<strike index="{si}">', '<bitmapSizeTable>',
                 f'<sbitLineMetrics direction="hori">{lm}</sbitLineMetrics>',
                 f'<sbitLineMetrics direction="vert">{lm}</sbitLineMetrics>',
                 '<colorRef value="0"/>', f'<startGlyphIndex value="{first}"/>',
                 f'<endGlyphIndex value="{last}"/>', f'<ppemX value="{ppem}"/>',
                 f'<ppemY value="{ppem}"/>', '<bitDepth value="1"/>',
                 '<flags value="1"/>', '</bitmapSizeTable>',
                 f'<eblc_index_sub_table_1 imageFormat="1" firstGlyphIndex="{first}" '
                 f'lastGlyphIndex="{last}">']
        ebdt.append(f'<strikedata index="{si}">')
        for gi in range(first, last + 1):
            name = order[gi]
            eblc.append(f'<glyphLoc name="{name}"/>')
            g = ft.load_glyph(gi, LoadFlags.NO_BITMAP | LoadFlags.NO_HINTING)
            adv = max(1, int(round(g.linearHoriAdvance / 65536)))
            ch = cmap.get(name)
            img = None
            if ch is not None and chr(ch).strip():
                ft.set_text(chr(ch), 0.0, flags=LoadFlags.NO_BITMAP | LoadFlags.NO_HINTING)
                ft.draw_glyphs_to_bitmap(antialiased=False)
                img = np.asarray(ft.get_image())
                if img.size == 0 or not img.any():
                    img = None
            if img is None:
                h = w = 1
                bx = 0
                by = 0
                rows = [b"\x00"]
            else:
                ys, xs = np.nonzero(img)
                img = img[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
                h, w = img.shape
                bx = int(round(g.horiBearingX / 64))
                by = int(round(g.horiBearingY / 64))
                rows = [np.packbits(r > 0).tobytes() for r in img]
            ebdt += [f'<ebdt_bitmap_format_1 name="{name}">', '<SmallGlyphMetrics>',
                     f'<height value="{h}"/>', f'<width value="{w}"/>',
                     f'<BearingX value="{max(-128, min(127, bx))}"/>',
                     f'<BearingY value="{max(-128, min(127, by))}"/>',
                     f'<Advance value="{min(255, adv)}"/>', '</SmallGlyphMetrics>',
                     '<rawimagedata>', b"".join(rows).hex(), '</rawimagedata>',
                     '</ebdt_bitmap_format_1>']
        eblc += ['</eblc_index_sub_table_1>', '</strike>']
        ebdt.append('</strikedata>')
    eblc.append('</EBLC>')
    ebdt.append('</EBDT>')
    x = out.with_suffix(".ttx")
    x.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<ttFont sfntVersion="\\x00\\x01\\x00\\x00">\n'
                 + "\n".join(ebdt) + "\n" + "\n".join(eblc) + "\n</ttFont>\n", encoding="utf-8")
    f.importXML(str(x))
    f.save(str(out))
    # intermediate files stay in pytest's tmp dir: FT2Font may still hold
    # them open, and Windows refuses to delete an open file (CI 49803120720)
    return out


@pytest.fixture(scope="module")
def strike_font(tmp_path_factory):
    pytest.importorskip("fontTools")
    p = _build(tmp_path_factory.mktemp("fonts") / "bitmapstrike.ttf")
    fm.fontManager.addfont(str(p))
    st._DRAW_CACHE.clear()
    yield p
    fm.fontManager.ttflist[:] = [f for f in fm.fontManager.ttflist
                                 if f.name != FAMILY]
    fm.fontManager._findfont_cached.cache_clear()
    st._DRAW_CACHE.clear()


def _text_ink(family: str, dpi: float) -> tuple[int, int]:
    """Ink pixels and their horizontal extent for one line of text drawn
    at x = 30 % of a figure (screen-like dpi)."""
    fig = Figure(figsize=(3, 1), dpi=dpi)
    FigureCanvasAgg(fig)
    fig.text(0.3, 0.5, "Title ABC 123", family=[family], fontsize=10)
    fig.canvas.draw()
    ink = (np.asarray(fig.canvas.buffer_rgba())[..., :3] < 128).any(axis=-1)
    xs = np.nonzero(ink.any(axis=0))[0]
    return int(ink.sum()), int(xs.max() - xs.min()) if len(xs) else 0


@pytest.fixture()
def unpatched(monkeypatch):
    """matplotlib's own glyph loading (no TEscope outline flag)."""
    monkeypatch.setattr(backend_agg, "get_hinting_flag",
                        backend_agg.get_hinting_flag.__wrapped__)
    st._DRAW_CACHE.clear()
    yield
    st._DRAW_CACHE.clear()


def test_outline_loading_is_installed_once():
    flag = backend_agg.get_hinting_flag
    assert getattr(flag, "_tescope_outline_only", False)
    st.ensure_outline_glyphs()
    assert backend_agg.get_hinting_flag is flag
    from matplotlib.ft2font import LoadFlags

    assert flag() & LoadFlags.NO_BITMAP


@pytest.mark.parametrize("dpi", [72, 100, 125, 150, 300])
def test_strike_font_text_is_drawn_like_an_outline_font(strike_font, dpi):
    """Screen sizes (72-150 dpi) and export (300 dpi) alike: same ink and
    width as DejaVu Sans (whose outlines the test font has)."""
    ink, width = _text_ink(FAMILY, dpi)
    ref_ink, ref_width = _text_ink("DejaVu Sans", dpi)
    assert ink >= 0.8 * ref_ink
    assert abs(width - ref_width) <= 2


@pytest.mark.skipif(not MPL_311, reason="matplotlib < 3.11 positions strike "
                    "glyphs correctly; the defect is in 3.11's Agg text path")
def test_root_cause_strike_glyphs_are_unplaced_without_outline_loading(
        strike_font, unpatched):
    ink, width = _text_ink(FAMILY, 100)
    ref_ink, ref_width = _text_ink("DejaVu Sans", 100)
    assert width < ref_width / 3  # piled up at the origin: no readable text
    assert not st.family_draws_text(FAMILY)  # ... and the probe sees it


def test_probe_accepts_drawable_families(strike_font):
    assert st.family_draws_text(FAMILY)
    assert st.family_draws_text("DejaVu Sans", "bold", "italic")


def test_undrawable_family_falls_back_explicitly(strike_font, monkeypatch):
    monkeypatch.setattr(st, "family_draws_text", lambda *a, **k: False)
    cfg = PlotStyleConfig(font_family=FAMILY)
    assert cfg.family_status() == "not_drawable"
    assert FAMILY not in cfg.font_families()  # screen and exports alike
    info = cfg.typography()
    assert info["family_fallback"]["used"] is True
    assert "cannot draw" in info["family_fallback"]["reason"]
    assert info["primary_font"]["family"] != FAMILY
    assert info["requested_available"] is True
    assert info["requested_drawable"] is False
    assert cfg.to_dict()["font_family"] == FAMILY  # request kept


# -- RC4-03 -----------------------------------------------------------------

def test_primary_face_is_the_requested_family_without_that_style(strike_font):
    """The test family has one upright regular face. Bold italic requested:
    the renderer draws with that face (no synthesis); Arial/DejaVu bold
    italic are glyph fallbacks only and must not be called the figure
    font (rc4 reported them)."""
    cfg = PlotStyleConfig(font_family=FAMILY, font_weight="bold",
                          font_style="italic")
    info = cfg.typography()
    assert info["primary_font"]["family"] == FAMILY
    assert info["effective_font"] == info["primary_font"]  # schema-1 name
    assert info["family_fallback"]["used"] is False
    assert info["fallback_used"] is False
    assert info["style_match"] == {"exact": False,
                                   "not_available_in_family": ["bold", "italic"]}
    assert info["requested_weight"] == "bold"
    assert info["resolved_weight"] == 400
    assert info["resolved_style"] == "normal"
    assert all(c["family"] != FAMILY for c in info["glyph_fallback"]["candidates"])


# declared chain recorded in the Windows rc4 sidecar (long_font_repeat)
WINDOWS_CHAIN = ["Arial", "Liberation Sans", "DejaVu Sans", "Noto Sans KR",
                 "Malgun Gothic", "Yu Gothic", "Microsoft YaHei", "sans-serif"]


def test_primary_face_with_the_windows_length_chain(strike_font, monkeypatch):
    """rc4 scored all families together; with the 9-family Windows chain an
    exact-style face of a LATER family (Arial/DejaVu bold italic) beat the
    requested family's only face, although the renderer draws with the
    requested family. Reproduces the RC4-03 report independent of which
    fonts this host has."""
    monkeypatch.setattr(st, "font_family_chain", lambda: list(WINDOWS_CHAIN))
    cfg = PlotStyleConfig(font_family=FAMILY, font_weight="bold",
                          font_style="italic")
    assert len(cfg.font_families()) == 9
    info = cfg.typography()
    assert info["primary_font"]["family"] == FAMILY
    assert info["effective_font"]["family"] == FAMILY
    assert st.renderer_font_paths(cfg.font_families(), "bold", "italic")[0] \
        .endswith("bitmapstrike.ttf")


def test_primary_face_matches_the_drawn_pdf_font(strike_font, tmp_path):
    cfg = PlotStyleConfig(font_family=FAMILY, font_weight="bold",
                          font_style="italic")
    rc = {**st.STYLE, **cfg.rc_overrides()}
    with matplotlib.rc_context(rc):
        fig = Figure()
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set_title("Title 123")
        ax.set_xlabel("position \u2265 5")  # U+2265 not in the test font
    fig.savefig(tmp_path / "f.pdf")
    pdf = (tmp_path / "f.pdf").read_bytes()
    assert FAMILY.replace(" ", "").encode() in pdf  # labels: the test font
    info = cfg.typography(fig)
    assert [f["family"] for f in info["primary_faces_in_figure"]] == [FAMILY]
    used = info["glyph_fallback"]["used"]
    assert len(used) == 1 and used[0]["characters"] == "\u2265"
    assert used[0]["codepoints"] == ["U+2265"]
    assert used[0]["family"] != FAMILY
    assert info["glyph_fallback"]["characters_without_glyph"] == ""


def test_dialog_note_names_primary_face_and_fallback_separately(strike_font):
    pytest.importorskip("PySide6")
    from tescope.gui.widgets.style_dialog import typography_note

    note = typography_note(PlotStyleConfig(
        font_family=FAMILY, font_weight="bold", font_style="italic").typography())
    assert note.startswith(f"Figure font on this computer: {FAMILY}.")
    assert "no bold / italic face" in note
    assert "Characters this font lacks" in note


def test_export_metadata_schema_3(strike_font, golden_dir, golden_store, tmp_path):
    from tescope.config.model import AnalysisConfig, RepeatSelection, TrackConfig
    from tescope.core.analysis import run_analysis
    from tescope.export.figures import save_figure
    from tescope.plotting.profiles import build_figure

    cfg = AnalysisConfig(assembly="testasm", repeat=RepeatSelection(name="TST1"),
                         tracks=[TrackConfig(file=golden_dir["bigwig"], name="sig_a")])
    cfg.aggregation.bin_size = 100
    cfg.style.font_family, cfg.style.font_weight, cfg.style.font_style = (
        FAMILY, "bold", "italic")
    res = run_analysis(cfg, store=golden_store)
    save_figure(build_figure(res, mode="stacked"), tmp_path / "f", ["pdf"], res)
    typo = json.loads((tmp_path / "f.figure.json").read_text(encoding="utf-8"))["typography"]
    assert typo["schema"] == 3
    assert typo["primary_font"]["family"] == FAMILY
    assert typo["effective_font"]["family"] == FAMILY
    assert {f["family"] for f in typo["primary_faces_in_figure"]} == {FAMILY}
    for fb in typo["glyph_fallback"]["used"]:  # e.g. none, or symbols only
        assert fb["family"] != FAMILY and fb["characters"]
    assert "glyph_fallback.used" in typo["pdf_text"]
