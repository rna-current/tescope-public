# Troubleshooting

## "Reference annotation for X is not yet downloaded"

Run `tescope reference fetch <assembly>` (CLI) or click *Download
annotation* (GUI). One-time, ~80–120 s per assembly on a fast connection;
cached permanently (~250–290 MB per assembly).

## "Download failed … CERTIFICATE_VERIFY_FAILED" / reference installation failed

TEscope verifies the server certificate with the operating system's
trust store and, if that fails, with its bundled CA bundle; verification
is never switched off. (Versions up to 0.2.1 used only the certificates
already present in the Windows store, which made the download fail on
some Windows machines although browsers worked.) If both sources reject
the certificate, the usual causes are a TLS-inspecting proxy or security
product whose CA certificate is not installed for your user, or a wrong
system clock.

You do not need the built-in downloader: download
`https://hgdownload.soe.ucsc.edu/goldenPath/<assembly>/bigZips/<assembly>.fa.out.gz`
with a web browser and install it with **Import custom…** (GUI) or
`tescope reference add --assembly <assembly> --repeatmasker <file>`.
The result is identical; the file's MD5 is recorded in the provenance.
`tescope self-test <dir> --network` (or `TEscope --self-test <dir>
--network` for the packaged app) reports which certificate source
worked.

## A figure export does nothing / "SVG export failed"

Every export now ends with either a confirmation or an error dialog.
Packaged builds 0.2.0–0.2.1 lacked the SVG and PDF writers, so *Export
figure…* with SVG or PDF produced no file and no message there (PNG
worked); update to 0.2.2 or later. In the save dialog, the file-name
extension you type (`.png`, `.svg`, `.pdf`) wins over the selected file
type.

## A project opens but "repeat … is not in the installed annotation"

The project's assembly is not installed on this machine, or the repeat
name does not exist in it. Install/import the annotation (the synthetic
`demo` assembly of the acceptance pack: *Import custom…* ▸
`inputs/demo.fa.out` ▸ name `demo`), then open the project again.

## "Could not load the Qt platform plugin xcb" (Linux GUI)

Your system is missing Qt's X11 runtime libraries. Install
`libxcb-cursor0 libxkbcommon-x11-0 libxcb-icccm4 libxcb-keysyms1
libxcb-image0 libxcb-render-util0` (Debian/Ubuntu) or the equivalent
`xcb-util-*`/`libxkbcommon-x11` RPMs. The CLI does not need any of this.

## "Track ... shares no chromosomes with the selected TE copies"

The track's chromosome names have no overlap with the copies selected on
the chosen assembly. Causes, in order of likelihood: the track was made on
a different assembly; the track covers only chromosomes where no selected
copy resides (e.g. a single-chromosome bigWig combined with a strict
completeness filter); a naming scheme TEscope refuses to guess
(`scaffold_1` etc.). TEscope reconciles `chr1`↔`1` and `chrM`↔`MT`
automatically (disable with `chrom_alias: false`); anything ambiguous is
reported, never guessed.

## "BAM index missing"

Sort and index the file (`samtools sort` + `samtools index`), or enable
automatic indexing (`create_index`). BAM support requires the `[bam]`
extra for a wheel installation; the packaged Linux and macOS builds include
it. BAM input is unavailable on Windows (convert to bigWig coverage).

## "BAM/CRAM support is missing from this packaged TEscope build"

The packaged app could not load its BAM reader. This is a packaging defect
(seen in the private 0.2.2rc2 Linux candidate); please report it together
with the bracketed `[pysam import: …]` detail. `TEscope --self-test <dir>`
records the same check in `selftest.json` under `bam`.

## "Reference annotation '…' is not installed on this computer"

A project names an assembly this computer does not have. TEscope selects
that name (marked "not installed"), clears the repeat selection and refuses
to run; it never falls back to another installed assembly. For a built-in
assembly use **Download annotation**; for a custom one use
**Import custom…** with the same RepeatMasker file and exactly the name in
the project. The project's repeat is selected again after the import.

## License, citation or help does not open in another application

**Help ▸ About** shows these documents inside TEscope with **Copy all**;
**Open in default app** is optional. On Windows a `.cff` citation file has
no default application unless you choose one.

## "N hits excluded: consensus coordinates exceed the model length"

Not an error. Real RepeatMasker annotations contain rare artifact hits
whose consensus coordinates imply a longer model than the family mode
(e.g. 25 of 1,686 hg38 L1HS hits). Projecting them would distort the last
bin, so they are excluded and counted. See docs/concepts.md,
"Consensus model length".

## "No TE annotations satisfy the current filters"

Your filter combination removed every copy. The GUI filter panel and the
CLI output show per-step counts — relax the step that drops to zero.

## Profile looks empty / near zero

Check `n_observations` in the profile table and the QC tab: your signal
may simply have no data on the selected copies (common for
transcriptome-focused data over intergenic TE copies), or all copies with
signal live on chromosomes absent from the track (see the "copies
skipped" QC line).

## The plot disappeared after I changed the reference/TE, or a run failed

Intended (since 0.2.2rc4). A figure is shown only while it belongs to
the inputs on the left: choosing another reference assembly or TE,
opening a project, or a failed/refused run (e.g. a feature file declaring
another consensus model) clears it and disables Export figure/data,
Export heatmap, Style and sequence export. Run analysis again to get a
result for the current settings. Changing only presentation (view, axis,
normalisation, SEM, replicates, Style) keeps the result.

## "Export the shown result?" when exporting

The filters, tracks, features or sequence settings on the left were
edited after the shown result was computed. **Cancel** and Run analysis
to export results for the current settings, or **Yes** to export the
shown result — its files then carry the settings that produced it
(`analysis.yaml`, `.figure.json`), not the edited ones.

## Left-panel values cut off at the right edge

Fixed in 0.2.2rc4: the left panel's minimum width now follows its
content (fonts, display scaling, long paths) plus the scrollbar. If text
still appears cut, report the window size, display scaling and a
screenshot.

## Window or Style dialog larger than the screen (high display scaling)

Fixed in 0.2.2rc6. At 150 % scaling a 1920×1080 screen offers only about
1280×690 logical pixels. The Profile and Loci control rows now continue
on a second line when the window is narrow (labels are never cut), the
main window and the Style dialog open within the screen's available
area, and they shrink when moved to a smaller screen or when the
resolution or scaling changes. The main window needs at least about
820×400 logical pixels (more with larger desktop fonts); the smallest
screen checked is 1366×768 at 125 % (1093×582 logical pixels). Neither
splitter pane can be collapsed, so Run and the export buttons stay
reachable. If a control is still cut off or off screen, report the
screen resolution, scaling, window state (maximized or not) and a
screenshot.

## Linux: title bar hidden under a desktop panel

Some Linux desktop panels sit on a screen edge without reserving that
space (no `_NET_WM_STRUT`), so the window manager reports the whole
screen as usable. Since 0.2.2rc7, TEscope (X11 only) keeps its windows
clear of any full-length edge panel that does not reserve space; small
docks and launchers, which usually hide themselves, are not avoided. A
maximized window is placed by the window manager itself. If the panel
can be set to reserve its space, that fixes this for every application.

## A saved figure font is "not installed here"

The project asks for a font family this computer lacks. TEscope keeps
the request, renders with the next family of the Arial-first chain, shows
the effective face in Style ▸ Text & axes and records both in
`.figure.json` (`typography`). Install the family (then rebuild
matplotlib's font cache) or pick another one. SVG exports store only
font names, so they look different wherever that family is missing.

## Non-Latin characters in figure labels show as boxes

Publication figures use DejaVu Sans with a fallback list of common
CJK-capable families (Noto Sans KR/CJK, Malgun Gothic, Hiragino, ...).
Boxes mean no listed family is installed — install one (e.g.
`google-noto-sans-kr-fonts` / `fonts-noto-cjk`). If the font IS installed
but boxes persist, matplotlib's font cache predates it: delete
`~/.cache/matplotlib/fontlist*.json` and rerun.

## Large BED/site files are slow to load

Interval and point tracks are held in memory (a 10.6M-line BED loads in
~19 s and ~3 GB RAM). Pre-filter site lists to the chromosomes or regions
of interest, or use bigWig for dense genome-wide signal.

## GUI starts but the reference dropdown shows "(not downloaded)"

That label is informational: select the assembly and click *Download
annotation*. If a download fails mid-way, simply retry — partial files
are never installed (atomic writes).

## Where is my reference cache?

`TESCOPE_CACHE_DIR` if set; otherwise the platform cache dir
(`~/.cache/tescope` on Linux, `~/Library/Caches/tescope` on macOS,
`%LOCALAPPDATA%\tescope\Cache` on Windows). `tescope reference list`
prints it. Removal: `tescope reference remove <assembly>`.
