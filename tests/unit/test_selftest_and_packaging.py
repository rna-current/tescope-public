"""Self-test of an installation + guards on the PyInstaller spec.

The frozen 0.2.1 bundles lacked matplotlib's SVG/PDF backends (export
failed silently) and had no CA bundle; the spec must keep naming them.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tescope.selftest import main_from_argv, run_selftest

SPEC = Path(__file__).resolve().parents[2] / "packaging" / "tescope-gui.spec"


def test_selftest_writes_all_export_formats(tmp_path):
    rc = run_selftest(str(tmp_path))
    rep = json.loads((tmp_path / "selftest.json").read_text(encoding="utf-8"))
    assert rc == 0 and rep["ok"] is True
    for fmt in ("png", "svg", "pdf"):
        assert rep["checks"][f"export_{fmt}"]["ok"], fmt
        assert (tmp_path / f"selftest_figure.{fmt}").stat().st_size > 0
    assert (tmp_path / "selftest_figure.svg").read_text(encoding="utf-8").lstrip().startswith("<?xml")
    assert (tmp_path / "selftest_figure.pdf").read_bytes().startswith(b"%PDF")
    tls = rep["checks"]["tls_trust_sources"]
    assert tls["ok"] and tls["certifi_bundle_exists"] and tls["truststore_importable"]
    assert "https_reference_server" not in rep["checks"]  # no network unless asked


def test_selftest_argv_parsing(tmp_path):
    assert main_from_argv([]) is None
    assert main_from_argv(["--self-test"]) == 2
    assert main_from_argv(["--self-test", str(tmp_path)]) == 0


def test_spec_bundles_export_backends_and_trust_packages():
    if not SPEC.exists():  # installed-wheel test runs have no packaging dir
        import pytest

        pytest.skip("packaging spec not present")
    text = SPEC.read_text(encoding="utf-8")
    for needed in ("matplotlib.backends.backend_svg",
                   "matplotlib.backends.backend_pdf",
                   '"truststore"', '"certifi"',
                   'collect_data_files("certifi")'):
        assert needed in text, needed


# --------------------------------------------------------------- D02 (BAM)
WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "package-apps.yml"


def test_spec_and_workflow_bundle_pysam_off_windows():
    """0.2.2rc2 Linux shipped without pysam: the build env lacked [bam]."""
    if not SPEC.exists() or not WORKFLOW.exists():
        pytest.skip("packaging files not present")
    spec = SPEC.read_text(encoding="utf-8")
    assert 'collect_submodules("pysam")' in spec
    assert "collect_dynamic_libs(\"pysam\")" in spec
    wf = WORKFLOW.read_text(encoding="utf-8")
    assert "uv sync --extra gui --extra bam" in wf


def test_selftest_bam_check_windows_not_applicable(tmp_path):
    from tescope.selftest import check_bam

    e = check_bam(tmp_path, frozen=True, platform="win32")
    assert e["ok"] and not e["required"] and "not applicable" in e["status"]


def test_selftest_bam_check_reads_nh_classes(tmp_path):
    pytest.importorskip("pysam")
    from tescope.selftest import check_bam

    e = check_bam(tmp_path, frozen=True, platform="linux")
    assert e["required"] and e["ok"], e
    assert e["coverage_sums"] == {"all": 100.0, "unique": 50.0, "multi": 50.0}


def test_selftest_bam_failure_is_fatal_only_when_frozen(tmp_path, monkeypatch):
    import tescope.core.tracks.bam as bam
    from tescope.selftest import check_bam

    monkeypatch.setattr(bam, "pysam", None)
    monkeypatch.setattr(bam, "PYSAM_IMPORT_ERROR", "ImportError: simulated")
    frozen = check_bam(tmp_path, frozen=True, platform="linux")
    assert frozen["required"] and not frozen["ok"]
    assert "simulated" in frozen["error"]
    wheel = check_bam(tmp_path, frozen=False, platform="linux")
    assert not wheel["required"] and not wheel["ok"]


@pytest.mark.parametrize("frozen,platform,must,must_not", [
    (True, "linux", "packaged TEscope build", "pip install"),
    (False, "linux", "pip install 'tescope[bam]'", "packaged"),
    (True, "win32", "not supported on Windows", "pip install"),
    (False, "win32", "not supported on Windows", "packaged"),
    (True, "darwin", "packaged TEscope build", "Windows"),
])
def test_missing_pysam_message_fits_platform(frozen, platform, must, must_not):
    from tescope.core.tracks.bam import bam_unavailable_message

    msg = bam_unavailable_message(frozen=frozen, platform=platform,
                                  import_error="ImportError: x")
    assert must in msg and must_not not in msg
    assert "[pysam import: ImportError: x]" in msg
