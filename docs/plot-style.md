# Plot style and figure customization

TEscope's plot style is a **pure rendering layer**: every option below
changes only how figures look. No style setting can alter projected
coordinates, binned values, aggregation, `n_elements`/`n_observations`,
normalization, filtering, feature coordinates or any exported scientific
table — this is pinned by regression tests that render the same analysis
under heavily different styles and compare all result tables.

## Presets

| preset | intent |
|---|---|
| `screen` (default) | comfortable GUI viewing; identical to TEscope's established look — old configs render unchanged |
| `publication` | manuscript-oriented: ~17.8 cm (double-column) width, restrained typography, thinner lines |
| `publication_minimal` | like publication with quieter typography and thinner lines, for dense multi-panel layouts |
| `presentation` | slides/projector: 24 cm width, large type, thick lines; *Reset* also selects the filled representation |
| `high_contrast` | screen width with enlarged type and thick (2.4 pt) lines for low-vision/projector readability |
| `custom` | same base as screen; signals user overrides |

Uncertainty display remains `band: sem` (uncertainty of the mean) or `band: iqr` (per-copy variation, with the 10–90% outer ribbon). A parametric confidence-interval band is deliberately NOT offered: typical TEscope inputs carry n≤2 replicates, where a CI would imply precision the data cannot support — the honest alternatives above are shown instead.

A preset sets defaults; any individual option can be overridden. *Reset
to preset* (GUI) or a fresh `style:` section restores defaults. Figure
widths of ~8.5 cm / ~17.8 cm approximate common single/double journal
columns — no specific journal standard is claimed.

## Series colors, line styles, widths

Each plotted series (a group, or an ungrouped track) is keyed by its
**stable name** — never by row number — and can carry:

- `color`: any hex or named matplotlib color (validated; invalid values
  are rejected with the series named). Explicitly chosen colors are
  **never reassigned** between runs.
- `line_style`: `solid` / `dashed` / `dotted` / `dashdot`
- `line_width`, `alpha`

Unstyled series draw from the selected palette in display order:
`default` (Okabe-Ito, the established TEscope cycle), `colorblind`
(Paul Tol bright), or `grayscale` — which automatically cycles line
styles so gray series stay distinguishable in print. (Palettes are
chosen for color-vision friendliness; no accessibility certification is
claimed.) Stale style entries for series that no longer exist are kept
harmlessly and simply unused.

The SEM uncertainty band keeps its series' color; its opacity is
`band_alpha`. Band visibility remains the existing `plot.show_sem`
switch; the statistics behind it are untouched.

## Typography, titles, legend, axes

All figure text uses the declared family chain **Arial → Liberation
Sans → DejaVu Sans → installed CJK fallbacks → sans-serif**,
identically in the GUI preview, CLI exports, and every style preset.
Hosts without native Arial (typical Linux) render with Liberation Sans
(metrically Arial-compatible) — the declared preference stays Arial,
and SVG exports carry the Arial-first `font-family` metadata (text
remains editable text, `svg.fonttype "none"`). PDF embeds the
*resolved* face as TrueType (`pdf.fonttype 42`): real Arial where
installed, otherwise the first available fallback — a backend
property, documented rather than worked around by rasterizing.

- **Figure-level text appearance** (Style ▸ Text & axes; one setting
  for all figure text — profile, subset comparison, heatmap, feature-lane
  labels, legends, ticks):
  - `font_family`: `""` = **Auto** (the Arial-first chain above). The
    GUI lists the families the figure renderer (matplotlib) can use on
    this computer — not every font the operating system shows. A chosen
    family is placed *first* in the chain, so Korean/CJK glyphs it lacks
    still fall back to the installed CJK families.
  - `font_weight`: `normal` | `bold`; `font_style`: `normal` | `italic`.
  - `text_color`: hex color (`""` = black). Independent of series,
    annotation-lane and heatmap colors; tick *marks* keep their color.
  - Consensus base letters (zoomed sequence track) deliberately keep the
    bundled monospace face and dark letter color for alignment/contrast.
  - **Primary face and glyph fallback.** Figures are drawn with one
    *primary face*: the closest installed face of the first available
    family of the chain (the requested family, if installed). TEscope
    never synthesizes bold or italic — if the family has no such face,
    its closest face is used and the dialog says so. Only characters the
    primary face lacks (e.g. arrows, Korean) are taken from the next
    families of the chain (*per-glyph fallback*); those faces are never
    reported as the figure font.
  - **Missing on another computer**: a saved family that is not installed
    stays in the project unchanged (it is used again where it exists);
    figures render with the next family of the chain and the dialog says
    which.
  - **Installed but not drawable**: raster text (screen and PNG) is drawn
    from glyph *outlines*. Some fonts (e.g. Batang, Gulim, SimSun) also
    carry embedded bitmaps for small sizes, which matplotlib 3.11's raster
    text path does not place — TEscope therefore always loads outlines
    (rc5; rc4 lost all text of the interactive view with Batang). As a
    safeguard, a requested family whose text still cannot be drawn is
    replaced by the chain for screen *and* every export, and the dialog
    and metadata say so — a plot is never left without labels.
  - **Figure metadata** (`.figure.json` → `typography`, schema 3):
    | key | meaning |
    |---|---|
    | `schema` | `3` (rc6); `2` in rc5 sidecars; absent in rc4 sidecars (schema 1) |
    | `requested_family`, `requested_weight`, `requested_style` | as set in Style (`Auto` = TEscope chain) |
    | `declared_chain` | family chain the renderer used, in order |
    | `requested_available` / `requested_drawable` | installed here / drawable by the renderer (null for Auto) |
    | `family_fallback` | `{used, reason}`: the requested family was **not** used at all (not installed / not drawable) |
    | `primary_font` | face used for all text: family/style/weight/file, plus (schema 3) `face_index`, `postscript_name`, `collection_faces` |
    | `resolved_weight`, `resolved_style`, `style_match` | primary face's weight/slant; `style_match.not_available_in_family` lists requested styles the family lacks |
    | `glyph_fallback.candidates` | next faces, used only for characters missing from the primary face |
    | `glyph_fallback.used` | exported figures: each fallback face that actually supplied characters, with the characters and code points |
    | `glyph_fallback.characters_without_glyph` | characters no face of the chain has |
    | `primary_faces_in_figure` | primary face(s) of the figure's text artists |
    | `weight`, `style`, `effective_font`, `fallback_used` | schema-1 names kept for older readers: requested weight/style; `effective_font` = `primary_font`; `fallback_used` = `family_fallback.used` |

    rc4 (schema 1) could name a glyph-fallback face (e.g. Arial Bold
    Italic, which supplied only an arrow) as `effective_font`; schema 2
    fixes this. **Schema 3** (rc6) adds three keys to every face record
    (`primary_font`, `effective_font`, `glyph_fallback.candidates`,
    `glyph_fallback.used`, `primary_faces_in_figure`) and changes no
    existing key: `face_index` (0-based face inside a font collection,
    0 for a plain file), `postscript_name` (the name a PDF export embeds
    as its font resource) and `collection_faces` (faces in the file).
    One collection file holds several families (Windows `batang.ttc`:
    Batang, BatangChe, Gungsuh, GungsuhChe), so `file` alone does not
    identify a face. rc5 (schema 2) matched the file name only and named
    the collection's first face for every face of that file (BatangChe
    reported as Batang); schema-2 records of `.ttc`/`.otc` fonts other
    than the first face are therefore unreliable. Project files are unchanged (`font_family`,
    `font_weight`, `font_style`, `text_color`).
  - **Export portability**: PNG is rasterized from the primary face's
    outlines (fallback faces for their characters). PDF embeds the
    primary face (TrueType) and, for the listed characters, the fallback
    faces. **SVG stores font family
    names only** (editable text, nothing embedded): another computer or
    application renders it with *its* installed fonts, so the requested
    family must be installed there for an identical look — convert text
    to outlines in an editor, or use PDF, when exact appearance matters.
  - Fonts are never downloaded or bundled by TEscope; a newly installed
    font appears after matplotlib's font cache is rebuilt (delete
    `~/.cache/matplotlib/fontlist*.json`, or the platform equivalent).
  - Old projects without these keys render exactly as before; **Reset to
    preset** restores Auto / normal / normal / default color.
- Font sizes (pt; 0 = preset default): `title_size`, `label_size`,
  `tick_size`, `legend_size`, `annotation_size`. System fonts only —
  nothing is bundled; missing families fall back predictably (DejaVu
  Sans primary, host-installed CJK-capable fallbacks for non-Latin
  labels).
- `title`, `x_label`, `y_label` override presentation text; defaults
  keep TEscope's semantics (repeat/assembly/copy counts). TEscope never
  invents biological titles.
- Legend (overlay view): `show_legend`, `legend_position` ∈ best /
  upper right (default) / upper left / lower right / lower left /
  outside right. The outside position exports with a tight bounding box
  so it is never clipped.
- `show_grid` + `grid_alpha`.
- **Display limits** `y_min`/`y_max` (signal panels) and `x_min`/`x_max`
  (consensus view window, bp) are *view windows only*: the underlying
  data and all exported tables keep the full range. Analytical
  restriction is what the `filters:` section does — the two are
  deliberately separate.

## Figure size

`fig_width_cm` / `fig_height_cm` in centimetres; 0 means automatic
(width from preset; height scales with panel count, annotation lanes
included). Saved dimensions reproduce exactly.

## Annotation lane style

`annotation_alpha`, `annotation_border_width`, `annotation_size`, and
lane colors (`database_lane_color`, `user_lane_color`). Origin always
stays visible: the user-defined lane keeps its hatch and both lanes keep
their labels regardless of chosen colors, and styling can never move a
feature — coordinates come from the feature records alone.

### Consensus-feature strip

When features are attached and `annotations.show_in_plots` is true, a
strip is drawn above the profile panels of the stacked/overlay figure,
the locus-subset comparison (Loci tab) and the fragment-comparison
figure — in the live GUI and in PNG/SVG/PDF exports alike. The strip
shares the profile x axis, so each bar covers exactly its `[start, end)`
consensus interval; GUI zoom and pan move it with the profiles.

- `feature_colors`: `feature` (default) gives each feature its own quiet
  tint (Okabe-Ito hues mixed with white, assigned in consensus order
  within a lane); `lane` uses one color per origin lane (the lane colors
  above). Labels and intervals always come from the feature records —
  no feature name or coordinate is built into TEscope.
- Labels are laid out when the figure is drawn: inside the bar when the
  rendered text fits; otherwise in a callout band above the lane with a
  thin leader line; otherwise beside the bar in free space. A label that
  fits nowhere is omitted rather than clipped or overlapped (its full
  name is in `features.tsv` and the figure sidecar).
- Abutting features share one row; only overlapping intervals stack.
- `feature_caption` (default on) prints a provenance line above the
  strip: the lane origin ("user-defined features, not
  database-verified", or the database record and its compatibility
  check), the imported file name and a shared `source` value. The
  caption is wrapped after layout to the measured space between the
  strip's left edge and the figure's right edge; when that space is too
  narrow (long horizontal y-labels) it starts at the figure's left
  margin instead. When more than two lines would be needed, the file
  name is left to the sidecar.
- Strip height is set from the annotation font size, so labels keep
  their size at any figure width; automatic figure heights grow by the
  strip height, an explicit `fig_height_cm` is honored as given.

Every figure sidecar (`*.figure.json`) carries `feature_provenance`:
each displayed feature with its lane, the database record provenance,
and for imported files their path, SHA-256, format, declared reference
and header comment lines. The strip is display only — it changes no
value, selection, support count or table.

## Heatmap

`heatmap_cmap` from a curated list (viridis, magma, cividis, Greys,
RdBu_r, coolwarm), optional `heatmap_vmin`/`heatmap_vmax`, and
`heatmap_colorbar`. **Color limits are display-only — they are not
normalization**; the underlying per-copy matrix is never rescaled.

## Export

Formats: **SVG and PDF (true vector — never silently rasterized)**,
PNG and TIFF (raster; DPI applies, e.g. 300/600/custom via `plot.dpi`).
DPI is meaningless for vector output and ignored there. Convenience
combinations: vector = `[pdf, svg]`; high-res raster = `[png, tiff]` at
600 dpi; screen = `[png]` at 150 dpi.

## Signal representation

Fills, smoothing, distribution ribbons, mapping views, fragment panels
and heatmap sorting are documented in
[signal-representation.md](signal-representation.md) — all display-layer,
with canonical outputs untouched (smoothing/quantiles export as
separately labeled files; mapping classes are analysis options).

## Reproducibility

Everything above serializes in the config's `style:` section; a
GUI-styled figure reproduces headlessly with `tescope run analysis.yaml`
(and `--style-preset <name>` as a quick override; all presets except `custom`). Configs
without a `style:` section keep working and render exactly as before.

## Example

```yaml
# synthetic/demo labels only
style:
  preset: publication
  palette: colorblind
  fig_width_cm: 17.8
  series:
    control:  {color: "#4477AA"}
    treated:  {color: "#EE6677", line_style: dashed}
    signal_c: {line_width: 2.0, alpha: 0.8}
  show_grid: true
  grid_alpha: 0.25
  legend_position: outside right
  y_min: 0
  title: "Demo figure (synthetic data)"
  heatmap_cmap: magma
```
