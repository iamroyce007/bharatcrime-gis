"""Spatial weights for district polygons.

Queen contiguity (shared vertex or edge) is the default neighbourhood definition.
Island units with no contiguous neighbour (e.g. Andaman & Nicobar, Lakshadweep) are connected to their
k nearest districts by centroid distance in an equal-area projection; this is reported, never hidden.
"""
from __future__ import annotations

from dataclasses import dataclass

import geopandas as gpd
import numpy as np
from scipy import sparse
from sklearn.neighbors import NearestNeighbors

EQUAL_AREA = "ESRI:102028"


@dataclass
class SpatialWeights:
    ids: list[str]
    binary: sparse.csr_matrix  # w_ij in {0,1}, zero diagonal
    islands_connected: list[str]
    method: str

    @property
    def n(self) -> int:
        return len(self.ids)

    def row_standardised(self) -> sparse.csr_matrix:
        deg = np.asarray(self.binary.sum(axis=1)).ravel()
        deg[deg == 0] = 1
        return sparse.diags(1 / deg) @ self.binary

    def with_self(self) -> sparse.csr_matrix:
        return (self.binary + sparse.identity(self.n, format="csr")).tocsr()

    def subset(self, ids: list[str]) -> "SpatialWeights":
        index = {d: i for i, d in enumerate(self.ids)}
        idx = [index[d] for d in ids]
        sub = self.binary[idx][:, idx].tocsr()
        return SpatialWeights(list(ids), sub, [d for d in self.islands_connected if d in set(ids)], self.method)

    def neighbours(self, district_id: str) -> list[str]:
        i = self.ids.index(district_id)
        return [self.ids[j] for j in self.binary[i].indices]


def queen_weights(gdf: gpd.GeoDataFrame, id_col: str = "id", k_islands: int = 2) -> SpatialWeights:
    gdf = gdf.reset_index(drop=True)
    ids = gdf[id_col].astype(str).tolist()
    n = len(gdf)
    geoms = gdf.geometry.values
    tree = gdf.sindex
    left, right = tree.query(geoms, predicate="intersects")  # touching polygons intersect at the shared boundary
    mask = left != right
    rows, cols = left[mask], right[mask]
    W = sparse.coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()
    W.data[:] = 1.0
    W = ((W + W.T) > 0).astype(float).tocsr()

    deg = np.asarray(W.sum(axis=1)).ravel()
    islands = np.where(deg == 0)[0]
    connected: list[str] = []
    if len(islands) and n > 1:
        pts = gdf.to_crs(EQUAL_AREA).geometry.representative_point()
        xy = np.column_stack([pts.x, pts.y])
        nn = NearestNeighbors(n_neighbors=min(k_islands + 1, n)).fit(xy)
        W = W.tolil()
        for i in islands:
            _, idx = nn.kneighbors(xy[i: i + 1])
            for j in idx[0][1:]:
                W[i, j] = 1.0
                W[j, i] = 1.0
            connected.append(ids[i])
        W = W.tocsr()
    return SpatialWeights(ids, W, connected, f"queen contiguity (+{k_islands}-NN for islands)")


def knn_weights(xy: np.ndarray, ids: list[str], k: int = 6) -> SpatialWeights:
    n = len(ids)
    nn = NearestNeighbors(n_neighbors=min(k + 1, n)).fit(xy)
    _, idx = nn.kneighbors(xy)
    rows = np.repeat(np.arange(n), idx.shape[1] - 1)
    cols = idx[:, 1:].ravel()
    W = sparse.coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()
    W = ((W + W.T) > 0).astype(float).tocsr()
    return SpatialWeights(ids, W, [], f"{k}-nearest neighbours (symmetrised)")
