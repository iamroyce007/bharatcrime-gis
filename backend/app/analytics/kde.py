"""Kernel Density Estimation over point-level records.

    f̂(s) = 1/(n h²) Σ_i K(‖s − s_i‖ / h),   K = Gaussian kernel

Computed in an equal-area projection (metres) so the bandwidth h is a physical distance, and reported as
estimated recorded incidents per km² (density × n). Only applicable when point-level data exist.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from pyproj import Transformer
from sklearn.neighbors import KernelDensity

_TO_M = Transformer.from_crs(4326, "ESRI:102028", always_xy=True)
_TO_DEG = Transformer.from_crs("ESRI:102028", 4326, always_xy=True)


def scott_bandwidth(xy: np.ndarray) -> float:
    n = len(xy)
    sigma = np.mean(xy.std(axis=0, ddof=1))
    return float(sigma * n ** (-1.0 / 6.0))


def kde_grid(points: pd.DataFrame, bandwidth_m: float | None = None, cell_m: float | None = None,
             max_cells: int = 12000, threshold: float = 0.02) -> dict:
    if len(points) < 10:
        return {"status": "insufficient_data", "message": "At least 10 point records are needed for KDE.", "features": []}
    x, y = _TO_M.transform(points["lon"].to_numpy(), points["lat"].to_numpy())
    xy = np.column_stack([x, y])
    h = float(bandwidth_m or scott_bandwidth(xy))
    minx, miny = xy.min(axis=0) - 2 * h
    maxx, maxy = xy.max(axis=0) + 2 * h
    width, height = maxx - minx, maxy - miny
    cell = cell_m or max(np.sqrt(width * height / max_cells), h / 3)
    nx, ny = max(int(width / cell), 1), max(int(height / cell), 1)
    gx = minx + (np.arange(nx) + 0.5) * cell
    gy = miny + (np.arange(ny) + 0.5) * cell
    GX, GY = np.meshgrid(gx, gy)
    grid = np.column_stack([GX.ravel(), GY.ravel()])
    kde = KernelDensity(bandwidth=h, kernel="gaussian", algorithm="ball_tree", rtol=1e-4).fit(xy)
    dens = np.exp(kde.score_samples(grid)) * len(xy) * 1e6  # expected incidents per km²
    peak = float(dens.max())
    keep = dens >= threshold * peak
    features = []
    half = cell / 2
    for (cx, cy), d in zip(grid[keep], dens[keep]):
        xs = [cx - half, cx + half, cx + half, cx - half, cx - half]
        ys = [cy - half, cy - half, cy + half, cy + half, cy - half]
        lon, lat = _TO_DEG.transform(xs, ys)
        features.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[round(a, 5), round(b, 5)] for a, b in zip(lon, lat)]]},
                         "properties": {"density": round(float(d), 4), "relative": round(float(d) / peak, 4)}})
    return {
        "status": "ok",
        "n_points": int(len(xy)),
        "bandwidth_m": round(h, 1),
        "bandwidth_rule": "user" if bandwidth_m else "Scott's rule (σ·n^(−1/6))",
        "cell_size_m": round(float(cell), 1),
        "peak_density_per_km2": round(peak, 3),
        "type": "FeatureCollection",
        "features": features,
    }
