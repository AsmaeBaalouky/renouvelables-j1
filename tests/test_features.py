"""Aucune variable ne doit utiliser une information inconnue au moment de la prévision."""

import numpy as np
import pandas as pd

from enr.config import path
from enr.features import build, issue_time, solar_elevation


def test_issue_time_is_the_day_before_at_10_utc():
    ts = pd.DatetimeIndex(["2026-06-02 01:00", "2026-06-02 12:00", "2026-06-03 00:00"], tz="UTC")
    # horodatage en fin d'heure : 2026-06-03 00:00 = dernière heure du 2 juin
    expected = pd.DatetimeIndex(["2026-06-01 10:00"] * 3, tz="UTC")
    assert (issue_time(ts) == expected).all()


def test_features_ignore_production_after_issue_time(project):
    """Effacer toute la production postérieure à l'émission ne doit changer AUCUNE variable du jour prévu."""
    data = pd.read_parquet(path("processed"))
    prod = pd.read_parquet(path("processed").parent / "production.parquet")
    day = pd.Timestamp("2026-02-15", tz="UTC")
    issue = day - pd.Timedelta(days=1) + pd.Timedelta(hours=10)
    truncated = prod.copy()
    truncated.loc[truncated.index > issue] = np.nan
    for target in ("eolien", "solaire"):
        full = build(data, prod, target).query("delivery_day == @day").drop(columns=["y", "y_cf"])
        cut = build(data, truncated, target).query("delivery_day == @day").drop(columns=["y", "y_cf"])
        assert len(full) == 24
        pd.testing.assert_frame_equal(full, cut)


def test_forecast_features_use_the_previous_day_weather(project):
    data = pd.read_parquet(path("processed"))
    prod = pd.read_parquet(path("processed").parent / "production.parquet")
    X = build(data, prod, "eolien", "fc")
    col = "wind_speed_100m__amiens"
    assert np.allclose(X[col], data.loc[X.index, f"fc__{col}"])


def test_solar_elevation_is_physical():
    noon_june = solar_elevation(pd.DatetimeIndex(["2026-06-21 12:30"], tz="UTC"))[0]
    noon_dec = solar_elevation(pd.DatetimeIndex(["2026-12-21 12:30"], tz="UTC"))[0]
    night = solar_elevation(pd.DatetimeIndex(["2026-06-21 01:00"], tz="UTC"))[0]
    assert noon_june > 60 > noon_dec > 15 and night < 0
