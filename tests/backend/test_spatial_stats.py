import numpy as np
import pandas as pd
import pytest
from scipy import sparse

from app.analytics import kde, metrics, similarity, spatial_stats, temporal
from app.analytics.clustering import cluster_name, kmeans_clusters, prepare_features


def lattice(n_side=10):
    """Rook-contiguity lattice of n_side² cells."""
    n = n_side * n_side
    rows, cols = [], []
    for r in range(n_side):
        for c in range(n_side):
            i = r * n_side + c
            for dr, dc in [(0, 1), (1, 0), (0, -1), (-1, 0)]:
                rr, cc = r + dr, c + dc
                if 0 <= rr < n_side and 0 <= cc < n_side:
                    rows.append(i)
                    cols.append(rr * n_side + cc)
    return sparse.csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n))


def row_std(W):
    d = np.asarray(W.sum(axis=1)).ravel()
    return sparse.diags(1 / d) @ W


def test_morans_i_positive_for_gradient():
    W = lattice()
    x = np.repeat(np.arange(10), 10).astype(float)  # smooth north–south gradient
    m = spatial_stats.global_morans_i(x, row_std(W), permutations=199)
    assert m.I > 0.8 and m.p_normal < 0.001 and m.p_permutation <= 0.01


def test_morans_i_negative_for_checkerboard():
    W = lattice()
    x = np.array([(r + c) % 2 for r in range(10) for c in range(10)], dtype=float)
    m = spatial_stats.global_morans_i(x, row_std(W), permutations=99)
    assert m.I < -0.9


def test_morans_i_random_near_expectation():
    W = lattice(20)
    x = np.random.default_rng(3).normal(size=400)
    m = spatial_stats.global_morans_i(x, row_std(W), permutations=199)
    assert abs(m.I - m.expected_I) < 0.1 and m.p_normal > 0.01


def test_morans_i_matches_esda(weights):
    esda = pytest.importorskip("esda")
    libpysal = pytest.importorskip("libpysal")
    x = np.random.default_rng(1).gamma(2, 1, weights.n)
    W = libpysal.weights.WSP(weights.binary).to_W(silence_warnings=True)
    W.transform = "r"
    ref = esda.Moran(x, W, permutations=0)
    ours = spatial_stats.global_morans_i(x, weights.row_standardised(), permutations=0)
    assert ours.I == pytest.approx(ref.I, abs=1e-10)
    assert ours.z_normal == pytest.approx(ref.z_norm, abs=1e-8)


def test_gi_star_matches_esda(weights):
    esda = pytest.importorskip("esda")
    libpysal = pytest.importorskip("libpysal")
    x = np.random.default_rng(2).gamma(2, 1, weights.n)
    W = libpysal.weights.WSP(weights.binary).to_W(silence_warnings=True)
    ref = esda.G_Local(x, W, star=True, transform="B", permutations=0)
    z, _ = spatial_stats.getis_ord_gi_star(x, weights.binary)
    assert np.allclose(z, ref.Zs, atol=1e-10)


def test_local_moran_matches_esda(weights):
    esda = pytest.importorskip("esda")
    libpysal = pytest.importorskip("libpysal")
    x = np.random.default_rng(4).gamma(2, 1, weights.n)
    W = libpysal.weights.WSP(weights.binary).to_W(silence_warnings=True)
    W.transform = "r"
    ref = esda.Moran_Local(x, W, permutations=0)
    Is, _, _ = spatial_stats.local_morans_i(x, weights.row_standardised(), permutations=0)
    assert np.allclose(Is, ref.Is, atol=1e-10)


def test_gi_star_detects_planted_hotspot():
    W = lattice(12)
    x = np.ones(144)
    for r in range(4, 7):
        for c in range(4, 7):
            x[r * 12 + c] = 10
    z, p = spatial_stats.getis_ord_gi_star(x, W)
    centre = 5 * 12 + 5
    assert z[centre] > 3 and p[centre] < 0.01
    assert spatial_stats.classify_gi(z[centre], p[centre]) == "hot_99"
    assert spatial_stats.classify_gi(z[0], p[0]) in {"not_significant", "cold_90", "cold_95", "cold_99"}


def test_classify_gi_insufficient():
    assert spatial_stats.classify_gi(np.nan, np.nan) == "insufficient_data"
    assert spatial_stats.classify_gi(0.5, 0.6) == "not_significant"
    assert spatial_stats.classify_gi(-2.0, 0.04) == "cold_95"


def test_benjamini_hochberg():
    p = np.array([0.01, 0.04, 0.03, 0.2, np.nan])
    q = spatial_stats.benjamini_hochberg(p)
    assert np.isnan(q[-1])
    assert q[0] == pytest.approx(0.04)  # 0.01 * 4 / 1
    assert np.all(q[:4] >= p[:4])


def test_queen_weights_real_districts(weights):
    assert weights.n == 735
    assert set(weights.islands_connected) >= {"LD-lakshadweep"}
    deg = np.asarray(weights.binary.sum(axis=1)).ravel()
    assert deg.min() >= 1
    assert (weights.binary != weights.binary.T).nnz == 0  # symmetric
    assert "MH-thane" in weights.neighbours("MH-mumbai-suburban")


def test_rate_never_imputed():
    r = metrics.rate_per_100k([10, 10, 10], [100000, np.nan, 0])
    assert r[0] == pytest.approx(10) and np.isnan(r[1]) and np.isnan(r[2])


def test_pct_change_zero_base():
    out = metrics.pct_change([5, 10], [0, 5])
    assert np.isnan(out[0]) and out[1] == pytest.approx(100)


def test_attach_population_static_and_yearly():
    df = pd.DataFrame({"district_id": ["a", "a", "b"], "year": [2020, 2021, 2020], "count": [1, 2, 3]})
    static = metrics.attach_population(df, pd.DataFrame({"district_id": ["a"], "population": [100.0]}))
    assert static["population"].tolist()[:2] == [100.0, 100.0] and np.isnan(static["population"].iloc[2])
    yearly = metrics.attach_population(df, pd.DataFrame({"district_id": ["a"], "year": [2020], "population": [100.0]}))
    assert yearly["population"].iloc[0] == 100 and np.isnan(yearly["population"].iloc[1])


def test_trend_test():
    up = temporal.trend_test(range(2010, 2020), np.arange(10) * 5 + 100)
    assert up["status"] == "ok" and up["slope_per_year"] == pytest.approx(5) and up["p_value"] < 0.01
    short = temporal.trend_test([2020, 2021], [1, 2])
    assert short["status"] == "insufficient_data"


def test_weekday_profile_uniformity():
    dates = pd.to_datetime(pd.date_range("2022-01-03", periods=700, freq="D"))
    res = temporal.weekday_profile(pd.DataFrame({"date": dates}))
    assert res["status"] == "ok" and res["test"]["p_value"] > 0.5


def test_seasonal_profile_stl():
    rows = [{"year": y, "month": m, "count": 100 + (20 if m in (6, 7) else 0) + (y - 2015)} for y in range(2015, 2020) for m in range(1, 13)]
    res = temporal.seasonal_profile(pd.DataFrame(rows))
    assert res["stl"] is not None and res["stl"]["seasonal_strength"] > 0.5
    jun = next(r for r in res["monthly_index"] if r["month"] == "Jun")
    assert jun["index"] > 1.1


def test_cosine_similarity_shares():
    rec = pd.DataFrame({"district_id": ["a", "a", "b", "b", "c", "c"], "category_id": ["x", "y"] * 3, "count": [10, 90, 100, 900, 90, 10]})
    shares = similarity.share_matrix(rec)
    top = similarity.most_similar(shares, "a", 2)
    assert top[0]["district_id"] == "b" and top[0]["cosine_similarity"] == pytest.approx(1.0)
    assert top[1]["cosine_similarity"] < 0.5


def test_kmeans_recovers_groups_and_neutral_names():
    rng = np.random.default_rng(0)
    df = pd.DataFrame(np.vstack([rng.normal(0, 0.3, (30, 3)), rng.normal(4, 0.3, (30, 3))]), columns=["f1", "f2", "f3"])
    raw, X, excluded = prepare_features(df, [])
    res = kmeans_clusters(raw, X)
    assert res["k"] == 2 and res["silhouette"] > 0.7 and not excluded
    assert {p["name"] for p in res["profiles"]} == {"Cluster A", "Cluster B"}
    assert cluster_name(-1) == "Noise"


def test_kde_grid_peak_near_points():
    rng = np.random.default_rng(1)
    pts = pd.DataFrame({"lon": 77.2 + rng.normal(0, 0.01, 300), "lat": 28.6 + rng.normal(0, 0.01, 300)})
    res = kde.kde_grid(pts, bandwidth_m=800)
    assert res["status"] == "ok" and res["bandwidth_m"] == 800
    peak = max(res["features"], key=lambda f: f["properties"]["density"])
    lon, lat = np.mean(peak["geometry"]["coordinates"][0][:4], axis=0)
    assert abs(lon - 77.2) < 0.02 and abs(lat - 28.6) < 0.02
    assert kde.kde_grid(pts.head(5))["status"] == "insufficient_data"
