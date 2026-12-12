"""Données SYNTHÉTIQUES au format exact des vrais fichiers : les tests tournent sans les vraies données (CI)."""

from __future__ import annotations

import gzip
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
POINTS = [("amiens", 49.89, 2.30), ("toulouse", 43.60, 1.44), ("offshore_fecamp", 49.86, 0.27)]
VARS = ["wind_speed_100m", "wind_direction_100m", "wind_speed_10m", "wind_gusts_10m", "shortwave_radiation",
        "direct_normal_irradiance", "diffuse_radiation", "cloud_cover", "temperature_2m"]


def make_raw(raw: Path, rng: np.random.Generator) -> None:
    hours = pd.date_range("2025-04-01", "2026-05-31 23:00", freq="1h", tz="UTC")
    from enr.features import solar_elevation

    sun = np.clip(np.sin(np.radians(solar_elevation(hours))), 0, None)
    wind = 8 + 5 * np.sin(np.arange(len(hours)) / 40) + rng.normal(0, 2, len(hours)).cumsum() % 6
    rows, radiation = [], []
    clouds = rng.uniform(0.3, 1, len(hours))            # nébulosité commune, qui pilote le solaire
    for name, lat, lon in POINTS:
        w_an = np.clip(wind + rng.normal(0, 1, len(hours)), 0, None)
        r_an = 900 * sun * np.clip(clouds + rng.normal(0, 0.05, len(hours)), 0, 1)
        radiation.append(r_an)
        base = {"wind_speed_100m": w_an, "wind_direction_100m": rng.uniform(0, 360, len(hours)),
                "wind_speed_10m": w_an * 0.6, "wind_gusts_10m": w_an * 1.3, "shortwave_radiation": r_an,
                "direct_normal_irradiance": r_an * 0.7, "diffuse_radiation": r_an * 0.3,
                "cloud_cover": rng.uniform(0, 100, len(hours)), "temperature_2m": rng.normal(12, 6, len(hours))}
        df = pd.DataFrame({"point": name, "latitude": lat, "longitude": lon, "time": hours.strftime("%Y-%m-%dT%H:%M")})
        for v in VARS:
            df[v] = np.round(base[v], 2)
            noise = rng.normal(0, 0.1 * (np.abs(base[v]).mean() + 1), len(hours))
            df[f"{v}_previous_day1"] = np.round(np.clip(base[v] + noise, 0, 100 if v == "cloud_cover" else None), 2)
        rows.append(df)
    with gzip.open(raw / "meteo_veille.csv.gz", "wt") as fh:
        pd.concat(rows).to_csv(fh, index=False)

    # production au pas 30 min, avec les lignes :15/:45 vides comme dans l'export réel
    q = pd.date_range("2025-01-01", "2026-05-31 23:45", freq="15min", tz="UTC")
    w_q = np.interp(q.asi8, hours.asi8, wind, left=wind[0])
    s_q = np.interp(q.asi8, hours.asi8, np.mean(radiation, axis=0) / 900, left=0)
    growth = 1 + 0.25 * (q - q[0]).days / 365          # le parc solaire grossit
    eco = pd.DataFrame({"date_heure": q.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                        "eolien": np.round(20000 * np.clip((w_q / 20) ** 3, 0, 0.9) + 300),
                        "solaire": np.round(20000 * growth * s_q * 0.8),
                        "consommation": 50000, "prevision_j1": 50000})
    half = q.minute.isin([15, 45])
    eco.loc[half, ["eolien", "solaire", "consommation"]] = np.nan
    cut = q < pd.Timestamp("2026-03-01", tz="UTC")
    d, t = eco[cut].copy(), eco[~cut].copy()
    d["nature"] = "Données définitives"
    # défauts réels reproduits : doublon au passage à l'heure d'été, heure manquante en octobre
    dup = d[d.date_heure.str.startswith("2025-03-30T01:")]
    d = pd.concat([d, dup])
    d = d[~d.date_heure.str.startswith("2025-10-26T00:")]
    t["nature"] = "Données temps réel"
    t[["eolien", "solaire"]] = t[["eolien", "solaire"]].ffill()    # le temps réel est au pas 15 min
    for frame, name in ((d, "eco2mix_def"), (t, "eco2mix_tr")):
        with gzip.open(raw / f"{name}.csv.gz", "wt") as fh:
            frame.to_csv(fh, sep=";", index=False)


@pytest.fixture(scope="session")
def project(tmp_path_factory):
    home = tmp_path_factory.mktemp("enr")
    os.environ["ENR_HOME"] = str(home)
    (home / "data" / "raw").mkdir(parents=True)
    make_raw(home / "data" / "raw", np.random.default_rng(0))
    from enr import model, prepare, report

    prepare.main()
    model.main()
    report.main()
    return home
