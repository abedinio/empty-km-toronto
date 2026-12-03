"""Batch dispatch: match waiting requests to available vehicles.

Both functions take request positions (R,2), vehicle positions (V,2) and a
function mapping straight-line km -> pickup minutes; they return a list of
(request_index, vehicle_index, pickup_min) pairs.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree


def _candidates(req_xy, veh_xy, k):
    tree = cKDTree(veh_xy)
    k = min(k, len(veh_xy))
    dist, idx = tree.query(req_xy, k=k)
    if k == 1:
        dist, idx = dist[:, None], idx[:, None]
    return tree, dist / 1000.0, idx


def greedy(req_xy, veh_xy, pickup_min_fn, max_pickup_min, k=16):
    """First-come-first-served: each request (in the given order) takes its nearest free vehicle."""
    R, V = len(req_xy), len(veh_xy)
    if R == 0 or V == 0:
        return []
    tree, dist, idx = _candidates(req_xy, veh_xy, k)
    taken = np.zeros(V, bool)
    out = []
    for r in range(R):
        if taken.all():
            break
        j = None
        for c in range(dist.shape[1]):
            if not taken[idx[r, c]]:
                j, dkm = idx[r, c], dist[r, c]
                break
        if j is None:  # all k nearest taken: widen search
            kk = min(V, dist.shape[1] * 8)
            d2, i2 = tree.query(req_xy[r], k=kk)
            d2, i2 = np.atleast_1d(d2), np.atleast_1d(i2)
            free = ~taken[i2]
            if not free.any():
                continue
            c = np.argmax(free)
            j, dkm = i2[c], d2[c] / 1000.0
        pm = float(pickup_min_fn(dkm))
        if pm > max_pickup_min:
            continue
        taken[j] = True
        out.append((r, int(j), pm))
    return out


def hungarian(req_xy, veh_xy, pickup_min_fn, max_pickup_min, k=24):
    """Minimise total pickup minutes over the batch (candidates: k nearest per request).
    Requests left without a feasible candidate fall back to greedy on the remaining vehicles."""
    R, V = len(req_xy), len(veh_xy)
    if R == 0 or V == 0:
        return []
    _, dist, idx = _candidates(req_xy, veh_xy, k)
    cand = np.unique(idx)
    col = {v: i for i, v in enumerate(cand)}
    BIG = 1e6
    cost = np.full((R, len(cand)), BIG)
    pm = pickup_min_fn(dist)
    for r in range(R):
        for c in range(idx.shape[1]):
            if pm[r, c] <= max_pickup_min:
                cost[r, col[idx[r, c]]] = pm[r, c]
    rows, cols = linear_sum_assignment(cost)
    out = [(int(r), int(cand[c]), float(cost[r, c])) for r, c in zip(rows, cols) if cost[r, c] < BIG]
    done_r = {a for a, _, _ in out}
    left = np.array([r for r in range(R) if r not in done_r], int)
    used = np.zeros(V, bool)
    used[[b for _, b, _ in out]] = True
    free_v = np.flatnonzero(~used)
    if len(left) and len(free_v):
        for a, b, c in greedy(req_xy[left], veh_xy[free_v], pickup_min_fn, max_pickup_min):
            out.append((int(left[a]), int(free_v[b]), c))
    return out
