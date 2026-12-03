"""Run the minimum-fleet bound for the representative days (Step 9)."""
import json
import sys

import pandas as pd

from . import config
from .paths import INTERIM, PROCESSED
from .scenario import build
from .sim.minfleet import min_fleet, toy_check


def main(dates=None):
    cfg = config.load()
    print("toy:", toy_check())
    out = []
    for date in dates or [cfg["rep_weekday"], cfg["rep_saturday"]]:
        ctx, _, _ = build(date, cfg)
        f = sorted((INTERIM / "trips").glob(f"trips_{date}_1_{cfg['placement']}_1.0_None_{cfg['trip_cv']}.parquet"))
        t = pd.read_parquet(f[0])
        t = t[(t.t_request >= 240) & (t.t_request < 1680)]
        for slack in (0.0, cfg["sim"]["target_mean_wait_min"]):
            r = min_fleet(t, ctx.tm, board_min=cfg["sim"]["board_min"], slack=slack,
                          delta_max=cfg["minfleet"]["delta_max_min"], k=cfg["minfleet"]["k_candidates"])
            r.update(date=date, slack_min=slack, ontrip_km=float(t.ontrip_km.sum()))
            r["empty_share"] = r["enroute_km_chained"] / (r["enroute_km_chained"] + r["ontrip_km"])
            print(json.dumps(r), flush=True)
            out.append(r)
    pd.DataFrame(out).to_csv(PROCESSED / "minfleet.csv", index=False)


if __name__ == "__main__":
    main(sys.argv[1:] or None)
