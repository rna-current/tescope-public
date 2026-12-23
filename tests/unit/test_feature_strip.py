"""Consensus-feature strip (display layer) regression tests.

Synthetic test fixtures only (SYNTH_* names on the golden TST1 model,
consensus length 1000): no biological feature name or coordinate is used.
The strip must (1) align exactly to the profile x axis, (2) take labels,
intervals and colors from the imported feature set — never from code —
(3) never clip or overlap labels, (4) keep the origin cue (lane label,
hatch, caption), (5) leave every analysis number untouched and
(6) carry the imported file's checksum into results, sidecars and projects.
"""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg

from tescope.config.io import load_config, save_config
from tescope.config.model import (
    AnalysisConfig,
    AnnotationConfig,
    RepeatSelection,
    TrackConfig,
)
from tescope.core.analysis import run_analysis
from tescope.core.features.model import (
    SOURCE_DATABASE,
    SOURCE_USER,
    ConsensusFeature,
    FeatureProvenance,
    FeatureSet,
)
from tescope.core.loci.subset import subset_result
from tescope.export.figures import save_figure
from tescope.export.tables import export_tables
from tescope.plotting.feature_strip import caption_text, lane_rows
from tescope.plotting.plotstyle import PlotStyleConfig, PlotStyleError
from tescope.plotting.profiles import (
    build_figure,
    build_fragment_comparison,
    build_subset_comparison,
)

FEATURES = [  # (feature_id, start, end, label) — 0-based half-open
    ("SYNTH_LEAD", 0, 300, "SYNTH lead"),
    ("SYNTH_BODY", 300, 940, "SYNTH body"),  # abuts SYNTH_LEAD
    ("SYNTH_TINY", 960, 985, "SYNTH tiny"),  # 25 bp: label cannot fit inside
]


def write_feature_file(path, features=FEATURES, reference="TST1"):
    lines = ["# tescope-features v1", "# target: consensus",
             f"# reference: {reference}", "# coordinates: 0-based-half-open",
             "# SYNTH provenance comment line",
             "feature_id\tstart\tend\tstrand\tlabel\ttype\tparent_id\tsource"]
    lines += [f"{fid}\t{s}\t{e}\t+\t{lab}\tregion\t\tSYNTH source"
              for fid, s, e, lab in features]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def cfg_for(golden_dir, feature_file=None, style=None, **ann):
    c = AnalysisConfig(
        assembly="testasm",
        repeat=RepeatSelection(name="TST1"),
        tracks=[TrackConfig(file=golden_dir["bigwig"], name="sig_a"),
                TrackConfig(file=golden_dir["peaks_bed"], name="peaks")],
    )
    c.aggregation.bin_size = 100
    if feature_file is not None:
        entry = {"path": str(feature_file)}
        entry.update(ann.pop("entry", {}))
        c.annotations = AnnotationConfig(enabled=True, provider="none",
                                         feature_files=[entry], **ann)
    if style is not None:
        c.style = style
    return c


@pytest.fixture()
def feat_file(tmp_path):
    return write_feature_file(tmp_path / "synth.tescope-features.tsv")


@pytest.fixture()
def res(golden_dir, golden_store, feat_file):
    return run_analysis(cfg_for(golden_dir, feat_file), store=golden_store)


def rendered(fig):
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    return canvas.get_renderer()


class TestAlignmentAndLayout:
    def test_bars_use_feature_coordinates_on_the_shared_axis(self, res):
        fig = build_figure(res)
        rendered(fig)
        strip, bottom = fig.axes[0], fig.axes[-1]
        spans = sorted(
            (float(c.get_paths()[0].vertices[:, 0].min()),
             float(c.get_paths()[0].vertices[:, 0].max()))
            for c in strip.collections)
        assert spans == [(float(s), float(e)) for _, s, e, _ in FEATURES]
        assert strip.get_shared_x_axes().joined(strip, bottom)
        assert strip.get_xlim() == bottom.get_xlim() == (0.0, 1000.0)
        # the strip sits above every profile panel
        assert strip.get_position().y0 >= max(
            a.get_position().y1 for a in fig.axes[1:]) - 1e-9

    def test_abutting_features_share_a_row_overlaps_do_not(self):
        fs = FeatureSet("TST1", 1000, user_features=[
            ConsensusFeature("SYNTH_A", 0, 300, SOURCE_USER),
            ConsensusFeature("SYNTH_B", 300, 600, SOURCE_USER),
            ConsensusFeature("SYNTH_C", 550, 700, SOURCE_USER)])
        (rows, label, kind), = lane_rows(fs)
        assert (label, kind) == ("user-defined", "user")
        assert [[f.name for f in r] for r in rows] == [
            ["SYNTH_A", "SYNTH_B"], ["SYNTH_C"]]

    @pytest.mark.parametrize("width_cm", [8.5, 12.0, 18.3])
    def test_labels_never_clip_or_overlap(self, res, width_cm):
        res.config.style = PlotStyleConfig(fig_width_cm=width_cm)
        fig = build_figure(res)
        r = rendered(fig)
        strip = fig.axes[0]
        labels = strip._tescope_feature_labels
        placed = dict(zip((it["text"] for it in labels._items),
                          labels.placement))
        # the 25-bp feature cannot hold its label inside the bar
        assert placed["SYNTH tiny"] in ("callout", "beside")
        assert placed["SYNTH body"] == "inside"
        boxes = [t.get_window_extent(r)
                 for t, p in zip(labels.texts, labels.placement)
                 if p != "omitted"]
        assert len(boxes) == len(FEATURES)
        for i, a in enumerate(boxes):
            assert a.x0 >= strip.bbox.x0 - 0.5 and a.x1 <= strip.bbox.x1 + 0.5
            assert a.y1 <= fig.bbox.y1 and a.y0 >= fig.bbox.y0
            for b in boxes[i + 1:]:
                assert not a.overlaps(b)

    def test_layout_follows_zoom(self, res):
        fig = build_figure(res)
        rendered(fig)
        strip = fig.axes[0]
        labels = strip._tescope_feature_labels
        tiny = [it["text"] for it in labels._items].index("SYNTH tiny")
        assert labels.placement[tiny] != "inside"
        strip.set_xlim(950, 1000)  # GUI zoom: the bar is now wide
        rendered(fig)
        assert labels.placement[tiny] == "inside"


class TestColorsAndOrigin:
    def test_labels_and_colors_come_from_the_feature_set(self, res):
        fig = build_figure(res)
        strip = fig.axes[0]
        texts = [t.get_text() for t in strip._tescope_feature_labels.texts]
        assert texts == [lab for *_, lab in FEATURES]
        faces = [tuple(np.round(c.get_facecolor()[0], 4))
                 for c in strip.collections]
        assert len(set(faces)) == len(FEATURES)  # distinct per feature

    def test_lane_mode_and_user_hatch(self, res):
        res.config.style = PlotStyleConfig(feature_colors="lane",
                                           user_lane_color="#00FF00")
        strip = build_figure(res).axes[0]
        faces = {tuple(np.round(c.get_facecolor()[0], 4))
                 for c in strip.collections}
        assert len(faces) == 1
        for mode in ("lane", "feature"):
            res.config.style = PlotStyleConfig(feature_colors=mode)
            strip = build_figure(res).axes[0]
            assert all(c.get_hatch() for c in strip.collections)
            assert [t.get_text() for t in strip.get_yticklabels()] == [
                "user-defined"]

    def test_invalid_color_mode_rejected(self):
        with pytest.raises(PlotStyleError):
            PlotStyleConfig(feature_colors="rainbow").validate()

    def test_caption_names_origin_file_and_source(self, res, feat_file):
        strip = build_figure(res).axes[0]
        cap = strip.get_title(loc="left").replace("\n", " ")
        assert "not database-verified" in cap
        assert feat_file.name in cap
        assert "SYNTH source" in cap
        res.config.style = PlotStyleConfig(feature_caption=False)
        assert build_figure(res).axes[0].get_title(loc="left") == ""

    def test_database_and_user_lanes_stay_separate(self):
        fs = FeatureSet(
            "TST1", 1000,
            database_features=[ConsensusFeature("SYNTH_DB", 0, 500,
                                                SOURCE_DATABASE)],
            user_features=[ConsensusFeature("SYNTH_U", 0, 500, SOURCE_USER)],
            provenance=FeatureProvenance(source="SYNTHDB", accession="SY1",
                                         compatibility_detail="length match"))
        assert [(lab, k) for _, lab, k in lane_rows(fs)] == [
            ("SYNTHDB", "database"), ("user-defined", "user")]
        cap = caption_text(fs)
        assert cap.startswith("SYNTHDB SY1 features; length match")
        assert "user-defined features, not database-verified" in cap


class TestComposedFigures:
    def test_subset_and_fragment_figures_carry_the_strip(self, res):
        ids = res.locus_table()["locus_id"].tolist()[:2]
        sub = subset_result(res, ids)
        fig = build_subset_comparison(res, sub, compare=True)
        assert len(fig.axes) == 3  # strip + signal + copy support
        assert hasattr(fig.axes[0], "_tescope_feature_labels")
        frag = build_fragment_comparison(res)
        assert hasattr(frag.axes[0], "_tescope_feature_labels")

    def test_hidden_when_display_disabled(self, res):
        n = len(build_figure(res).axes)
        res.config.annotations.show_in_plots = False
        fig = build_figure(res)
        assert len(fig.axes) == n - 1
        assert not any(hasattr(a, "_tescope_feature_labels") for a in fig.axes)


    # 8.5 cm + presentation + this label collapses constrained layout with
    # or without the strip (pre-existing); the caption must still fit
    @pytest.mark.filterwarnings("ignore:constrained_layout not applied")
    @pytest.mark.parametrize("preset", ["publication", "presentation"])
    @pytest.mark.parametrize("width_cm", [8.5, 18.3, 24.0])
    def test_caption_stays_inside_the_figure(self, golden_dir, golden_store,
                                             feat_file, preset, width_cm):
        # a long horizontal track label pushes the axes far right: the
        # caption is wrapped to the measured axes-left..figure-right width
        c = cfg_for(golden_dir, feat_file)
        c.tracks[0].name = "SYNTH very long signal track display name"
        c.style = PlotStyleConfig(preset=preset, fig_width_cm=width_cm)
        r0 = run_analysis(c, store=golden_store)
        ids = r0.locus_table()["locus_id"].tolist()[:2]
        for fig in (build_figure(r0), build_fragment_comparison(r0),
                    build_subset_comparison(r0, subset_result(r0, ids),
                                            compare=True)):
            r = rendered(fig)
            strip = fig.axes[0]
            title = strip._left_title
            assert title.get_text().startswith("user-defined features")
            box = title.get_window_extent(r)
            assert box.x1 <= fig.bbox.x1 + 0.5, (preset, width_cm, box)
            assert box.x0 >= fig.bbox.x0 - 0.5, (preset, width_cm, box)
            # the caption keeps clear of the bars it describes
            assert box.y0 >= strip.get_window_extent(r).y1 - 0.5


class TestDisplayOnlyAndProvenance:
    def test_numbers_and_tables_unchanged(self, golden_dir, golden_store,
                                          feat_file, tmp_path):
        plain = run_analysis(cfg_for(golden_dir), store=golden_store)
        with_f = run_analysis(cfg_for(golden_dir, feat_file),
                              store=golden_store)
        export_tables(plain, tmp_path / "plain")
        export_tables(with_f, tmp_path / "feat")
        for name in ("profile_sig_a.tsv", "occurrence_peaks.tsv",
                     "loci.tsv", "copies.tsv"):
            assert ((tmp_path / "plain" / name).read_bytes()
                    == (tmp_path / "feat" / name).read_bytes()), name

    def test_checksum_in_result_sidecar_and_project(self, res, feat_file,
                                                    tmp_path):
        sha = hashlib.sha256(feat_file.read_bytes()).hexdigest()
        (rec,) = res.features.files
        assert rec["sha256"] == sha
        assert rec["file_name"] == feat_file.name
        assert rec["comments"] == ["SYNTH provenance comment line"]
        written = save_figure(build_figure(res), tmp_path / "fig", ["svg"],
                              res)
        meta = json.loads(written[-1].read_text(encoding="utf-8"))
        fp = meta["feature_provenance"]
        assert fp["files"][0]["sha256"] == sha
        assert [f["name"] for f in fp["user_features"]] == [
            lab for *_, lab in FEATURES]
        cfg = res.config
        cfg.annotations.feature_files[0]["sha256"] = sha
        save_config(cfg, tmp_path / "project.yaml")
        back = load_config(tmp_path / "project.yaml")
        assert back.annotations.feature_files[0]["sha256"] == sha

    def test_changed_file_is_reported(self, golden_dir, golden_store,
                                      feat_file):
        res = run_analysis(
            cfg_for(golden_dir, feat_file, entry={"sha256": "0" * 64}),
            store=golden_store)
        assert any("SHA-256 differs" in w for w in res.warnings)
        assert res.features.files[0]["expected_sha256"] == "0" * 64
