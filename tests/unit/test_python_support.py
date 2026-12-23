"""MAC-01: the supported Python range is explicit and installable.

On macOS, ``uv sync --frozen --extra gui --extra bam`` with no interpreter
pin picked Python 3.15; pybigtools 0.3.0 (a core dependency) has no wheel
there and its PyO3 0.22 sdist did not build. The project now declares an
upper bound and pins a validated default interpreter. These checks keep
the declarations consistent with each other and with the wheels that the
lockfile actually offers for every supported version and OS.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    tomllib = pytest.importorskip("tomli")

from packaging.specifiers import SpecifierSet
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[2]
OSES = ("linux", "macos", "windows")


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _lock() -> dict:
    return tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))


def _spec() -> SpecifierSet:
    return SpecifierSet(_pyproject()["project"]["requires-python"])


def _supported_minors() -> list[str]:
    spec = _spec()
    return [f"3.{m}" for m in range(8, 20) if Version(f"3.{m}.0") in spec]


def test_requires_python_has_an_upper_bound():
    spec = _spec()
    assert any(s.operator == "<" for s in spec), spec
    assert Version("3.15.0") not in spec
    assert Version("3.14.0") not in spec
    assert _supported_minors() == ["3.10", "3.11", "3.12", "3.13"]


def test_lockfile_matches_pyproject():
    assert SpecifierSet(_lock()["requires-python"]) == _spec()


def test_default_interpreter_pin_is_supported():
    pin = (ROOT / ".python-version").read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"3\.\d+", pin), pin
    assert Version(pin + ".0") in _spec()
    assert pin == "3.12"  # the version validated on Linux, Windows and macOS


def test_classifiers_list_exactly_the_supported_versions():
    classifiers = _pyproject()["project"]["classifiers"]
    listed = sorted(
        c.rsplit(" :: ", 1)[1] for c in classifiers
        if re.fullmatch(r"Programming Language :: Python :: 3\.\d+", c))
    assert listed == _supported_minors()


def _wheel_os(filename: str) -> str | None:
    if "macosx" in filename:
        return "macos"
    if "win_amd64" in filename:
        return "windows"
    if "manylinux" in filename or "musllinux" in filename:
        return "linux"
    return None


# Packages that are built from source by design: pyBigWig is a Linux-only
# optional backend (see pyproject); pysam has no Windows wheels and the
# ``bam`` extra excludes Windows.
_SDIST_OK = {("pybigwig", os) for os in OSES} | {("pysam", "windows")}


def test_every_binary_dependency_has_wheels_for_each_supported_version():
    """No supported (Python, OS) pair falls back to compiling an sdist."""
    pkgs: dict[str, list[dict]] = {}
    for p in _lock()["package"]:
        pkgs.setdefault(p["name"], []).append(p)
    missing = []
    for name, versions in pkgs.items():
        wheels = [w["url"].rsplit("/", 1)[1]
                  for p in versions for w in p.get("wheels", [])]
        if not wheels and not any("sdist" in p for p in versions):
            continue  # the project itself / virtual entries
        if any(w.endswith("-none-any.whl") for w in wheels):
            continue  # pure Python
        for minor in _supported_minors():
            tag = "cp" + minor.replace(".", "")
            for os_name in OSES:
                if (name, os_name) in _SDIST_OK:
                    continue
                ok = any(
                    _wheel_os(w) == os_name
                    and (f"-{tag}-" in w or "-abi3-" in w or "-py3-none-" in w)
                    for w in wheels)
                if not ok:
                    missing.append(f"{name} py{minor} {os_name}")
    # numpy/pandas/contourpy/matplotlib carry several versions per marker;
    # the union check above is sufficient because uv picks per-version forks
    assert not missing, "no wheel (would build from sdist): " + ", ".join(missing)


def test_pybigtools_has_no_wheel_beyond_the_upper_bound():
    """The reason for the bound: if pybigtools gains cp314 wheels, revisit."""
    wheels = [w["url"].rsplit("/", 1)[1]
              for p in _lock()["package"] if p["name"] == "pybigtools"
              for w in p.get("wheels", [])]
    assert wheels
    assert not any("-cp314-" in w or "-cp315-" in w or "-abi3-" in w
                   for w in wheels)
