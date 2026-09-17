"""End-to-end, explainable ML run on aggregate district-year data."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from app.ml import models as zoo
from app.ml.features import build_panel
from app.ml.split import InsufficientHistory, rolling_origin_folds, select, temporal_split

log = logging.getLogger(__name__)

DISCLAIMER = ("Models estimate aggregate recorded-crime counts for district-year units from past aggregate counts and "
              "contextual variables. They do not predict individual behaviour, do not identify people or communities, "
              "and do not establish causality. Feature importance and SHAP values describe the model, not the world.")


def run_ml(*, dataset_id: str, category: str | None, records: pd.DataFrame, population: pd.DataFrame, area: pd.Series,
           context: pd.DataFrame | None, weights, model_names: list[str], compute_shap: bool = True,
           shap_sample: int = 250, seed: int = 42) -> dict:
    run = {
        "run_id": f"ml-{datetime.now(timezone.utc):%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6]}",
        "kind": "ml", "dataset_id": dataset_id, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "params": {"category": category or "all", "models": model_names, "target": "recorded count (district-year)"},
        "disclaimer": DISCLAIMER, "xgboost": zoo.xgboost_status(),
    }
    panel, features = build_panel(records, population, area, context, weights)
    usable = panel.dropna(subset=["count", "lag1_count", "lag2_count"])
    try:
        split = temporal_split(usable["year"].unique().tolist())
    except InsufficientHistory as exc:
        return {**run, "status": "unavailable", "message": str(exc)}
    run["split"] = split.as_dict()
    run["features"] = features
    run["unit_counts"] = {"districts": int(usable["district_id"].nunique()), "rows": int(len(usable))}

    train = select(usable, split.train_years)
    val = select(usable, split.validation_year)
    test = select(usable, split.test_year)
    trainval = pd.concat([train, val])
    results = []
    fitted = {}
    for name in model_names:
        entry = {"model": name, **zoo.MODEL_INFO.get(name, {})}
        try:
            # rolling-origin CV inside the training period
            cv = []
            for fold_train, fold_val in rolling_origin_folds(split.train_years):
                ftr, fva = select(train, fold_train), select(train, fold_val)
                if len(ftr) == 0 or len(fva) == 0:
                    continue
                m = zoo.make_model(name, features, seed).fit(ftr[features].to_numpy(float), ftr["count"].to_numpy(float))
                cv.append({"train_years": [min(fold_train), max(fold_train)], "validation_year": fold_val,
                           **zoo.metrics(fva["count"], m.predict(fva[features].to_numpy(float)))})
            m = zoo.make_model(name, features, seed).fit(train[features].to_numpy(float), train["count"].to_numpy(float))
            entry["validation"] = zoo.metrics(val["count"], m.predict(val[features].to_numpy(float)))
            final = zoo.make_model(name, features, seed).fit(trainval[features].to_numpy(float), trainval["count"].to_numpy(float))
            pred = final.predict(test[features].to_numpy(float))
            entry["test"] = zoo.metrics(test["count"], pred)
            entry["cross_validation"] = {"folds": cv, "mean_mae": float(np.mean([f["mae"] for f in cv])) if cv else None,
                                         "mean_rmse": float(np.mean([f["rmse"] for f in cv])) if cv else None}
            entry["status"] = "ok"
            fitted[name] = (final, pred)
        except Exception as exc:  # noqa: BLE001
            log.warning("model %s failed: %s", name, exc)
            entry["status"] = "error"
            entry["message"] = str(exc)
        results.append(entry)
    run["models"] = results

    ok = [r for r in results if r["status"] == "ok"]
    if ok:
        best = min(ok, key=lambda r: r["validation"]["mae"])
        run["selected_model"] = {"model": best["model"], "criterion": "lowest validation MAE"}

    # --- explainability ----------------------------------------------------------------
    run["feature_importance"] = {}
    for name in ("random_forest", "xgboost"):
        if name not in fitted:
            continue
        model = fitted[name][0]
        est = model[-1] if hasattr(model, "steps") else model
        if hasattr(est, "feature_importances_"):
            imp = sorted(zip(features, est.feature_importances_), key=lambda t: -t[1])
            run["feature_importance"][name] = [{"feature": f, "importance": round(float(v), 5)} for f, v in imp]
    if compute_shap:
        run["shap"] = _shap(fitted, features, test, shap_sample, seed)

    tree_name = next((n for n in ("xgboost", "random_forest") if n in fitted), None) or (ok[0]["model"] if ok else None)
    if tree_name:
        pred = fitted[tree_name][1]
        preds = test[["district_id", "year", "count"]].assign(predicted=np.round(pred, 2), model=tree_name)
        preds["residual"] = preds["count"] - preds["predicted"]
        run["test_predictions"] = preds.to_dict("records")
    run["status"] = "complete"
    return run


def _shap(fitted: dict, features: list[str], test: pd.DataFrame, sample: int, seed: int) -> dict:
    try:
        import shap
    except Exception as exc:  # noqa: BLE001
        return {"status": "unavailable", "message": f"SHAP not installed: {exc}"}
    name = next((n for n in ("xgboost", "random_forest") if n in fitted), None)
    if name is None:
        return {"status": "unavailable", "message": "SHAP is computed for tree models only."}
    model = fitted[name][0]
    X = test[features]
    if len(X) > sample:
        X = X.sample(sample, random_state=seed)
    if hasattr(model, "steps"):
        imputer, est = model[:-1], model[-1]
        Xt = imputer.transform(X.to_numpy(float))
    else:
        est, Xt = model, X.to_numpy(float)
    explainer = shap.TreeExplainer(est)
    values = explainer.shap_values(Xt, check_additivity=False)
    base = float(np.ravel(explainer.expected_value)[0])
    mean_abs = np.abs(values).mean(axis=0)
    order = np.argsort(-mean_abs)
    per_unit = []
    for i, (idx, row) in enumerate(X.iterrows()):
        top = np.argsort(-np.abs(values[i]))[:6]
        per_unit.append({"district_id": test.loc[idx, "district_id"], "year": int(test.loc[idx, "year"]),
                         "contributions": [{"feature": features[j], "value": None if np.isnan(Xt[i, j]) else round(float(Xt[i, j]), 4),
                                            "shap": round(float(values[i, j]), 4)} for j in top]})
    return {
        "status": "ok", "model": name, "n_explained": int(len(X)),
        "output_space": "log(expected count) — XGBoost Poisson margin" if name == "xgboost" else "count",
        "expected_value": base,
        "global": [{"feature": features[j], "mean_abs_shap": round(float(mean_abs[j]), 5)} for j in order],
        "beeswarm": [{"feature": features[j],
                      "points": [{"shap": round(float(values[i, j]), 4), "value": None if np.isnan(Xt[i, j]) else round(float(Xt[i, j]), 4)}
                                 for i in range(0, len(Xt), max(1, len(Xt) // 150))]} for j in order[:10]],
        "per_unit": per_unit,
    }
