"""Every input path of a project file is relative to that file (APP-01)."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from tescope.config.io import load_config


def _project(tmp_path: Path) -> Path:
    proj = tmp_path / "pack"
    (proj / "inputs").mkdir(parents=True)
    doc = {
        "assembly": "demo",
        "repeat": {"name": "L1demo"},
        "tracks": [{"file": "inputs/signal.bw", "name": "signal"}],
        "annotations": {
            "enabled": True,
            "user_features_file": "inputs/user_features.tsv",
            "feature_files": [{"path": "inputs/more.bed", "target": "genome"}],
        },
        "sequence": {"enabled": True, "source": "fasta",
                     "path": "inputs/L1demo_consensus.fa"},
        "loci": {"estimates_file": "inputs/estimates.tsv"},
    }
    cfg = proj / "config_sequence.yaml"
    cfg.write_text(yaml.safe_dump(doc), encoding="utf-8")
    return cfg


def test_all_relative_inputs_resolve_against_the_project_file(tmp_path, monkeypatch):
    cfg_path = _project(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)  # the GUI's working directory is unrelated
    cfg = load_config(cfg_path)
    base = (cfg_path.parent / "inputs").resolve()
    assert Path(cfg.tracks[0].file) == base / "signal.bw"
    assert Path(cfg.annotations.user_features_file) == base / "user_features.tsv"
    assert Path(cfg.annotations.feature_files[0]["path"]) == base / "more.bed"
    assert Path(cfg.sequence.path) == base / "L1demo_consensus.fa"
    assert Path(cfg.loci.estimates_file) == base / "estimates.tsv"
    for p in (cfg.tracks[0].file, cfg.sequence.path, cfg.loci.estimates_file):
        assert os.path.isabs(p)


def test_absolute_and_empty_paths_are_left_alone(tmp_path):
    cfg_path = _project(tmp_path)
    doc = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    absolute = str((tmp_path / "abs.fa").resolve())
    doc["sequence"]["path"] = absolute
    doc["loci"]["estimates_file"] = ""
    doc["annotations"]["user_features_file"] = ""
    cfg_path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    cfg = load_config(cfg_path)
    assert cfg.sequence.path == absolute
    assert cfg.loci.estimates_file == ""
    assert cfg.annotations.user_features_file == ""
