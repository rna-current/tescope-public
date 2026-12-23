"""Runtime self-test of an installed or FROZEN TEscope.

Run as ``TEscope --self-test <dir>`` (packaged app) or
``tescope self-test <dir>`` (CLI). It checks the two things that broke
in frozen builds without any test noticing:

* figure export backends — PNG, SVG and PDF are written through
  matplotlib exactly as the export dialogs do (0.2.1 bundles lacked the
  SVG/PDF backends, so those exports failed silently);
* BAM/CRAM reading — a two-read, software-test-only BAM is written,
  indexed and read back through TEscope's own coverage track with the
  all/unique/multi (NH) classes. Required for frozen Linux/macOS builds
  (the 0.2.2rc2 Linux bundle shipped without pysam, D02); reported as not
  applicable on Windows, and informational for source/wheel installs
  where the [bam] extra is optional;
* TLS trust sources — which verifying certificate sources are usable
  (operating-system store, bundled CA bundle); with ``--network`` one
  verified HTTPS request to the reference server is made as well.

Writes ``selftest.json`` into the directory and returns 0 only if every
check passed. No analysis is run and no user data is touched.
"""

from __future__ import annotations

import json
import platform
import sys
import traceback
from pathlib import Path

NETWORK_URL = "https://hgdownload.soe.ucsc.edu/goldenPath/hg38/bigZips/hg38.chrom.sizes"


def run_selftest(out_dir: str, network: bool = False) -> int:
    from . import __version__

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {
        "tescope_version": __version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "frozen": bool(getattr(sys, "frozen", False)),
        "checks": {},
    }
    ok = True

    # -- figure export backends -------------------------------------------
    try:
        from matplotlib.figure import Figure

        fig = Figure(figsize=(4, 2.5))
        ax = fig.subplots()
        ax.plot([0, 1, 2, 3], [0.2, 0.9, 0.4, 0.6])
        ax.set_xlabel("consensus position (bp)")
    except Exception:  # noqa: BLE001
        fig = None
        report["checks"]["figure"] = {"ok": False, "error": traceback.format_exc()}
        ok = False
    for fmt in ("png", "svg", "pdf"):
        target = out / f"selftest_figure.{fmt}"
        entry: dict = {"ok": False}
        try:
            if fig is None:
                raise RuntimeError("no figure")
            fig.savefig(target, format=fmt)
            entry = {"ok": target.stat().st_size > 0, "bytes": target.stat().st_size}
        except Exception as e:  # noqa: BLE001
            entry = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        ok = ok and entry["ok"]
        report["checks"][f"export_{fmt}"] = entry

    # -- BAM/CRAM ----------------------------------------------------------
    entry = check_bam(out)
    report["checks"]["bam"] = entry
    if entry.get("required"):
        ok = ok and entry["ok"]

    # -- TLS trust sources --------------------------------------------------
    try:
        from .core.net import TrustReport, trust_sources, urlopen_verified

        labels = [label for label, _ in trust_sources()]
        entry = {"ok": bool(labels), "sources": labels}
        try:
            import certifi

            entry["certifi_bundle_exists"] = Path(certifi.where()).is_file()
            entry["ok"] = entry["ok"] and entry["certifi_bundle_exists"]
        except Exception as e:  # noqa: BLE001
            entry["certifi_error"] = f"{type(e).__name__}: {e}"
            entry["ok"] = False
        try:
            import truststore  # noqa: F401

            entry["truststore_importable"] = True
        except Exception as e:  # noqa: BLE001
            entry["truststore_importable"] = False
            entry["truststore_error"] = f"{type(e).__name__}: {e}"
            entry["ok"] = False
        report["checks"]["tls_trust_sources"] = entry
        ok = ok and entry["ok"]
        if network:
            tr = TrustReport()
            try:
                with urlopen_verified(NETWORK_URL, timeout=60, report=tr) as resp:
                    n = len(resp.read(4096))
                net = {"ok": n > 0, "url": NETWORK_URL, "verified_by": tr.source,
                       "sources_that_failed_verification": tr.failed}
            except Exception as e:  # noqa: BLE001
                net = {"ok": False, "url": NETWORK_URL,
                       "error": f"{type(e).__name__}: {e}",
                       "sources_that_failed_verification": tr.failed}
            report["checks"]["https_reference_server"] = net
            ok = ok and net["ok"]
    except Exception:  # noqa: BLE001
        report["checks"]["tls_trust_sources"] = {
            "ok": False, "error": traceback.format_exc()}
        ok = False

    report["ok"] = ok
    (out / "selftest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if ok else 1


def check_bam(out: Path, *, frozen: bool | None = None,
              platform: str | None = None) -> dict:
    """Write, index and read back a tiny BAM through BamCoverageTrack."""
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    platform = sys.platform if platform is None else platform
    if platform.startswith("win"):
        return {"ok": True, "required": False,
                "status": "not applicable: BAM/CRAM is unsupported on Windows"}
    entry: dict = {"ok": False, "required": frozen}
    try:
        from .core.tracks.bam import PYSAM_IMPORT_ERROR, bam_available

        if not bam_available():
            entry["error"] = f"pysam unavailable: {PYSAM_IMPORT_ERROR}"
            return entry
        import pysam

        from .core.tracks.bam import open_bam_coverage

        entry["pysam_version"] = pysam.__version__
        path = out / "selftest_reads.bam"
        header = {"HD": {"VN": "1.6", "SO": "coordinate"},
                  "SQ": [{"SN": "chrS", "LN": 1000}]}
        with pysam.AlignmentFile(str(path), "wb", header=header) as bam:
            for name, pos, nh in (("u1", 100, 1), ("m1", 120, 3)):
                a = pysam.AlignedSegment(bam.header)
                a.query_name = name
                a.query_sequence = "A" * 50
                a.flag = 0
                a.reference_id = 0
                a.reference_start = pos
                a.mapping_quality = 60
                a.cigarstring = "50M"
                a.query_qualities = pysam.qualitystring_to_array("I" * 50)
                a.set_tag("NH", nh)
                bam.write(a)
        pysam.index(str(path))
        sums = {}
        for cls in ("all", "unique", "multi"):
            t = open_bam_coverage(str(path), mapping_class=cls)
            try:
                sums[cls] = float(t.values("chrS", 0, 1000).sum())
            finally:
                t.close()
        entry["coverage_sums"] = sums
        entry["ok"] = sums == {"all": 100.0, "unique": 50.0, "multi": 50.0}
    except Exception:  # noqa: BLE001
        entry["error"] = traceback.format_exc()
    return entry


def main_from_argv(argv: list[str]) -> int | None:
    """Handle ``--self-test <dir> [--network]``; None when not requested."""
    if "--self-test" not in argv:
        return None
    i = argv.index("--self-test")
    if i + 1 >= len(argv):
        return 2
    return run_selftest(argv[i + 1], network="--network" in argv)
