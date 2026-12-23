"""Consensus-feature strip drawn above the profile panels.

Display only. Every coordinate, label and lane comes from the analysis'
:class:`~tescope.core.features.model.FeatureSet` (database record or
user-supplied file/table); nothing biological is named or positioned
here. The strip shares the profile panels' x axis, so a feature drawn at
``[start, end)`` is aligned to exactly the same consensus coordinates as
the signal bins.

Origin is never conveyed by color alone: database and user-defined
features occupy separate lanes with their own lane label, the user lane
keeps its hatch whatever colors are chosen, and an optional caption line
names the origin, the imported file and the source column.

Labels are laid out at draw time from the rendered text width, so they
follow window resizing, zoom and pan in the GUI and the exact figure size
in exports: a label sits inside its bar when it fits, otherwise in a
callout band above the lane with a thin leader line, otherwise beside the
bar in free space; a label that fits nowhere is omitted rather than
clipped or overlapped (the full name remains in the features table and
the figure sidecar).
"""

from __future__ import annotations

from dataclasses import dataclass

from matplotlib.artist import Artist
from matplotlib.colors import to_rgb
from matplotlib.font_manager import FontProperties
from matplotlib.lines import Line2D
from matplotlib.text import Text
from matplotlib.textpath import TextPath
from matplotlib.transforms import blended_transform_factory

# Okabe-Ito hues mixed 50% with white: distinct but quiet next to the
# full-strength series colors; dark label text stays readable on all
_BASE_HUES = ("#56B4E9", "#E69F00", "#009E73", "#CC79A7", "#F0E442",
              "#D55E00", "#999999")
LABEL_COLOR = "#1A1A1A"
CAPTION_COLOR = "#555555"
LEADER_COLOR = "#7A7A7A"

_ROW_H, _ROW_GAP, _LANE_GAP, _BAND_H = 1.0, 0.25, 0.55, 0.95


def _mix(color: str, toward: str, frac: float) -> tuple:
    a, b = to_rgb(color), to_rgb(toward)
    return tuple(x + (y - x) * frac for x, y in zip(a, b))


def feature_tint(i: int) -> tuple:
    return _mix(_BASE_HUES[i % len(_BASE_HUES)], "#FFFFFF", 0.5)


def feature_edge(i: int) -> tuple:
    return _mix(_BASE_HUES[i % len(_BASE_HUES)], "#000000", 0.15)


def _lane_defs(style) -> dict:
    return {
        "database": {"facecolor": style.database_lane_color or "#C7DAE3",
                     "edgecolor": "#4A7A8C", "hatch": None},
        "user": {"facecolor": style.user_lane_color or "#EBDDC3",
                 "edgecolor": "#9A7B4F", "hatch": "//"},
    }


def lane_rows(fs):
    """Row layout per origin lane: ``[(rows, lane_label, kind), ...]``.

    Features that merely abut share a row; only genuinely overlapping
    intervals open a new row (labels are placed separately, so no
    label gap is needed between bars). Database and user-defined
    features always occupy separate lanes.
    """
    lanes = []
    for feat_list, label, kind in (
        (fs.database_features,
         (fs.provenance.source if fs.provenance and fs.provenance.source
          else "database"), "database"),
        (fs.user_features, "user-defined", "user"),
    ):
        if not feat_list:
            continue
        rows: list[list] = []
        for f in sorted(feat_list, key=lambda z: (z.start, z.end)):
            for row in rows:
                if f.start >= row[-1].end:
                    row.append(f)
                    break
            else:
                rows.append([f])
        lanes.append((rows, label, kind))
    return lanes


def feature_colors(fs, style) -> dict:
    """``id(feature) -> (face, edge, hatch)``; display only."""
    lanes = _lane_defs(style)
    out = {}
    for rows, _label, kind in lane_rows(fs):
        st = lanes[kind]
        ordered = sorted((f for row in rows for f in row),
                         key=lambda z: (z.start, z.end))
        for i, f in enumerate(ordered):
            if style.feature_colors == "feature":
                out[id(f)] = (feature_tint(i), feature_edge(i), st["hatch"])
            else:
                out[id(f)] = (st["facecolor"], st["edgecolor"], st["hatch"])
    return out


def caption_text(fs, with_files: bool = True) -> str:
    """Origin/provenance line for the strip, built from the FeatureSet."""
    parts = []
    if fs.database_features:
        p = fs.provenance
        if p is not None:
            rec = " ".join(x for x in (p.source, p.accession) if x)
            ver = f" ({p.database_version})" if p.database_version else ""
            det = f"; {p.compatibility_detail}" if p.compatibility_detail else ""
            parts.append(f"{rec or 'database'}{ver} features{det}")
        else:
            parts.append("database features")
    if fs.user_features:
        txt = "user-defined features, not database-verified"
        names = [x.get("file_name") for x in fs.files if x.get("file_name")]
        if names and with_files:
            txt += " · file: " + ", ".join(names)
        notes = {f.note for f in fs.user_features}
        if len(notes) == 1:
            note = next(iter(notes))
            if note and not note.startswith("imported from "):
                txt += f" · source: {note}"
        parts.append(txt)
    return "  |  ".join(parts)


def _text_width_in(text: str, size: float) -> float:
    """Rendered width (inches) of ``text`` in the active rc font."""
    try:
        ext = TextPath((0, 0), text, size=size,
                       prop=FontProperties()).get_extents()
        return ext.width / 72.0
    except Exception:  # noqa: BLE001 - estimate only (layout hint)
        return 0.55 * size * len(text) / 72.0


def _wrap_measured(text: str, size: float, width_in: float,
                   measure=None) -> list[str]:
    measure = measure or _text_width_in
    lines: list[str] = []
    cur = ""
    for word in text.split(" "):
        trial = f"{cur} {word}" if cur else word
        if cur and measure(trial, size) > width_in:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


@dataclass
class StripPlan:
    fs: object
    lanes: list
    bands: list  # per lane: reserve a callout band above its first row
    caption: str  # already wrapped to the figure width
    bars_in: float  # absolute height of the lanes (+ callout bands)
    caption_in: float  # caption lines (drawn as the axes title)

    def ratio(self, unit_in: float) -> float:
        """Gridspec ratio for panels whose 1.0 ratio is ``unit_in`` tall
        (constrained layout applies ratios to the axes themselves; the
        caption title is a margin outside them)."""
        return self.bars_in / max(unit_in, 1e-6)

    def add_height(self, style, fig_h_in: float) -> float:
        """Figure height with the strip: automatic heights grow by the
        strip's absolute height (labels keep their size at any width);
        an explicit figure height is honored as given."""
        if style.fig_height_cm > 0:
            return fig_h_in
        return fig_h_in + self.bars_in + self.caption_in


def plan_strip(result, style, fig_w_in: float) -> StripPlan | None:
    """The strip to draw for ``result`` (None = no strip)."""
    fs = getattr(result, "features", None)
    cfg = result.config
    if fs is None or fs.n_total == 0 or not cfg.annotations.show_in_plots:
        return None
    lanes = lane_rows(fs)
    size = style.font("annotation")
    # the callout band is reserved when a top-row label is estimated not
    # to fit inside its bar at this figure width (axes ~ figure minus the
    # y-label margin); the draw-time layout makes the final decision
    axes_w = max(fig_w_in - 1.7, 1.0)
    pad = 2 * 3.0 / 72.0
    span = (style.x_max if style.x_max is not None else result.cons_length) \
        - (style.x_min if style.x_min is not None else 0)
    span = max(span, 1)
    bands = []
    for rows, _label, _kind in lanes:
        need = any(
            _text_width_in(f.name, size) + pad
            > (f.end - f.start) / span * axes_w
            for f in rows[0])
        bands.append(need)
    n_rows = sum(len(r) for r, _, _ in lanes)
    units = (n_rows * _ROW_H + (n_rows - len(lanes)) * _ROW_GAP
             + (len(lanes) - 1) * _LANE_GAP + sum(bands) * _BAND_H)
    caption = ""
    n_lines = 0
    if style.feature_caption:
        # wrapped by measured width to a conservative estimate of the
        # axes width (the y-label margin is not known before layout)
        # (fit_strip_caption rewraps to the measured width after layout)
        width = max(1.2, fig_w_in - 2.0)
        lines = _caption_lines(fs, size, width)
        caption, n_lines = "\n".join(lines), len(lines)
    # one layout unit (a bar row) = 2.2 label heights
    bars_in = (units * 2.2 * size + 2.0) / 72.0
    caption_in = (n_lines * 1.25 * size + 4.0) / 72.0 if n_lines else 0.0
    return StripPlan(fs, lanes, bands, caption, bars_in, caption_in)


class _FeatureLabels(Artist):
    """Draw-time label layout (inside -> callout band -> beside -> omit)."""

    def __init__(self, ax, items, size):
        super().__init__()
        self._ax = ax
        self._items = items
        self._size = size
        self.texts = []
        self.leaders = []
        for it in items:
            t = Text(0, 0, it["text"], fontsize=size, color=LABEL_COLOR,
                     ha="center", va="center", clip_on=False)
            t.set_figure(ax.figure)
            t.set_transform(ax.transData)
            ln = Line2D([], [], color=LEADER_COLOR, linewidth=0.5,
                        clip_on=False)
            ln.set_figure(ax.figure)
            ln.set_transform(ax.transData)
            self.texts.append(t)
            self.leaders.append(ln)
        self.placement: list[str] = []  # last layout (tests / QA)

    def draw(self, renderer):
        if not self.get_visible():
            return
        ax = self._ax
        to_px = ax.transData.transform
        from_px = ax.transData.inverted().transform
        x_lo, x_hi = sorted(ax.get_xlim())
        ax_x0, ax_x1 = ax.bbox.x0, ax.bbox.x1
        pad = renderer.points_to_pixels(3.0)
        gap = renderer.points_to_pixels(4.0)
        placement = ["omitted"] * len(self._items)
        callouts: dict = {}  # lane index -> [(idx, cx_px, w_px)]
        for i, it in enumerate(self._items):
            t, ln = self.texts[i], self.leaders[i]
            ln.set_data([], [])
            s, e = max(it["start"], x_lo), min(it["end"], x_hi)
            if e <= s:
                t.set_visible(False)
                continue
            (ps, _), (pe, _) = to_px((s, 0)), to_px((e, 0))
            t.set_visible(True)
            t.set_position(((s + e) / 2, it["y_mid"]))
            t.set_ha("center")
            t.set_va("center")
            w = t.get_window_extent(renderer).width
            if w + 2 * pad <= pe - ps:
                placement[i] = "inside"
                continue
            t.set_visible(False)
            if it["band_y"] is not None:
                callouts.setdefault(it["lane"], []).append(
                    (i, (ps + pe) / 2, w))
            else:
                self._beside(i, ps, pe, w, pad, placement, renderer)
        for _lane, group in callouts.items():
            self._layout_band(group, ax_x0, ax_x1, gap, placement, from_px)
        for i, t in enumerate(self.texts):
            if placement[i] != "omitted":
                t.draw(renderer)
                if placement[i] == "callout":
                    self.leaders[i].draw(renderer)
        self.placement = placement

    def _beside(self, i, ps, pe, w, pad, placement, renderer):
        it = self._items[i]
        to_px = self._ax.transData.transform
        x_lo, x_hi = sorted(self._ax.get_xlim())
        right_lim = to_px((min(it["next_start"], x_hi), 0))[0]
        left_lim = to_px((max(it["prev_end"], x_lo), 0))[0]
        t = self.texts[i]
        from_px = self._ax.transData.inverted().transform
        if pe + pad + w + pad <= right_lim:
            x = from_px((pe + pad, 0))[0]
            t.set_position((x, it["y_mid"]))
            t.set_ha("left")
        elif ps - pad - w - pad >= left_lim:
            x = from_px((ps - pad, 0))[0]
            t.set_position((x, it["y_mid"]))
            t.set_ha("right")
        else:
            return
        t.set_visible(True)
        placement[i] = "beside"

    def _layout_band(self, group, x0, x1, gap, placement, from_px):
        group = sorted(group, key=lambda g: g[1])
        lefts = [cx - w / 2 for _, cx, w in group]
        widths = [w for _, _, w in group]
        for k in range(len(group)):  # push right past the previous label
            lo = x0 if k == 0 else lefts[k - 1] + widths[k - 1] + gap
            lefts[k] = max(lefts[k], lo)
        for k in range(len(group) - 1, -1, -1):  # pull back inside the axes
            hi = x1 if k == len(group) - 1 else lefts[k + 1] - gap
            lefts[k] = min(lefts[k], hi - widths[k])
        for k, (i, cx, w) in enumerate(group):
            ok = lefts[k] >= x0 - 0.5 and lefts[k] + w <= x1 + 0.5
            if k and lefts[k] < lefts[k - 1] + widths[k - 1] + gap - 0.5:
                ok = False
            if not ok:
                continue
            it = self._items[i]
            lx = from_px((lefts[k] + w / 2, 0))[0]
            cxd = from_px((cx, 0))[0]
            t = self.texts[i]
            t.set_position((lx, it["band_y"]))
            t.set_ha("center")
            t.set_va("bottom")
            t.set_visible(True)
            self.leaders[i].set_data([cxd, cxd, lx],
                                     [it["bar_top"], it["band_y"] - 0.12,
                                      it["band_y"] - 0.02])
            placement[i] = "callout"


def draw_strip(ax, plan: StripPlan, style) -> _FeatureLabels:
    """Draw the strip on ``ax`` (shares x with the profile panels)."""
    fs = plan.fs
    colors = feature_colors(fs, style)
    size = style.font("annotation")
    y = 0.0
    yticks, ylabels, items = [], [], []
    for lane_i, ((rows, label, _kind), band) in enumerate(
            zip(plan.lanes, plan.bands)):
        band_y = None
        if band:
            band_y = y - _BAND_H + 0.18
            y -= _BAND_H
        bars_top = y
        for r, row in enumerate(rows):
            for j, f in enumerate(row):
                face, edge, hatch = colors[id(f)]
                coll = ax.broken_barh(
                    [(f.start, f.end - f.start)], (y - _ROW_H, _ROW_H),
                    facecolor=face, edgecolor=edge, hatch=hatch,
                    alpha=style.annotation_alpha,
                    linewidth=style.annotation_border_width,
                )
                if hatch and style.feature_colors == "feature":
                    # quiet hatch: origin cue without hiding the tint.
                    # Hatch colour/width setters exist only in newer
                    # matplotlib (>=3.11 / >=3.10); older versions draw
                    # the hatch in the edge colour, which keeps the cue.
                    if hasattr(coll, "set_hatchcolor"):
                        coll.set_hatchcolor((1, 1, 1, 0.85))
                    if hasattr(coll, "set_hatch_linewidth"):
                        coll.set_hatch_linewidth(0.6)
                items.append({
                    "text": f.name, "start": f.start, "end": f.end,
                    "y_mid": y - _ROW_H / 2,
                    "bar_top": y,
                    "band_y": band_y if r == 0 else None,
                    "lane": lane_i,
                    "prev_end": row[j - 1].end if j else float("-inf"),
                    "next_start": (row[j + 1].start if j + 1 < len(row)
                                   else float("inf")),
                })
            y -= _ROW_H + _ROW_GAP
        y += _ROW_GAP
        yticks.append((bars_top + y) / 2)
        ylabels.append(label)
        if lane_i < len(plan.lanes) - 1:
            y -= _LANE_GAP
    ax.set_ylim(y - 0.05, 0.05)
    ax.set_yticks(yticks, ylabels, fontsize=max(size, 6.5))
    ax.tick_params(axis="y", length=0)
    ax.tick_params(axis="x", which="both", length=0, labelbottom=False)
    for side in ("left", "right", "top", "bottom"):
        ax.spines[side].set_visible(False)
    ax.set_ylabel("")
    labels = _FeatureLabels(ax, items, size)
    labels.set_zorder(5)
    ax.add_artist(labels)
    ax._tescope_feature_labels = labels
    if plan.caption:
        ax.set_title(plan.caption, loc="left", fontsize=size,
                     color=CAPTION_COLOR, pad=3)
    ax._tescope_strip_plan = plan
    return labels


def _caption_lines(fs, size: float, width_in: float,
                   measure=None) -> list[str]:
    lines = _wrap_measured(caption_text(fs), size, width_in, measure)
    if len(lines) > 2:  # narrow axes: the file name stays in the sidecar
        lines = _wrap_measured(caption_text(fs, with_files=False),
                               size, width_in, measure)
    return lines


def _renderer_measure(fig):
    """Text width (inches) as the figure's renderer draws it (hinted
    raster text is a little wider than the outline estimate)."""
    renderer = fig._get_renderer()
    prop = FontProperties()

    def measure(text: str, size: float) -> float:
        p = prop.copy()
        p.set_size(size)
        w, _h, _d = renderer.get_text_width_height_descent(text, p, False)
        return max(w / renderer.points_to_pixels(72.0),
                   _text_width_in(text, size))
    return measure


def fit_strip_caption(fig, style) -> None:
    """Rewrap the strip caption to the width it really has.

    The caption is left-aligned to the strip axes, whose left edge is only
    known after layout (long horizontal y-labels push it right). Run the
    layout once, measure axes-left to figure-right, and rewrap; when the
    caption needs more lines and the figure height is automatic, the
    figure grows by those lines so the strip itself keeps its height.
    Call inside the style's rc context (text is measured in its font)."""
    ax = next((a for a in fig.axes
               if getattr(a, "_tescope_strip_plan", None) is not None), None)
    if ax is None or not ax._tescope_strip_plan.caption:
        return
    plan = ax._tescope_strip_plan
    size = style.font("annotation")
    engine = fig.get_layout_engine()
    try:
        if engine is not None:
            engine.execute(fig)
        fig_w = fig.get_figwidth()
        x0 = ax.get_position().x0 * fig_w
    except Exception:  # noqa: BLE001 - keep the planned wrapping
        return
    try:
        measure = _renderer_measure(fig)
    except Exception:  # noqa: BLE001 - outline estimate only
        measure = _text_width_in
    margin = 0.08
    width = fig_w - x0 - margin
    lines = _caption_lines(plan.fs, size, max(width, 0.3), measure)
    fig_anchor = False
    if len(lines) > 2 or any(measure(ln, size) > width for ln in lines):
        # axes too narrow (long y-labels): start the caption at the
        # figure's left margin instead, using the full figure width; x is
        # in figure coordinates so a later layout pass cannot move it
        fig_anchor = True
        lines = _caption_lines(plan.fs, size, fig_w - 2 * margin, measure)
    old_n = plan.caption.count("\n") + 1
    text = "\n".join(lines)
    if text == plan.caption and not fig_anchor:
        return
    title = ax.set_title(text, loc="left", fontsize=size,
                         color=CAPTION_COLOR, pad=3)
    if fig_anchor:
        title.set_transform(
            blended_transform_factory(fig.transFigure, ax.transAxes)
            + ax.titleOffsetTrans)
        title.set_x(margin / fig_w)
    plan.caption = text
    extra = len(lines) - old_n
    if extra and style.fig_height_cm <= 0:
        fig.set_figheight(fig.get_figheight() + extra * 1.25 * size / 72.0)
        plan.caption_in += extra * 1.25 * size / 72.0
