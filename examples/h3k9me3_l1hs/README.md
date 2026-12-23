# Real-data example: H3K9me3 × L1HS (hg38)

Public data: ENCODE experiment ENCSR000APE (K562) — H3K9me3 fold change
over control (bigWig ENCFF601JGK) and replicated peaks (ENCFF963GZJ),
profiled across the 1,661 hg38 RepeatMasker L1HS records. Units are
ENCODE's upstream-normalized fold change; TEscope reports per-copy means
with per-bin copy support (`n_elements`).

The ENCODE files and the UCSC RepeatMasker annotation are **not
redistributed** here. `fetch_data.sh` downloads the two ENCODE files
from encodeproject.org and checks their MD5 sums; TEscope downloads the
hg38 annotation from UCSC on first use
(`hg38.fa.out.gz`, md5 `820796b72974d077281b3386c4fb8295` at the time
the canonical outputs were produced; recorded in `outputs/qc.tsv`).

| file | purpose |
|---|---|
| `fetch_data.sh` | download + checksum the two ENCODE inputs into `data/` |
| `h3k9me3_l1hs_all.yaml` | configuration: all 1,661 L1HS records |
| `h3k9me3_l1hs_subset.yaml` | same analysis with the 20-locus subset applied (the state shown in the manuscript figure) |
| `select_demo_loci.py` | the documented subset criterion: the 20 full-length copies with the highest mean fold change over observed bins. **Exploratory** — chosen to demonstrate the subset workflow, enriched by construction, not a biological finding |
| `demo_selection.yaml` | the resulting locus list (importable in the Loci tab) |
| `outputs/` | canonical output tables (and the app-rendered profile figures) for the all-copies analysis; these are the tables underlying the manuscript figure |
| `figure/` | capture and composition code for the manuscript figure |

## Reproduce in the desktop application (no command line)

This is real public data. The synthetic acceptance pack of the release
(its own `QUICKSTART.md`) is a separate, simulated example; do not mix
the two.

*Pending validation:* no person and no interactive agent session has
yet followed this desktop path end to end on the real ENCODE data. A
scripted run of the published 0.2.1 Linux bundle (synthetic keyboard
and mouse input on Rocky Linux 10.1) opened `h3k9me3_l1hs_subset.yaml`,
ran it, showed the subset comparison, exported a PNG and saved the
project. The expected values below come from the canonical tables in
`outputs/`, which were produced with the command line from the same
configuration.

**1. Get the inputs.** Download the two ENCODE files with a web browser
into a new folder `data` next to this README (keep the file names). The
ENCODE portal may first ask you to confirm in the browser that you are
a person.

- https://www.encodeproject.org/files/ENCFF601JGK/@@download/ENCFF601JGK.bigWig
  (about 1 GB; MD5 `a893ae9a929c36457c6386f4a6475a84`)
- https://www.encodeproject.org/files/ENCFF963GZJ/@@download/ENCFF963GZJ.bed.gz
  (MD5 `8e71cfdb547cdb5057d99d12d7be3ba6`)

Check both files before use. Windows PowerShell:
`Get-FileHash data\ENCFF601JGK.bigWig -Algorithm MD5`;
macOS: `md5 data/ENCFF601JGK.bigWig`; Linux: `md5sum data/*`.

**2. Install the hg38 annotation once.** *Reference genome* ▸ `hg38` ▸
**Download annotation**, or download
https://hgdownload.soe.ucsc.edu/goldenPath/hg38/bigZips/hg38.fa.out.gz
in a browser and use **Import custom…** (see `docs/installation.md`).
The canonical outputs used the file with MD5
`820796b72974d077281b3386c4fb8295`; UCSC may update the file, and a
different snapshot can change the counts below. The QC tab and the
exported `qc.tsv` record the MD5 of the annotation actually used.

**3. Open the project.** **File ▸ Open project…** ▸
`h3k9me3_l1hs_subset.yaml` (this folder). Paths in the project are
relative to the project file, so it finds `data/…` wherever you
unpacked this folder. The project selects `hg38`, repeat `L1HS`, the
two ENCODE tracks, bin size 50 bp, and an applied 20-locus subset.
`h3k9me3_l1hs_all.yaml` is the same analysis without the subset.

**4. Run and inspect.** Press **Run analysis**. Expected, from
`outputs/qc.tsv` and `outputs/profile_H3K9me3_fold_change.tsv`:

| what | expected |
|---|---|
| L1HS records in the annotation (number next to `L1HS` in the repeat list) | 1,686 |
| records excluded because their consensus coordinates extend beyond the 6,155-bp model (QC *warnings*, warning 1) | 25 |
| analyzed L1HS records (QC: *All copies*; status bar "1,661/1,661 copies analyzed") | 1,661 (none removed by the copy filters) |
| completeness classes | 321 full-length, 803 5′-truncated, 148 3′-truncated, 389 internal |
| consensus model, bins | 6,155 bp, 124 bins of 50 bp |
| copies supporting a bin of the fold-change profile (`n_elements`) | 74 to 1,062 |
| analyzed copies on sequences absent from the bigWig (QC warning 2: alternate-haplotype contigs and one unplaced contig) | 44; they stay among the 1,661 but contribute no fold-change data |
| QC *max elements per bin* (geometric support over all 1,661 copies) | 1,096 |
| *Loci* tab, applied subset | n = 20 against the eligible N = 1,661, both in the legend |

*Profile* tab ▸ view **fragments** shows the completeness-class
metagene; the *Loci* tab shows the restored subset comparison. Read
the analyzed number from the QC tab or the status bar, not from the
repeat list: the list counts all 1,686 annotation records, and the
analysis then excludes the 25 records whose consensus coordinates run
past the end of the 6,155-bp model and reports them in the QC
warnings. The two support maxima also differ for a stated reason: QC
*max elements per bin* (1,096) counts every analyzed copy whose
footprint covers a bin, whereas the profile's `n_elements` (1,062)
counts only copies on sequences present in the bigWig. Both maxima lie
in the same bin (6,100–6,150 bp), which 34 of the 44 copies without
fold-change data cover.

**5. Save and reopen.** **File ▸ Save project…** under a new name in
this folder (so that the relative `data/…` paths stay valid). Quit
TEscope, start it again, **File ▸ Open project…** ▸ the saved file, and
check that bin size 50 bp, both tracks and the applied 20-locus subset
are restored before you press **Run analysis** again.

**6. Export.** **Export figure…** writes PNG, SVG or PDF (PDF and SVG are
vector formats) together with a `.figure.json` provenance file;
**Export data…** writes the result tables and the configuration that
produced them. In the packaged 0.2.0 and 0.2.1 builds SVG and PDF
export wrote no file (see the release notes); use PNG there, or a
later version. Compare the exported `loci.tsv` and `profile_*.tsv`
with the files of the same name in `outputs/`; `qc.tsv` differs in the
two input-file path rows (see below). *Pending validation:* agreement
of tables exported from a desktop run with `outputs/` has not yet been
checked.

The 20-locus subset is exploratory: it was chosen by signal level to
demonstrate the workflow, so its elevated profile is expected by
construction and is not a biological finding.

## Reproduce on the command line

Run from this directory (paths in the configurations are relative to it):

```bash
./fetch_data.sh
tescope run h3k9me3_l1hs_all.yaml        # writes results/all/
python select_demo_loci.py results/all demo_selection.regenerated.yaml
tescope run h3k9me3_l1hs_subset.yaml     # writes results/subset/
```

The output tables regenerate byte-identically for the same TEscope
version and annotation snapshot; compare with `outputs/`:

```bash
for f in outputs/*.tsv; do
  case "$f" in
    *qc.tsv) continue ;;                                    # see below
    *subset_*) cmp "$f" "results/subset/$(basename "$f")" ;;
    *) cmp "$f" "results/all/$(basename "$f")" ;;
  esac
done
```

`qc.tsv` records the absolute paths of the input files on the machine
that ran the analysis, so its two `file` rows differ between machines
(here they are given relative to this directory); every other row is
reproducible.

Figure panels (needs a display; unedited `QWidget.grab()` captures of
the running application, then side-by-side composition):

```bash
python figure/capture_figure_panels.py figure/out
python figure/compose_figure.py figure/out figure/out   # needs Pillow and a bold sans-serif TTF (FIGURE_FONT=/path/to/font.ttf)
```

Interpretation caveats: see `../../docs/limitations.md` (multimapping is
decided upstream; coordinates are annotation-model coordinates; read
profiles together with their copy-support tracks).
