import yaml

from .paths import ROOT, PROCESSED


def load() -> dict:
    with open(ROOT / "config.yaml") as f:
        cfg = yaml.safe_load(f)
    rd = PROCESSED / "rep_days.yaml"  # resolved 'auto' values written by ptc_summary
    if rd.exists():
        with open(rd) as f:
            auto = yaml.safe_load(f)
        for k in ("rep_weekday", "rep_saturday"):
            if cfg.get(k) == "auto":
                cfg[k] = auto[k]
        if cfg["sim"].get("target_mean_wait_min") == "auto":
            cfg["sim"]["target_mean_wait_min"] = auto["target_mean_wait_min"]
        cfg["auto"] = auto
    return cfg
