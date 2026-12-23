"""RC5-01: the reported figure font names the collection FACE actually drawn.

Windows rc5: BatangChe selected (batang.ttc holds Batang, BatangChe,
Gungsuh, GungsuhChe). The PDF's text resources were BatangChe, but the
Style notice and ``.figure.json`` ``primary_font`` said Batang: the face
record matched ``fontManager.ttflist`` on the file name only and returned
the collection's FIRST face. The renderer itself opened the right face
(matplotlib passes the face index along with the path).

The test collection is built from DejaVu Sans faces shipped with
matplotlib, subset to ASCII and renamed (DejaVu/Bitstream licence:
modified fonts must be renamed). Like batang.ttc, one file holds two
families; the second family additionally has bold and bold-oblique faces
at later indices, so the closest-face choice inside a collection is
exercised too. Built at test time, never distributed.
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

import matplotlib
import pytest

matplotlib.use("Agg")

from matplotlib import font_manager as fm  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from tescope.plotting import style as st  # noqa: E402
from tescope.plotting.plotstyle import PlotStyleConfig  # noqa: E402

ALPHA = "TEscope TTC Alpha"  # index 0 (like Batang)
BETA = "TEscope TTC Beta"  # index 1-3 (like BatangChe)
# (family, source DejaVu file, subfamily, PostScript name)
FACES = [
    (ALPHA, "DejaVuSans.ttf", "Book", "TEscopeTTCAlpha"),
    (BETA, "DejaVuSans.ttf", "Book", "TEscopeTTCBeta"),
    (BETA, "DejaVuSans-Bold.ttf", "Bold", "TEscopeTTCBeta-Bold"),
    (BETA, "DejaVuSans-BoldOblique.ttf", "Bold Oblique",
     "TEscopeTTCBeta-BoldOblique"),
]


def _face(src: Path, family: str, sub: str, ps: str):
    from fontTools import subset
    from fontTools.ttLib import TTFont

    opts = subset.Options()
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    f = TTFont(str(src))
    s = subset.Subsetter(opts)
    s.populate(unicodes=range(0x20, 0x7F))
    s.subset(f)
    for rec in list(f["name"].names):
        if rec.nameID in (1, 16):
            rec.string = family
        elif rec.nameID == 4:
            rec.string = f"{family} {sub}"
        elif rec.nameID == 6:
            rec.string = ps
        elif rec.nameID in (3, 17, 18):
            f["name"].names.remove(rec)
    buf = io.BytesIO()
    f.save(buf)  # round trip: TTCollection needs a fully loaded font
    buf.seek(0)
    return TTFont(buf)


def build_collection(out: Path) -> Path:
    from fontTools.ttLib.ttCollection import TTCollection

    data = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    coll = TTCollection()
    coll.fonts = [_face(data / src, fam, sub, ps) for fam, src, sub, ps in FACES]
    coll.save(str(out), shareTables=True)
    return out


@pytest.fixture(scope="module")
def collection(tmp_path_factory):
    pytest.importorskip("fontTools")
    p = build_collection(tmp_path_factory.mktemp("ttc") / "tescope_test.ttc")
    fm.fontManager.addfont(str(p))  # enumerates every face of the collection
    fm.fontManager._findfont_cached.cache_clear()
    st._DRAW_CACHE.clear()
    yield p
    fm.fontManager.ttflist[:] = [f for f in fm.fontManager.ttflist
                                 if f.name not in (ALPHA, BETA)]
    fm.fontManager._findfont_cached.cache_clear()
    st._DRAW_CACHE.clear()


def _faces_listed(path: Path) -> list:
    return sorted((int(getattr(f, "index", 0) or 0), f.name)
                  for f in fm.fontManager.ttflist if Path(f.fname) == path)


@pytest.fixture()
def every_face(collection):
    """matplotlib >= 3.11 lists every face of a collection; 3.10 only the
    first (then later faces are simply not installed for the renderer —
    see test_matplotlib_without_collection_faces)."""
    if len(_faces_listed(collection)) < len(FACES):
        pytest.skip("this matplotlib lists only the first face of a collection")
    return collection


def test_collection_registers_every_face(every_face):
    assert _faces_listed(every_face) == [(0, ALPHA), (1, BETA), (2, BETA),
                                         (3, BETA)]


def test_matplotlib_without_collection_faces(collection):
    """matplotlib < 3.11 registers only face 0 of a collection. A later
    face (BatangChe in batang.ttc) is then not available to the renderer:
    it must be reported as an explicit family fallback, never as drawn."""
    if len(_faces_listed(collection)) >= len(FACES):
        pytest.skip("this matplotlib lists every face of a collection")
    assert _faces_listed(collection) == [(0, ALPHA)]
    info = PlotStyleConfig(font_family=BETA).typography()
    assert info["requested_available"] is False
    assert info["family_fallback"] == {"used": True,
                                       "reason": "not installed on this computer"}
    assert info["primary_font"]["family"] != BETA
    alpha = PlotStyleConfig(font_family=ALPHA).typography()["primary_font"]
    assert (alpha["family"], alpha["face_index"]) == (ALPHA, 0)


# (requested family, weight, style) -> (face index, PostScript, exact?)
CASES = [
    (ALPHA, "normal", "normal", 0, "TEscopeTTCAlpha", True),
    (ALPHA, "bold", "italic", 0, "TEscopeTTCAlpha", False),
    (BETA, "normal", "normal", 1, "TEscopeTTCBeta", True),
    (BETA, "bold", "normal", 2, "TEscopeTTCBeta-Bold", True),
    (BETA, "bold", "italic", 3, "TEscopeTTCBeta-BoldOblique", True),
    (BETA, "normal", "italic", 3, "TEscopeTTCBeta-BoldOblique", False),
]
IDS = [f"{c[0].split()[-1]}-{c[1]}-{c[2]}" for c in CASES]


@pytest.mark.parametrize("family,weight,style,index,ps,exact", CASES, ids=IDS)
def test_primary_face_is_the_drawn_collection_face(
        every_face, family, weight, style, index, ps, exact):
    collection = every_face
    path = st.renderer_font_paths([family, "DejaVu Sans"], weight, style)[0]
    assert Path(str(path)) == collection and st._face_index(path) == index
    info = PlotStyleConfig(font_family=family, font_weight=weight,
                           font_style=style).typography()
    p = info["primary_font"]
    assert p["family"] == family  # rc5 said ALPHA for every BETA face
    assert p["file"] == collection.name
    assert p["face_index"] == index
    assert p["postscript_name"] == ps
    assert p["collection_faces"] == 4
    assert info["style_match"]["exact"] is exact
    assert info["family_fallback"]["used"] is False


def test_rc5_root_cause_file_name_match_returns_first_face(every_face):
    """The rc5 lookup (file name only) on BETA's face gives ALPHA."""
    path = st.renderer_font_paths([BETA], "normal", "normal")[0]
    first = next(f for f in fm.fontManager.ttflist
                 if Path(f.fname) == Path(str(path)))
    assert first.name == ALPHA and st._face_record(path)["family"] == BETA


def _pdf_fonts(pdf: bytes) -> tuple[dict, list]:
    """(resource name -> BaseFont without subset tag, [resource of each Tf])
    of an uncompressed matplotlib PDF."""
    objs = {m.group(1): m.group(2) for m in re.finditer(
        rb"(?s)\n(\d+) 0 obj\s*(.*?)endobj", pdf)}
    base = {}
    for m in re.finditer(rb"/(F\d+) (\d+) 0 R", pdf):
        body = objs.get(m.group(2), b"")
        b = re.search(rb"/BaseFont /([^\s/>]+)", body)
        if b:
            base[m.group(1).decode()] = b.group(1).decode().split("+")[-1]
    runs = [m.group(1).decode() for m in re.finditer(rb"/(F\d+) [\d.]+ Tf", pdf)]
    return base, runs


@pytest.mark.parametrize("family,weight,style,index,ps,exact", CASES, ids=IDS)
def test_pdf_text_runs_use_the_reported_face(
        every_face, tmp_path, family, weight, style, index, ps, exact):
    cfg = PlotStyleConfig(font_family=family, font_weight=weight,
                          font_style=style)
    rc = {**st.STYLE, **cfg.rc_overrides(), "pdf.compression": 0}
    with matplotlib.rc_context(rc):
        fig = Figure()
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        ax.set_title("Title 123")
        ax.set_xlabel("position")
        fig.savefig(tmp_path / "f.pdf")
    base, runs = _pdf_fonts((tmp_path / "f.pdf").read_bytes())
    assert runs, "no text runs found"
    assert {base[r] for r in runs} == {ps}  # every text run: this face
    info = cfg.typography(fig)
    assert info["primary_font"]["postscript_name"] == ps
    assert [f["postscript_name"] for f in info["primary_faces_in_figure"]] == [ps]
    assert info["glyph_fallback"]["used"] == []


def test_alternating_faces_of_one_file_are_distinguished(every_face):
    seen = []
    for fam in (ALPHA, BETA, ALPHA, BETA):
        p = PlotStyleConfig(font_family=fam).typography()["primary_font"]
        seen.append((p["family"], p["face_index"]))
    assert seen == [(ALPHA, 0), (BETA, 1), (ALPHA, 0), (BETA, 1)]


def test_dialog_note_names_the_collection_face(every_face):
    pytest.importorskip("PySide6")
    from tescope.gui.widgets.style_dialog import typography_note

    collection = every_face
    note = typography_note(PlotStyleConfig(font_family=BETA).typography())
    assert note.startswith(f"Figure font on this computer: {BETA} "
                           f"[{collection.name}, face 2 of 4].")
    assert ALPHA not in note


def test_export_metadata_records_collection_face(every_face, golden_dir,
                                                 golden_store, tmp_path):
    from tescope.config.model import AnalysisConfig, RepeatSelection, TrackConfig
    from tescope.core.analysis import run_analysis
    from tescope.export.figures import save_figure
    from tescope.plotting.profiles import build_figure

    collection = every_face
    cfg = AnalysisConfig(assembly="testasm", repeat=RepeatSelection(name="TST1"),
                         tracks=[TrackConfig(file=golden_dir["bigwig"], name="sig_a")])
    cfg.aggregation.bin_size = 100
    cfg.style.font_family, cfg.style.font_weight, cfg.style.font_style = (
        BETA, "bold", "italic")
    res = run_analysis(cfg, store=golden_store)
    save_figure(build_figure(res, mode="stacked"), tmp_path / "f", ["pdf"], res)
    typo = json.loads((tmp_path / "f.figure.json").read_text(encoding="utf-8"))["typography"]
    assert typo["schema"] == 3
    want = {"family": BETA, "file": collection.name, "face_index": 3,
            "postscript_name": "TEscopeTTCBeta-BoldOblique"}
    assert {k: typo["primary_font"][k] for k in want} == want
    assert typo["effective_font"] == typo["primary_font"]  # schema-1 name kept
    assert {f["face_index"] for f in typo["primary_faces_in_figure"]} == {3}
