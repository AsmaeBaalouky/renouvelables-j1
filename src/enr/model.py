"""Modèles J+1 : références, LightGBM (P10 / P50 / P90) et trois expériences.

Pour l'éolien et le solaire :
  1. Références simples : persistance (même heure, avant-veille) et climatologie (moyenne par mois × heure).
  2. Modèle principal : LightGBM sur le facteur de charge (production ÷ taille du parc), météo prévue la veille.
     Trois quantiles : P50 = prévision centrale, P10 et P90 = intervalle de confiance à 80 %.
  3. Expérience « triche » : même modèle avec la météo quasi observée. Mesure l'écart entre les scores
     souvent publiés (météo observée) et ce qu'on obtient vraiment la veille.
  4. Expérience « dérive » (solaire) : même modèle sans normaliser par la taille du parc.

Protocole : nombre d'arbres choisi sur la validation (oct. 2025 – mars 2026), réentraînement sur
entraînement + validation, puis évaluation UNE fois sur le test (avril 2026 – fin des données).
"""

from __future__ import annotations

import json

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd

from enr.config import cfg, logger, path
from enr.features import build, feature_columns

log = logger("model")
PARAMS = dict(learning_rate=0.03, num_leaves=31, min_child_samples=40, subsample=0.8, subsample_freq=1,
              colsample_bytree=0.5, reg_lambda=1.0, verbose=-1, deterministic=True, force_col_wise=True, n_jobs=4)
QUANTILES = {"p10": 0.1, "p50": 0.5, "p90": 0.9}


def split(X: pd.DataFrame):
    s = cfg()["split"]
    d = X["delivery_day"]
    return (X[d <= s["train_end"]], X[(d > s["train_end"]) & (d <= s["valid_end"])], X[d > s["valid_end"]])


def fit_quantile(tr: pd.DataFrame, va: pd.DataFrame, cols: list[str], alpha: float, target: str):
    """Nombre d'arbres choisi en validation, puis réentraînement sur train + valid.
    Renvoie (modèle final, prédictions de validation du modèle entraîné SANS la validation)."""
    probe = lgb.LGBMRegressor(objective="quantile", alpha=alpha, n_estimators=3000, random_state=cfg()["seed"], **PARAMS)
    probe.fit(tr[cols], tr[target], eval_set=[(va[cols], va[target])], eval_metric="quantile",
              callbacks=[lgb.early_stopping(150, verbose=False)])
    n = max(50, int(probe.best_iteration_ * 1.15))   # un peu plus de données => un peu plus d'arbres
    full = pd.concat([tr, va])
    final = lgb.LGBMRegressor(objective="quantile", alpha=alpha, n_estimators=n,
                              random_state=cfg()["seed"], **PARAMS).fit(full[cols], full[target])
    return final, probe.predict(va[cols])


def scores(y: np.ndarray, pred: np.ndarray, capacity: np.ndarray) -> dict:
    err = pred - y
    return {"mae_mw": round(float(np.abs(err).mean()), 1), "rmse_mw": round(float(np.sqrt((err ** 2).mean())), 1),
            "bias_mw": round(float(err.mean()), 1),
            "nmae_pct": round(float(100 * np.abs(err).mean() / capacity.mean()), 2)}


def run_target(data: pd.DataFrame, production: pd.DataFrame, target: str) -> tuple[dict, pd.DataFrame, dict]:
    X = build(data, production, target, "fc")
    tr, va, te = split(X)
    cols = feature_columns(X)
    y, cap = te["y"].to_numpy(), te["capacity_proxy"].to_numpy()
    log.info("%s : %s h d'entraînement, %s h de validation, %s h de test (%s → %s)", target, f"{len(tr):,}",
             f"{len(va):,}", f"{len(te):,}", te.delivery_day.min().date(), te.delivery_day.max().date())

    res, preds = {}, pd.DataFrame(index=te.index)
    preds["actual"], preds["capacity"] = y, cap

    # --- références
    preds["persistence"] = te["prod_same_hour_d_minus_1"].to_numpy()
    full = pd.concat([tr, va])
    clim = full.assign(m=full.index.month).groupby(["m", "hour"])["y_cf"].mean()
    preds["climatology"] = clim.reindex(list(zip(te.index.month, te["hour"]))).to_numpy() * cap

    # --- modèle principal : 3 quantiles sur le facteur de charge
    models, val_pred = {}, {}
    for name, a in QUANTILES.items():
        models[name], val_pred[name] = fit_quantile(tr, va, cols, a, "y_cf")
        preds[name] = np.clip(models[name].predict(te[cols]), 0, 1.2) * cap
    q = np.sort(preds[["p10", "p50", "p90"]].to_numpy(), axis=1)        # garantit P10 ≤ P50 ≤ P90
    preds["p10"], preds["p50"], preds["p90"] = q[:, 0], q[:, 1], q[:, 2]
    raw_cov = float(((y >= preds["p10"]) & (y <= preds["p90"])).mean())
    # Calibration « conforme » (CQR) : de combien élargir l'intervalle pour couvrir 80 % des cas en validation ?
    e = np.maximum(val_pred["p10"] - va["y_cf"].to_numpy(), va["y_cf"].to_numpy() - val_pred["p90"])
    n_val = len(e)
    margin = float(np.quantile(e, min(1.0, np.ceil((n_val + 1) * 0.8) / n_val)))
    preds["p10"] = np.clip(preds["p10"] - margin * cap, 0, None)
    preds["p90"] = preds["p90"] + margin * cap

    # --- expérience « météo quasi observée » (la triche courante)
    Xo = build(data, production, target, "an")
    tro, vao, teo = split(Xo)
    m_obs, _ = fit_quantile(tro, vao, cols, 0.5, "y_cf")
    preds["p50_observed_weather"] = np.clip(m_obs.predict(teo[cols]), 0, 1.2) * teo["capacity_proxy"].to_numpy()

    # --- expérience « sans normalisation par la taille du parc »
    cols_raw = feature_columns(X, normalised=False)
    m_raw, _ = fit_quantile(tr, va, cols_raw, 0.5, "y")
    preds["p50_no_capacity"] = np.clip(m_raw.predict(te[cols_raw]), 0, None)

    for k in ("persistence", "climatology", "p50", "p50_observed_weather", "p50_no_capacity"):
        res[k] = scores(y, preds[k].to_numpy(), cap)
    best_ref = min(res["persistence"]["mae_mw"], res["climatology"]["mae_mw"])
    res["skill_vs_best_reference_pct"] = round(100 * (1 - res["p50"]["mae_mw"] / best_ref), 1)
    inside = (y >= preds["p10"]) & (y <= preds["p90"])
    res["interval_p10_p90"] = {"coverage_raw_pct": round(100 * raw_cov, 1),
                               "coverage_pct": round(100 * float(inside.mean()), 1),
                               "conformal_margin_pct_capacity": round(100 * margin, 2),
                               "mean_width_mw": round(float((preds["p90"] - preds["p10"]).mean()), 0)}
    cost = cfg()["business"]["imbalance_cost_eur_per_mwh"]
    res["yearly_error_cost_meur"] = {k: round(res[k]["mae_mw"] * 8760 * cost / 1e6, 1)
                                     for k in ("persistence", "climatology", "p50")}
    res["n_trees_p50"] = int(models["p50"].n_estimators)
    res["test_period"] = [str(te.delivery_day.min().date()), str(te.delivery_day.max().date())]
    res["mean_capacity_test_mw"] = round(float(cap.mean()), 0)

    # --- importance : contributions SHAP (pred_contrib) regroupées par variable météo et par lieu
    contrib = np.abs(models["p50"].predict(te[cols], pred_contrib=True)[:, :-1]).mean(axis=0)
    imp = pd.Series(contrib, index=cols)
    by_var = imp.groupby([c.split("__")[0] for c in cols]).sum().sort_values(ascending=False)
    by_point = imp[[c for c in cols if "__" in c]]
    by_point = by_point.groupby([c.split("__")[1] for c in by_point.index]).sum().sort_values(ascending=False)
    importance = {"by_variable": (by_var / by_var.sum()).round(4).to_dict(),
                  "by_location": (by_point / by_point.sum()).round(4).to_dict()}
    log.info("%s : MAE %s MW (persistance %s, climatologie %s) | météo observée %s | sans parc %s | "
             "couverture P10-P90 %s %% (brute %s %%)", target, res["p50"]["mae_mw"], res["persistence"]["mae_mw"],
             res["climatology"]["mae_mw"], res["p50_observed_weather"]["mae_mw"], res["p50_no_capacity"]["mae_mw"],
             res["interval_p10_p90"]["coverage_pct"], res["interval_p10_p90"]["coverage_raw_pct"])
    joblib.dump({"models": models, "features": cols}, path("models_dir") / f"{target}.joblib")
    return res, preds, importance


def main() -> None:
    data = pd.read_parquet(path("processed"))
    production = pd.read_parquet(path("processed").parent / "production.parquet")
    metrics, importance, all_preds = {}, {}, []
    for target in cfg()["forecast"]["targets"]:
        metrics[target], p, importance[target] = run_target(data, production, target)
        all_preds.append(p.add_prefix(f"{target}__"))
    reports = path("reports_dir")
    (reports / "metrics.json").write_text(json.dumps({"metrics": metrics, "importance": importance}, indent=2))
    pd.concat(all_preds, axis=1).to_parquet(path("processed").parent / "test_predictions.parquet")
    log.info("Métriques -> %s", reports / "metrics.json")


if __name__ == "__main__":
    main()
