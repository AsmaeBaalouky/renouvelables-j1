"""Le modèle doit battre les références et produire des quantiles cohérents."""

import json

import pandas as pd

from enr.config import path


def test_models_beat_simple_references(project):
    m = json.loads((path("reports_dir") / "metrics.json").read_text())["metrics"]
    for t in ("eolien", "solaire"):
        assert m[t]["p50"]["mae_mw"] < min(m[t]["persistence"]["mae_mw"], m[t]["climatology"]["mae_mw"])


def test_quantiles_are_ordered_and_non_negative(project):
    p = pd.read_parquet(path("processed").parent / "test_predictions.parquet")
    for t in ("eolien", "solaire"):
        assert (p[f"{t}__p10"] <= p[f"{t}__p50"] + 1e-6).all()
        assert (p[f"{t}__p50"] <= p[f"{t}__p90"] + 1e-6).all()
        assert (p[f"{t}__p10"] >= 0).all()


def test_test_period_starts_after_validation(project):
    p = pd.read_parquet(path("processed").parent / "test_predictions.parquet")
    assert (p.index - pd.Timedelta(hours=1)).min() >= pd.Timestamp("2026-04-01", tz="UTC")
