"""Variables explicatives, calculées « à la date d'émission » de la prévision.

Situation réelle reproduite : le jour J à 10:00 UTC, on prévoit chaque heure du jour J+1.
À ce moment-là on connaît :
  * la météo PRÉVUE LA VEILLE pour chaque heure de J+1 (Open-Meteo « previous_day1", colonnes fc__)
  * la production observée jusqu'à J 10:00 (pas après !)
Les colonnes an__ (dernier run météo, quasi observé) ne servent qu'à l'expérience « et si on trichait ? ».
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from enr.config import cfg

WIND_POINTS_HINT = ("offshore", "amiens", "saint_quentin", "chalons", "beauce", "poitiers", "saint_brieuc", "narbonne")


def solar_elevation(ts: pd.DatetimeIndex, lat: float = 46.5, lon: float = 2.5) -> np.ndarray:
    """Hauteur du soleil (degrés) au centre de la France, au milieu de l'heure écoulée."""
    t = ts - pd.Timedelta(minutes=30)
    doy = t.dayofyear.to_numpy()
    hours = t.hour.to_numpy() + t.minute.to_numpy() / 60
    decl = np.radians(23.44) * np.sin(2 * np.pi * (284 + doy) / 365)
    hour_angle = np.radians(15 * (hours + lon / 15 - 12))
    la = np.radians(lat)
    sin_el = np.sin(la) * np.sin(decl) + np.cos(la) * np.cos(decl) * np.cos(hour_angle)
    return np.degrees(np.arcsin(np.clip(sin_el, -1, 1)))


def issue_time(ts: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Heure d'émission de la prévision couvrant l'heure `ts` (horodatée en fin d'heure)."""
    delivery_day = (ts - pd.Timedelta(hours=1)).floor("D")
    return delivery_day - pd.Timedelta(days=1) + pd.Timedelta(hours=cfg()["forecast"]["issue_hour_utc"])


def build(data: pd.DataFrame, production: pd.DataFrame, target: str, weather: str = "fc") -> pd.DataFrame:
    """Une ligne par heure livrée. `weather` = "fc" (prévision de la veille) ou "an" (quasi observée)."""
    idx = data.index
    prod = production[target].asfreq("1h")
    issue = issue_time(idx)

    X = pd.DataFrame(index=idx)
    X["delivery_day"] = (idx - pd.Timedelta(hours=1)).floor("D")
    X["hour"] = (idx - pd.Timedelta(hours=1)).hour
    doy = idx.dayofyear
    X["doy_sin"], X["doy_cos"] = np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)
    X["solar_elevation"] = solar_elevation(idx)

    # Taille du parc, estimée par le record de production connu à l'émission (le parc ne fait que croître)
    capacity = prod.cummax().reindex(issue).replace(0, np.nan).to_numpy()   # parc inconnu au tout début
    X["capacity_proxy"] = capacity
    # Production connue à l'émission
    X["prod_same_hour_d_minus_1"] = prod.reindex(idx - pd.Timedelta(hours=48)).to_numpy()
    X["prod_at_issue"] = prod.reindex(issue).to_numpy()
    X["cf_same_hour_d_minus_1"] = X["prod_same_hour_d_minus_1"] / capacity
    X["cf_at_issue"] = X["prod_at_issue"] / capacity

    # Météo de J+1, telle qu'elle était connue (point par point + agrégats nationaux)
    met = data.filter(like=f"{weather}__").copy()
    met.columns = [c.split("__", 1)[1] for c in met.columns]
    X = X.join(met)
    ws = met.filter(like="wind_speed_100m__")
    X["agg_wind_speed_100m"] = ws.mean(axis=1)
    X["agg_wind_power_index"] = (ws.clip(upper=90) ** 3).mean(axis=1) / 1e3   # la puissance du vent ~ v³
    X["agg_shortwave"] = met.filter(like="shortwave_radiation__").mean(axis=1)
    X["agg_direct"] = met.filter(like="direct_normal_irradiance__").mean(axis=1)
    X["agg_cloud"] = met.filter(like="cloud_cover__").mean(axis=1)
    X["agg_temperature"] = met.filter(like="temperature_2m__").mean(axis=1)

    X["y"] = data[target]
    X["y_cf"] = X["y"] / capacity
    return X.dropna(subset=["capacity_proxy", "prod_same_hour_d_minus_1", "prod_at_issue"])


def feature_columns(X: pd.DataFrame, normalised: bool = True) -> list[str]:
    drop = {"delivery_day", "y", "y_cf"}
    if not normalised:   # variante sans normalisation par la taille du parc (pour l'expérience de dérive)
        drop |= {"capacity_proxy", "cf_same_hour_d_minus_1", "cf_at_issue"}
    return [c for c in X.columns if c not in drop]
