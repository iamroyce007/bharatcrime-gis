import numpy as np
import pandas as pd
import pytest

from app.ml import models as zoo
from app.ml.features import build_panel
from app.ml.pipeline import run_ml
from app.ml.split import InsufficientHistory, rolling_origin_folds, temporal_split


def synthetic_panel(n_districts=40, years=range(2012, 2021), seed=0):
    rng = np.random.default_rng(seed)
    rows, pops = [], []
    for d in range(n_districts):
        base = rng.uniform(50, 500)
        pop = rng.uniform(2e5, 3e6)
        for i, y in enumerate(years):
            rows.append({"district_id": f"D{d}", "year": y, "count": int(rng.poisson(base * (1 + 0.03 * i)))})
            pops.append({"district_id": f"D{d}", "year": y, "population": pop * (1.01 ** i)})
    area = pd.Series({f"D{d}": 1000.0 for d in range(n_districts)})
    return pd.DataFrame(rows), pd.DataFrame(pops), area


def test_temporal_split_orders_years():
    s = temporal_split([2016, 2014, 2015, 2017, 2018])
    assert s.train_years == [2014, 2015, 2016] and s.validation_year == 2017 and s.test_year == 2018
    assert max(s.train_years) < s.validation_year < s.test_year


def test_temporal_split_insufficient():
    with pytest.raises(InsufficientHistory):
        temporal_split([2019, 2020, 2021])


def test_rolling_origin_never_uses_future():
    for train, val in rolling_origin_folds([2014, 2015, 2016, 2017]):
        assert max(train) < val


def test_lag_features_have_no_leakage():
    rec, pop, area = synthetic_panel(5, range(2015, 2020))
    panel, features = build_panel(rec, pop, area, None, None)
    d0 = panel[panel.district_id == "D0"].set_index("year")
    assert np.isnan(d0.loc[2015, "lag1_count"])
    assert d0.loc[2017, "lag1_count"] == d0.loc[2016, "count"]
    assert d0.loc[2017, "lag2_count"] == d0.loc[2015, "count"]
    assert d0.loc[2018, "roll3_mean_rate"] == pytest.approx(d0.loc[[2015, 2016, 2017], "rate"].mean())
    assert "count" not in features and "rate" not in features


def test_missing_years_not_filled_with_zero():
    rec, pop, area = synthetic_panel(2, range(2015, 2020))
    rec = rec[~((rec.district_id == "D0") & (rec.year == 2017))]
    panel, _ = build_panel(rec, pop, area, None, None)
    assert np.isnan(panel[(panel.district_id == "D0") & (panel.year == 2017)]["count"]).all()


def test_metrics():
    m = zoo.metrics([10, 20, 30], [12, 18, 30])
    assert m["mae"] == pytest.approx(4 / 3) and m["rmse"] == pytest.approx(np.sqrt(8 / 3))
    assert m["n"] == 3 and m["r2"] < 1


def test_naive_baseline_uses_lag1():
    features = ["year_index", "lag1_count"]
    X = np.array([[0, 5.0], [1, np.nan]])
    assert zoo.make_model("naive", features).fit(X, None).predict(X).tolist() == [5.0, 0.0]


def test_run_ml_end_to_end():
    rec, pop, area = synthetic_panel()
    run = run_ml(dataset_id="t", category=None, records=rec, population=pop, area=area, context=None, weights=None,
                 model_names=["naive", "poisson", "random_forest"], compute_shap=True, shap_sample=50)
    assert run["status"] == "complete"
    assert run["split"]["test_period"] == 2020 and run["split"]["validation_period"] == 2019
    ok = {m["model"]: m for m in run["models"]}
    assert all(m["status"] == "ok" for m in ok.values())
    for m in ok.values():
        assert {"mae", "rmse", "r2"} <= set(m["test"]) and m["cross_validation"]["folds"]
    assert run["feature_importance"]["random_forest"][0]["feature"] in run["features"]
    assert run["shap"]["status"] == "ok" and len(run["shap"]["global"]) == len(run["features"])
    assert "do not predict individual" in run["disclaimer"].lower() or "individual" in run["disclaimer"]
    assert len(run["test_predictions"]) == 40


def test_run_ml_unavailable_with_short_history():
    rec, pop, area = synthetic_panel(10, range(2019, 2023))
    run = run_ml(dataset_id="t", category=None, records=rec, population=pop, area=area, context=None, weights=None,
                 model_names=["naive"], compute_shap=False)
    assert run["status"] == "unavailable" and "unavailable" in run["message"]


def test_xgboost_status_reports_reason():
    st = zoo.xgboost_status()
    assert st["available"] or "OpenMP" in st["message"]
