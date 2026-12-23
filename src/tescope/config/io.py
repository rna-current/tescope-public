"""Load/save analysis configs as YAML (or JSON, by extension)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import yaml

from .model import AnalysisConfig, ConfigError


def load_config(path: str | os.PathLike) -> AnalysisConfig:
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"config file not found: {p}")
    text = p.read_text(encoding="utf-8")
    try:
        if p.suffix.lower() == ".json":
            data = json.loads(text)
        else:
            data = yaml.safe_load(text)
    except (yaml.YAMLError, json.JSONDecodeError) as e:
        raise ConfigError(f"{p}: cannot parse config: {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{p}: config must be a mapping")
    cfg = AnalysisConfig.from_dict(data)
    _resolve_input_paths(cfg, p.parent)
    return cfg


def save_config(cfg: AnalysisConfig, path: str | os.PathLike) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = cfg.to_dict()
    if p.suffix.lower() == ".json":
        p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    else:
        p.write_text(
            yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )


def _abs(value: str, base: Path) -> str:
    if value and not Path(value).is_absolute():
        return str((base / value).resolve())
    return value


def _resolve_input_paths(cfg: AnalysisConfig, base: Path) -> None:
    """EVERY input path in a project file is relative to the file's own
    directory: signal tracks, the user feature file, attached feature
    files, the consensus sequence file and the locus-estimate table.
    (Until 0.2.1 only tracks and ``user_features_file`` were resolved, so
    a project with a relative FASTA path opened from another working
    directory could not find its sequence.) The output directory is
    deliberately left as written."""
    for t in cfg.tracks:
        t.file = _abs(t.file, base)
    cfg.annotations.user_features_file = _abs(
        cfg.annotations.user_features_file, base)
    for entry in cfg.annotations.feature_files or []:
        if isinstance(entry, dict) and entry.get("path"):
            entry["path"] = _abs(str(entry["path"]), base)
    cfg.sequence.path = _abs(cfg.sequence.path, base)
    cfg.loci.estimates_file = _abs(cfg.loci.estimates_file, base)
