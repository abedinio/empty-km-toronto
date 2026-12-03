"""P2 rebalancing: move surplus idle vehicles toward wards whose expected
requests over the next horizon exceed their idle supply (nearest first)."""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree


def plan(idle_ward: np.ndarray, idle_xy: np.ndarray, expected: np.ndarray, ward_xy: np.ndarray,
         max_km: float, rng) -> list[tuple[int, int]]:
    """idle_ward: ward index (0..W-1) of each idle vehicle (-1 = outside);
    expected: expected requests per ward over the horizon; ward_xy: demand-weighted ward centres.
    Returns (idle_vehicle_index, target_ward) moves."""
    W = len(expected)
    if len(idle_ward) == 0 or expected.sum() <= 0:
        return []
    have = np.bincount(idle_ward[idle_ward >= 0], minlength=W).astype(float)
    target = len(idle_ward) * expected / expected.sum()
    # deficit measured against expected demand, but never ask for more than the proportional share
    deficit = np.floor(np.minimum(target, expected) - have).astype(int)
    surplus_v = []
    for w in range(W):
        ex = int(np.floor(have[w] - target[w]))
        if ex > 0:
            members = np.flatnonzero(idle_ward == w)
            surplus_v.extend(rng.choice(members, min(ex, len(members)), replace=False).tolist())
    surplus_v.extend(np.flatnonzero(idle_ward < 0).tolist())
    if not surplus_v or (deficit <= 0).all():
        return []
    surplus_v = np.array(surplus_v)
    free = np.ones(len(surplus_v), bool)
    tree = cKDTree(idle_xy[surplus_v])
    moves = []
    for w in np.argsort(-deficit):
        need = deficit[w]
        if need <= 0 or not free.any():
            break
        k = min(len(surplus_v), need * 4 + 8)
        d, i = tree.query(ward_xy[w], k=k)
        d, i = np.atleast_1d(d), np.atleast_1d(i)
        for dd, ii in zip(d, i):
            if need <= 0 or dd / 1000 > max_km:
                break
            if free[ii]:
                free[ii] = False
                moves.append((int(surplus_v[ii]), int(w)))
                need -= 1
    return moves
