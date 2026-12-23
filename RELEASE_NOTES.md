# TEscope 0.2.2 — release notes

0.2.2 adds the consensus-feature strip and corrects the problems found by
validation of the published 0.2.1 Windows build and of the 0.2.2 release
candidates on Windows, macOS and Linux. On the offline acceptance inputs,
0.2.2 reproduces the 16 canonical tables of the 0.2.1 acceptance pack
byte for byte; this was checked for those inputs only.

## Added in 0.2.2

- **Consensus-feature strip**: a lane of user-defined or database features
  drawn above profiles and subset comparisons on the consensus axis, with
  readable labels. User-defined features are hatched and labelled as not
  database-verified, and the feature file with its SHA-256 is recorded in
  the figure's provenance sidecar.
- **Figure typography**: font family (Auto plus the fonts the renderer can
  use), bold, italic and text colour; the font actually drawn is reported
  separately from glyph-fallback fonts.

## Corrected since 0.2.1

- **Reopening a project** — every input path in a project file (signal
  tracks, consensus FASTA, feature files, locus-estimate table) is now
  resolved against the project file, and a project's
  `user_features_file` is kept by the GUI. Before, a project with a
  relative FASTA path opened from the GUI could not find its sequence
  and its feature file was dropped.
- **No state leaks between projects** — opening a project discards the
  previous result, locus selection, applied subset, locus filter and
  sort order, and the TE search text. Before, the previous project's
  applied subset could be written into the next project's
  `analysis.yaml`, and a leftover search could block the new project's
  repeat ("repeat.name is required").
- **Locus table** — numeric columns (Length, RM ID, observed bins…)
  sort numerically.
- **Subset comparison plot** — gets the height its panels need at the
  default window size; long track names wrap.
- **SVG and PDF figure export in the packaged builds** — the 0.2.0 and
  0.2.1 installers/bundles lacked the SVG and PDF writers, so these
  exports produced no file and no message (PNG worked; the Python wheel
  was not affected). Every export now ends with a confirmation or an
  error dialog.
- **About dialog** — buttons are no longer clipped.
- **Reference download** — the server certificate is verified with the
  operating system's trust store and, if that fails, with a bundled CA
  bundle (0.2.1 on Windows could fail with "unable to get local issuer
  certificate"). Verification is never disabled. On failure the message
  explains how to install the same file with *Import custom…*.
- New `self-test` (packaged app: `TEscope --self-test <dir>`; wheel:
  `tescope self-test <dir>`) checks the export writers and certificate
  sources; the build pipeline runs it on every packaged executable.
- Documentation rewritten for first-time users of the packaged builds.

## Highlights of the 0.2 line

- **TE metagene analysis** on RepeatMasker consensus coordinates:
  fragment- and strand-aware projection, explicit per-bin copy-support
  denominators, completeness-class comparison, per-copy heatmaps.
- **Loci tab + Locus Inspector**: every analyzed copy is addressable
  (stable coordinate IDs; missing evidence is labeled "unavailable",
  never zero); explicit subset analysis re-aggregates the original
  per-copy values with both denominators always shown.
- **User TE feature files** (template TSV in consensus or genome
  coordinates, BED, GFF3 under their specification conventions;
  amino-acid coordinates rejected) and **upstream per-locus estimate
  import** with declared, enforced semantics (never positional signal;
  totals never summed with unique components). The estimate import is
  validated on schema and synthetic data only.
- Reproducible single-file configurations (schema 2); provenance
  sidecars on every figure export.

## Validation scope

Before release, the source of this version was tested on three systems with
the same offline acceptance inputs (synthetic test data):

| system | what ran | result |
|---|---|---|
| Windows 11 x86_64, Python 3.12 | automated tests; command-line and scripted-GUI analyses; observed GUI checks | tests pass (BAM-dependent tests skipped: pysam was not installed); all canonical tables match; two observed checks failed (slow theme switch with the Loci tab open; Locus Inspector frame 1 px below the work area) |
| Linux x86_64, Python 3.12 | automated tests; command-line and scripted-GUI analyses | tests pass; all canonical tables match |
| macOS arm64, Python 3.12 | the same, on the previous release candidate (GUI table-model speed and UTF-8 handling changed afterwards; analysis code unchanged) | tests pass; all canonical tables match; only start and quit were checked by eye |

Observed GUI checks were carried out by AI agents on remote or virtual
desktops; they are not human usability testing. Packaged builds are tested
separately from the source; the checks done on each packaged build are listed
on the release page.

Builds are **unsigned**: expect SmartScreen / Gatekeeper warnings
(macOS: right-click ▸ Open once).

## Known limitations

- Multimapping ambiguity is inherent to upstream alignment; TEscope
  exposes NH/MAPQ observation classes, it cannot recover true origins.
- Consensus coordinates are annotation-model coordinates; the
  name+length compatibility gate is not sequence-identity proof.
- Consensus positions are interpolated linearly within each
  RepeatMasker hit.
- Scientific interpretation requires the per-bin support tracks; see
  `docs/limitations.md`.
- BAM/CRAM input is unavailable on Windows (pysam has no Windows build).
- On Windows, switching the theme with the Loci tab open can take several
  seconds, and after reopening, the Locus Inspector frame can end 1 px below
  the screen's work area (controls remain visible).
- Python 3.10–3.13 only; packaged builds are x86_64 (Windows, Linux) and
  arm64 (macOS) and are unsigned.

## Verify a download

    sha256sum -c TEscope-<version>-<platform>.<ext>.sha256

Then run the synthetic acceptance pack
(`tescope-acceptance-pack-<version>.tar.gz`): `python verify.py` inside the
unpacked directory, with the `tescope` CLI installed. All canonical
tables must match.

Developer: Hongseok Ha · License: MIT · Citation: `CITATION.cff`
