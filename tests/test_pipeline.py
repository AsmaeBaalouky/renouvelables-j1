"""Préparation des données et contrôles qualité."""

import json

import pandas as pd

from enr.config import path


def test_quality_gate_passes_and_finds_the_real_defects(project):
    q = json.loads((path("reports_dir") / "data_quality.json").read_text())
    assert all(c["passed"] for c in q["checks"] if c["severity"] == "error")
    assert q["summary"]["duplicate_timestamps"] > 0          # doublon du changement d'heure détecté
    assert q["summary"]["interpolated_hours"] == 1           # heure manquante d'octobre comblée


def test_dataset_is_a_continuous_hourly_series(project):
    d = pd.read_parquet(path("processed"))
    assert d.index.is_unique and d.index.is_monotonic_increasing
    assert (d.index.to_series().diff().dropna() == pd.Timedelta("1h")).all()
    assert d[["eolien", "solaire"]].notna().all().all()


def test_report_is_generated_without_placeholders(project):
    text = (path("reports_dir") / "RAPPORT.md").read_text()
    assert "L'essentiel" in text and "{" not in text
