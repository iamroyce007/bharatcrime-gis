"""Spatial autocorrelation statistics implemented directly in NumPy (validated against PySAL/esda in tests).

Global Moran's I
    I = (n / S0) * Σ_i Σ_j w_ij (x_i − x̄)(x_j − x̄) / Σ_i (x_i − x̄)²
    Inference: normality approximation and a conditional-free permutation test (pseudo p-value).

Local Moran's I (LISA)
    I_i = (n − 1)(x_i − x̄) Σ_j w_ij (x_j − x̄) / Σ_k (x_k − x̄)², row-standardised W; conditional permutation inference.

Getis–Ord Gi*
    Gi* = (Σ_j w_ij x_j − x̄ Σ_j w_ij) / (S √[(n Σ_j w_ij² − (Σ_j w_ij)²)/(n − 1)])
    with w_ii = 1 (the "star" variant includes the unit itself). Gi* is itself a z-score.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import sparse, stats


@dataclass
class GlobalMoran:
    I: float
    expected_I: float
    variance_normal: float
    z_normal: float
    p_normal: float
    p_permutation: float | None
    permutations: int
    n: int


def _as_csr(W) -> sparse.csr_matrix:
    return W if sparse.issparse(W) else sparse.csr_matrix(W)


def global_morans_i(x: np.ndarray, W, permutations: int = 999, seed: int = 0) -> GlobalMoran:
    x = np.asarray(x, dtype=float)
    W = _as_csr(W).astype(float)
    n = len(x)
    z = x - x.mean()
    S0 = W.sum()
    denom = (z * z).sum()
    if n < 3 or denom == 0 or S0 == 0:
        return GlobalMoran(np.nan, np.nan, np.nan, np.nan, np.nan, None, 0, n)
    I = (n / S0) * (z @ (W @ z)) / denom
    EI = -1.0 / (n - 1)
    Wsym = W + W.T
    S1 = 0.5 * Wsym.multiply(Wsym).sum()
    S2 = ((np.asarray(W.sum(axis=1)).ravel() + np.asarray(W.sum(axis=0)).ravel()) ** 2).sum()
    var_norm = (n * n * S1 - n * S2 + 3 * S0 * S0) / ((n * n - 1) * S0 * S0) - EI ** 2
    z_norm = (I - EI) / np.sqrt(var_norm)
    p_norm = 2 * (1 - stats.norm.cdf(abs(z_norm)))
    p_sim = None
    if permutations:
        rng = np.random.default_rng(seed)
        sims = np.empty(permutations)
        for k in range(permutations):
            zp = rng.permutation(z)
            sims[k] = (n / S0) * (zp @ (W @ zp)) / denom
        larger = (sims >= I).sum()
        if permutations - larger < larger:
            larger = permutations - larger
        p_sim = (larger + 1.0) / (permutations + 1.0)
    return GlobalMoran(float(I), EI, float(var_norm), float(z_norm), float(p_norm), p_sim, permutations, n)


def local_morans_i(x: np.ndarray, W_row: sparse.csr_matrix, permutations: int = 999, seed: int = 0):
    """Returns (Is, p_sim, quadrant) where quadrant ∈ {HH, LH, LL, HL}."""
    x = np.asarray(x, dtype=float)
    W = _as_csr(W_row)
    n = len(x)
    z = (x - x.mean())
    scale = (n - 1) / (z * z).sum()  # esda convention: I_i = (n−1) z_i Σ_j w_ij z_j / Σ z²
    lag = W @ z
    Is = scale * z * lag
    quadrant = np.where(z >= 0, np.where(lag >= 0, "HH", "HL"), np.where(lag >= 0, "LH", "LL"))
    p_sim = np.full(n, np.nan)
    if permutations:
        # Conditional randomisation: x_i fixed, neighbours drawn from the other n−1 values. One matrix of random
        # draws is shared across units (as in esda's crand), which keeps this O(permutations × k) per unit.
        rng = np.random.default_rng(seed)
        W_lil = W.tolil()
        kmax = max((len(r) for r in W_lil.rows), default=0)
        if kmax:
            draws = np.array([rng.choice(n - 1, size=kmax, replace=False) for _ in range(permutations)])
            for i in range(n):
                k = len(W_lil.rows[i])
                if k == 0:
                    continue
                weights = np.asarray(W_lil.data[i], dtype=float)
                idx = draws[:, :k]
                idx = idx + (idx >= i)  # skip unit i itself
                sims = scale * z[i] * (z[idx] @ weights)
                larger = (sims >= Is[i]).sum()
                larger = min(larger, permutations - larger)  # folded pseudo p-value, as in esda
                p_sim[i] = (larger + 1.0) / (permutations + 1.0)
    return Is, p_sim, quadrant


def getis_ord_gi_star(x: np.ndarray, W_binary: sparse.csr_matrix) -> tuple[np.ndarray, np.ndarray]:
    """Analytical Gi* z-scores and two-sided normal p-values. `W_binary` must NOT include the diagonal."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    W = (_as_csr(W_binary) + sparse.identity(n, format="csr")).tocsr()
    xbar = x.mean()
    s = np.sqrt((x ** 2).mean() - xbar ** 2)
    wsum = np.asarray(W.sum(axis=1)).ravel()
    w2sum = np.asarray(W.multiply(W).sum(axis=1)).ravel()
    num = W @ x - xbar * wsum
    den = s * np.sqrt((n * w2sum - wsum ** 2) / (n - 1))
    with np.errstate(divide="ignore", invalid="ignore"):
        zs = np.where(den > 0, num / den, np.nan)
    p = 2 * (1 - stats.norm.cdf(np.abs(zs)))
    return zs, p


def benjamini_hochberg(p: np.ndarray) -> np.ndarray:
    """False-discovery-rate adjusted p-values (q-values). NaNs are preserved."""
    p = np.asarray(p, dtype=float)
    out = np.full_like(p, np.nan)
    ok = ~np.isnan(p)
    pv = p[ok]
    m = len(pv)
    if m == 0:
        return out
    order = np.argsort(pv)
    ranked = pv[order] * m / np.arange(1, m + 1)
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    adj = np.empty(m)
    adj[order] = np.clip(ranked, 0, 1)
    out[ok] = adj
    return out


GI_CLASSES = {
    "hot_99": "High-value statistically significant cluster (99% confidence)",
    "hot_95": "High-value statistically significant cluster (95% confidence)",
    "hot_90": "High-value statistically significant cluster (90% confidence)",
    "cold_99": "Low-value statistically significant cluster (99% confidence)",
    "cold_95": "Low-value statistically significant cluster (95% confidence)",
    "cold_90": "Low-value statistically significant cluster (90% confidence)",
    "not_significant": "Not statistically significant",
    "insufficient_data": "Insufficient data",
}


def classify_gi(z: float, p: float) -> str:
    if z is None or p is None or np.isnan(z) or np.isnan(p):
        return "insufficient_data"
    side = "hot" if z > 0 else "cold"
    if p <= 0.01:
        return f"{side}_99"
    if p <= 0.05:
        return f"{side}_95"
    if p <= 0.10:
        return f"{side}_90"
    return "not_significant"
