"""District feature-space clustering and geographic point clustering.

Feature vectors (per district, one year):
    <category>_rate per 100k (log1p transformed), population_density (log1p), context variables.
All features are z-standardised so each contributes comparably to Euclidean distance.

Clusters are named neutrally (Cluster A, B, C …) and described only by their statistical profile.
"""
from __future__ import annotations

import string

import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN, HDBSCAN, KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import StandardScaler

EARTH_RADIUS_M = 6_371_008.8


def cluster_name(label: int) -> str:
    if label < 0:
        return "Noise"
    letters = string.ascii_uppercase
    return f"Cluster {letters[label]}" if label < 26 else f"Cluster {label + 1}"


def prepare_features(features: pd.DataFrame, log_columns: list[str]) -> tuple[pd.DataFrame, np.ndarray, list[str]]:
    df = features.copy()
    for c in log_columns:
        if c in df:
            df[c] = np.log1p(df[c].clip(lower=0))
    complete = df.dropna()
    X = StandardScaler().fit_transform(complete.to_numpy(dtype=float)) if len(complete) else np.empty((0, df.shape[1]))
    excluded = sorted(set(df.index) - set(complete.index))
    return complete, X, excluded


def _profiles(raw: pd.DataFrame, X: np.ndarray, labels: np.ndarray, columns: list[str]) -> list[dict]:
    zdf = pd.DataFrame(X, index=raw.index, columns=columns)
    out = []
    for lab in sorted(set(labels)):
        mask = labels == lab
        zmean = zdf[mask].mean()
        order = zmean.abs().sort_values(ascending=False)
        top = [{"feature": f, "z_mean": round(float(zmean[f]), 3),
                "direction": "above national mean" if zmean[f] > 0 else "below national mean"} for f in order.index[:4]]
        out.append({
            "label": int(lab), "name": cluster_name(int(lab)), "size": int(mask.sum()),
            "feature_means": {c: round(float(v), 4) for c, v in raw[mask].mean().items()},
            "feature_z_means": {c: round(float(v), 3) for c, v in zmean.items()},
            "distinguishing_features": top,
            "summary": "; ".join(f"{t['feature']} {t['direction']} ({t['z_mean']:+.2f} SD)" for t in top[:3]),
        })
    return out


def kmeans_clusters(raw: pd.DataFrame, X: np.ndarray, k: int | None = None, k_range=range(2, 9), seed: int = 42) -> dict:
    if len(X) < 10:
        return {"status": "insufficient_data", "message": "Fewer than 10 districts with complete features."}
    diagnostics = []
    if k is None:
        best = (None, -1)
        for kk in k_range:
            if kk >= len(X):
                break
            lab = KMeans(n_clusters=kk, n_init=10, random_state=seed).fit_predict(X)
            s = silhouette_score(X, lab)
            diagnostics.append({"k": kk, "silhouette": round(float(s), 4)})
            if s > best[1]:
                best = (kk, s)
        k = best[0]
    model = KMeans(n_clusters=k, n_init=20, random_state=seed).fit(X)
    labels = model.labels_
    return {
        "status": "ok", "method": "K-Means", "k": int(k), "k_selection": "user" if not diagnostics else "max silhouette over k=2..8",
        "silhouette": round(float(silhouette_score(X, labels)), 4), "diagnostics": diagnostics,
        "labels": labels, "profiles": _profiles(raw, X, labels, list(raw.columns)),
    }


def suggest_eps(X: np.ndarray, min_samples: int) -> float:
    """k-distance heuristic: 90th percentile of distances to the min_samples-th neighbour."""
    nn = NearestNeighbors(n_neighbors=min(min_samples, len(X))).fit(X)
    d, _ = nn.kneighbors(X)
    return float(np.quantile(d[:, -1], 0.9))


def dbscan_clusters(raw: pd.DataFrame, X: np.ndarray, eps: float | None = None, min_samples: int = 8) -> dict:
    if len(X) < min_samples:
        return {"status": "insufficient_data", "message": "Too few districts with complete features."}
    eps = eps or suggest_eps(X, min_samples)
    labels = DBSCAN(eps=eps, min_samples=min_samples).fit_predict(X)
    real = labels[labels >= 0]
    sil = silhouette_score(X[labels >= 0], real) if len(set(real)) > 1 else None
    return {"status": "ok", "method": "DBSCAN", "eps": round(eps, 4), "min_samples": min_samples,
            "n_clusters": int(len(set(real))), "noise": int((labels < 0).sum()),
            "silhouette_non_noise": None if sil is None else round(float(sil), 4),
            "labels": labels, "profiles": _profiles(raw, X, labels, list(raw.columns))}


def hdbscan_clusters(raw: pd.DataFrame, X: np.ndarray, min_cluster_size: int = 15) -> dict:
    if len(X) < min_cluster_size:
        return {"status": "insufficient_data", "message": "Too few districts with complete features."}
    labels = HDBSCAN(min_cluster_size=min_cluster_size).fit_predict(X)
    real = labels[labels >= 0]
    sil = silhouette_score(X[labels >= 0], real) if len(set(real)) > 1 else None
    return {"status": "ok", "method": "HDBSCAN (scikit-learn)", "min_cluster_size": min_cluster_size,
            "n_clusters": int(len(set(real))), "noise": int((labels < 0).sum()),
            "silhouette_non_noise": None if sil is None else round(float(sil), 4),
            "labels": labels, "profiles": _profiles(raw, X, labels, list(raw.columns))}


def pca_projection(X: np.ndarray, columns: list[str]) -> dict:
    if len(X) < 3:
        return {"coords": np.empty((0, 2)), "explained_variance": [], "loadings": {}}
    pca = PCA(n_components=2).fit(X)
    return {"coords": pca.transform(X), "explained_variance": [round(float(v), 4) for v in pca.explained_variance_ratio_],
            "loadings": {c: [round(float(a), 3), round(float(b), 3)] for c, a, b in zip(columns, pca.components_[0], pca.components_[1])}}


def point_dbscan(points: pd.DataFrame, eps_m: float = 750, min_samples: int = 25) -> dict:
    """Geographic DBSCAN on point records using the haversine metric (eps in metres)."""
    if len(points) < min_samples:
        return {"status": "insufficient_data", "message": "Too few point records."}
    coords = np.radians(points[["lat", "lon"]].to_numpy())
    labels = DBSCAN(eps=eps_m / EARTH_RADIUS_M, min_samples=min_samples, metric="haversine", algorithm="ball_tree").fit_predict(coords)
    clusters = []
    for lab in sorted(set(labels) - {-1}):
        sub = points[labels == lab]
        clusters.append({"label": int(lab), "name": cluster_name(int(lab)), "size": int(len(sub)),
                         "centroid": [round(float(sub.lon.mean()), 5), round(float(sub.lat.mean()), 5)],
                         "bbox": [round(float(sub.lon.min()), 5), round(float(sub.lat.min()), 5), round(float(sub.lon.max()), 5), round(float(sub.lat.max()), 5)]})
    return {"status": "ok", "method": "DBSCAN (haversine)", "eps_m": eps_m, "min_samples": min_samples,
            "n_clusters": len(clusters), "noise": int((labels < 0).sum()), "labels": labels, "clusters": clusters}
