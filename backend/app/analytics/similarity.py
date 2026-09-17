"""District crime-composition similarity.

Each district is represented by its category *share* vector p (Σ p_k = 1), which removes the effect of
district size. Similarity is cosine similarity:  cos(p, q) = p·q / (‖p‖ ‖q‖) ∈ [0, 1] for non-negative shares.
Jensen–Shannon distance is also reported as a divergence-based alternative for probability vectors.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.spatial.distance import jensenshannon


def share_matrix(records: pd.DataFrame) -> pd.DataFrame:
    """records: [district_id, category_id, count] -> district × category share matrix."""
    wide = records.pivot_table(index="district_id", columns="category_id", values="count", aggfunc="sum", fill_value=0)
    totals = wide.sum(axis=1)
    wide = wide[totals > 0]
    return wide.div(wide.sum(axis=1), axis=0)


def cosine_similarity_to(shares: pd.DataFrame, district_id: str) -> pd.Series:
    M = shares.to_numpy(dtype=float)
    norms = np.linalg.norm(M, axis=1)
    v = shares.loc[district_id].to_numpy(dtype=float)
    sims = (M @ v) / (norms * np.linalg.norm(v))
    return pd.Series(sims, index=shares.index)


def most_similar(shares: pd.DataFrame, district_id: str, k: int = 10) -> list[dict]:
    if district_id not in shares.index:
        return []
    sims = cosine_similarity_to(shares, district_id).drop(district_id).sort_values(ascending=False).head(k)
    v = shares.loc[district_id].to_numpy()
    return [{"district_id": d, "cosine_similarity": round(float(s), 4),
             "jensen_shannon_distance": round(float(jensenshannon(v, shares.loc[d].to_numpy(), base=2)), 4)} for d, s in sims.items()]


def pairwise(shares: pd.DataFrame, a: str, b: str) -> dict:
    va, vb = shares.loc[a].to_numpy(), shares.loc[b].to_numpy()
    cos = float(va @ vb / (np.linalg.norm(va) * np.linalg.norm(vb)))
    return {"cosine_similarity": round(cos, 4), "jensen_shannon_distance": round(float(jensenshannon(va, vb, base=2)), 4)}
