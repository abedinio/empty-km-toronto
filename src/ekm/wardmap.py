"""Figure 7 input: simulated empty km by ward (P2 rebalancing + C2 depots at the sized fleet).

Empty legs are attributed to the ward of their destination (pickup ward for
en-route legs). Rebalancing/depot legs cut short by a dispatch are counted in
full here (gross), so this map slightly overstates rebalancing km.
"""
import sys

import numpy as np
import pandas as pd

from . import config
from .paths import PROCESSED
from .sim.core import KM_CATS, Simulator
from .sizing import _trips, params


def main(date=None, policy="P2_rebalance", charging="C2_depots"):
    cfg = config.load()
    date = date or cfg["rep_weekday"]
    sz = pd.read_csv(PROCESSED / f"sizing_{date}.csv")
    n = int(sz[(sz.policy == policy) & (sz.charging == charging)].fleet_needed.iloc[0])
    rows = []
    for seed in cfg["seeds"][:3]:
        ctx, trips = _trips(date, seed, cfg, cfg["placement"], 1.0, None, cfg["trip_cv"])
        s = Simulator(ctx, trips, n, params(cfg, policy, charging), seed=seed)
        s.run()
        rows.append(s.ward_km)
    wk = np.mean(rows, axis=0)
    out = pd.DataFrame(wk, columns=[f"km_{c}" for c in KM_CATS])
    out.insert(0, "code", ctx.ward_codes)
    out["empty_km"] = out[[f"km_{c}" for c in KM_CATS if c != "ontrip"]].sum(1)
    out.to_csv(PROCESSED / f"ward_empty_km_{date}.csv", index=False)
    print(out.sort_values("empty_km", ascending=False).head().round(0))


if __name__ == "__main__":
    main(*(sys.argv[1:2]))
