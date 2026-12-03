"""Minimum fleet lower bound (Vazifeh et al., Nature 2018), Step 9.

Nodes are trips. Edge i -> j when a vehicle finishing trip i can reach the
pickup of trip j in time: end_i + empty_min(d_i -> o_j) <= start_j + slack,
with connection time start_j - end_i <= delta_max_min. The minimum number of
vehicles that covers every trip is N_trips - |maximum bipartite matching|.

This assumes perfect foresight of the whole day, so it is a bound that no
real-time dispatcher can reach. Pruning edges to the K best per trip can only
make the result larger, so the bound reported is conservative with respect to
that pruning.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_flow

from ..travel import TravelModel


def build_edges(trips: pd.DataFrame, tm: TravelModel, board_min=1.0, slack=0.0, delta_max=15.0, k=50,
                block=512):
    t = trips.sort_values("t_request").reset_index(drop=True)
    start = t.t_request.to_numpy()
    end = start + board_min + t.ontrip_min.to_numpy()
    ox, oy = t.o_x.to_numpy(), t.o_y.to_numpy()
    dx, dy = t.d_x.to_numpy(), t.d_y.to_numpy()
    order = np.argsort(end)
    rows, cols, km = [], [], []
    for b0 in range(0, len(order), block):
        ii = order[b0:b0 + block]
        lo = np.searchsorted(start, end[ii].min() - slack, "left")
        hi = np.searchsorted(start, end[ii].max() + delta_max, "right")
        if hi <= lo:
            continue
        jj = np.arange(lo, hi)
        gap = start[jj][None, :] - end[ii][:, None]               # connection time
        ok = (gap >= -slack) & (gap <= delta_max)
        dkm = np.hypot(dx[ii][:, None] - ox[jj][None, :], dy[ii][:, None] - oy[jj][None, :]) / 1000
        rk = tm.road_km(dkm)
        hour = (end[ii] // 60).astype(int) % 24
        v = np.asarray(tm.speed_kmh)[hour] * tm.empty_speed_factor
        emin = rk / v[:, None] * 60
        ok &= emin <= gap + slack
        ok &= jj[None, :] != ii[:, None]
        gap_m = np.where(ok, gap, np.inf)
        kk = min(k, gap_m.shape[1])
        best = np.argpartition(gap_m, kk - 1, axis=1)[:, :kk]
        for r in range(len(ii)):
            c = best[r][np.isfinite(gap_m[r, best[r]])]
            rows.append(np.full(len(c), ii[r]))
            cols.append(jj[c])
            km.append(rk[r, c])
    rows, cols, km = np.concatenate(rows), np.concatenate(cols), np.concatenate(km)
    return len(t), rows, cols, km


def min_fleet(trips: pd.DataFrame, tm: TravelModel, **kw) -> dict:
    """Maximum bipartite matching solved as unit-capacity max flow (Dinic), which scales to a full day
    (scipy's maximum_bipartite_matching stalls on graphs of this size)."""
    n, rows, cols, km = build_edges(trips, tm, **kw)
    S, T = 2 * n, 2 * n + 1
    r = np.concatenate([np.full(n, S), rows, n + np.arange(n)])
    c = np.concatenate([np.arange(n), n + cols, np.full(n, T)])
    g = csr_matrix((np.ones(len(r), np.int32), (r, c)), shape=(2 * n + 2, 2 * n + 2))
    g.sum_duplicates()
    g.data[:] = 1
    res = maximum_flow(g, S, T, method="dinic")
    f = res.flow.tocoo()
    m = (f.data > 0) & (f.row < n) & (f.col >= n) & (f.col < 2 * n)
    mi, mj = f.row[m], f.col[m] - n
    lookup = pd.Series(km, index=pd.MultiIndex.from_arrays([rows, cols]))
    lookup = lookup[~lookup.index.duplicated()]
    enr = lookup.reindex(pd.MultiIndex.from_arrays([mi, mj])).to_numpy()
    return {"trips": int(n), "edges": int(len(rows)), "matched": int(res.flow_value),
            "min_fleet": int(n - res.flow_value), "enroute_km_chained": float(np.nansum(enr))}


def toy_check():
    """Three trips on a line, hand-computable: A ends where B starts in time, C overlaps both -> 2 vehicles."""
    tm = TravelModel(1.0, 1.0, [60.0] * 24, 1.0, 0.0)  # 1 km/min
    trips = pd.DataFrame({"t_request": [0.0, 10.0, 5.0], "ontrip_min": [4.0, 4.0, 20.0],
                          "o_x": [0, 5000, 0], "o_y": [0, 0, 0], "d_x": [5000, 9000, 1000], "d_y": [0, 0, 0]})
    return min_fleet(trips, tm, board_min=1.0)
