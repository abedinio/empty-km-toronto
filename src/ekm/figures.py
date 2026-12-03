"""Figures 1-9 (PNG + a CSV data table next to each). Skips any figure whose inputs are missing.

Palette: validated categorical order (blue, orange, aqua, yellow, magenta, green,
violet, red); sequential = one hue light->dark. Titles state the finding.
"""
from __future__ import annotations

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from . import config  # noqa: E402
from .paths import FIGS, PROCESSED  # noqa: E402

C = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TXT, TXT2, GRID = "#191919", "#666666", "#e6e6e6"
POL = {"P1_park": "P1 park in place", "P2_rebalance": "P2 rebalance", "P3_depot": "P3 return to depot"}
POL_C = {"P1_park": C[0], "P2_rebalance": C[1], "P3_depot": C[2]}
ALT = {}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": TXT2, "axes.labelcolor": TXT,
    "xtick.color": TXT2, "ytick.color": TXT2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titleweight": "bold", "axes.titlesize": 11,
    "figure.dpi": 150, "savefig.bbox": "tight", "lines.linewidth": 2, "legend.frameon": False,
})


TITLES = False  # the report's figure cards carry the titles; set True for standalone PNGs


def title(fig, text, **kw):
    if TITLES:
        fig.suptitle(text, **kw)


def save(fig, name, table: pd.DataFrame, alt: str):
    fig.savefig(FIGS / f"{name}.png")
    plt.close(fig)
    table.to_csv(FIGS / f"{name}.csv", index=False)
    ALT[name] = alt
    print("wrote", name)


def pct(ax, axis="y"):
    f = matplotlib.ticker.PercentFormatter(1.0, decimals=0)
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(f)


def fig1(cfg):
    h = pd.read_csv(PROCESSED / f"hourly_measures_{cfg['month']}.csv")
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
    lab = {"M1_routed": "M1 routed km (City definition)", "M2_mixed": "M2 routed empty / reported on-trip",
           "M3_time": "M3 share of logged-in time"}
    for ax, dt in zip(axs, ["weekday", "weekend"]):
        s = h[h.daytype == dt]
        for i, (k, v) in enumerate(lab.items()):
            ax.plot(s.hour, s[k], color=C[i], label=v)
        ax.set_title(f"{dt.capitalize()}s, September 2026", fontweight="normal")
        ax.set_xlabel("Hour of day (local)")
        ax.set_xticks(range(0, 24, 3))
        pct(ax)
    axs[0].set_ylabel("Empty share")
    axs[0].legend(loc="upper right", fontsize=8)
    axs[0].set_ylim(0, 0.6)
    title(fig, "Ride-hail runs emptiest overnight; by distance, about 1 km in 4-5 is empty at peak",
                 fontweight="bold", x=0.02, ha="left")
    save(fig, "fig1_empty_share_by_hour", h[["daytype", "hour", *lab]],
         "Two line charts (weekdays, weekends) of three empty-share measures by hour of day, September 2026. "
         "Distance-based measures run 16-32%; time-based 30-54%, highest overnight.")


def fig2(cfg):
    m = pd.read_csv(PROCESSED / "monthly_measures.csv", parse_dates=["dt"])
    fig, axs = plt.subplots(2, 1, figsize=(10, 6), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
    for i, (k, v) in enumerate({"M1_routed": "M1 routed km", "M2_mixed": "M2 mixed", "M3_time": "M3 time"}.items()):
        axs[0].plot(m.dt, m[k], color=C[i], label=v)
    axs[0].axhline(cfg["benchmarks"]["paper_empty_share_2025"], color=TXT2, ls="--", lw=1)
    axs[0].text(m.dt.iloc[2], cfg["benchmarks"]["paper_empty_share_2025"] + 0.01,
                "Young, Allen & Wang: ~1/3 of km in 2025", color=TXT2, fontsize=8)
    axs[0].set_ylabel("Empty share")
    pct(axs[0])
    axs[0].legend(loc="upper right", ncol=3, fontsize=8)
    axs[0].set_ylim(0, 0.65)
    axs[1].plot(m.dt, m.active_vehicles / 1000, color=C[0], label="Active vehicles per day")
    axs[1].plot(m.dt, m.reported_trips_started / 10000, color=C[1], label="Trips per day (x10,000)")
    axs[1].set_ylabel("Thousands")
    axs[1].legend(loc="upper left", fontsize=8)
    title(fig, "Empty driving fell from ~35% of routed km in 2025 to ~23% by Sept 2026 as trips grew",
                 fontweight="bold", x=0.02, ha="left")
    save(fig, "fig2_monthly_trend", m[["dt", "M1_routed", "M2_mixed", "M3_time", "active_vehicles",
                                        "reported_trips_started"]],
         "Monthly empty-share lines 2020-2026 with a second panel of active vehicles and trips per day.")


def fig3(cfg):
    s = pd.read_csv(PROCESSED / f"supply_by_hour_{cfg['month']}.csv", parse_dates=["t_local"])
    d = s[s.t_local.dt.strftime("%Y-%m-%d") == cfg["rep_weekday"]]
    fig, axs = plt.subplots(2, 1, figsize=(10, 6), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
    axs[0].fill_between(d.t_local.dt.hour, d.vehicles_engaged, d.vehicles_online, color=C[1], alpha=0.35, lw=0,
                        label="Logged in, available (no rider assigned)")
    axs[0].plot(d.t_local.dt.hour, d.vehicles_online, color=C[1], label="Vehicles logged in (avg in hour)")
    axs[0].plot(d.t_local.dt.hour, d.vehicles_engaged, color=C[0], label="Vehicles en route / waiting / on trip")
    axs[0].set_ylabel("Vehicles")
    axs[0].legend(loc="upper left", fontsize=8)
    axs[1].bar(d.t_local.dt.hour, d.trips_started, color=C[0], width=0.8)
    axs[1].set_ylabel("Trips started")
    axs[1].set_xlabel("Hour of day (local)")
    axs[1].set_xticks(range(0, 24, 2))
    title(fig, f"Supply tracks demand closely; the idle margin is widest late evening ({cfg['rep_weekday']})",
                 fontweight="bold", x=0.02, ha="left")
    save(fig, "fig3_supply_vs_demand", d.assign(hour=d.t_local.dt.hour)[
        ["hour", "vehicles_online", "vehicles_engaged", "trips_started"]],
         "Line chart of vehicles logged in and vehicles engaged by hour, with bars of trips started per hour.")


def fig4(cfg):
    date = cfg["rep_weekday"]
    f = PROCESSED / f"fleet_curves_{date}_C0_none.csv"
    if not f.exists():
        return
    g = pd.read_csv(f).groupby(["policy", "fleet"]).agg(wait=("wait_mean", "mean"), sd=("wait_mean", "std"),
                                                         served=("served_share", "mean"),
                                                         emptysh=("empty_share", "mean")).reset_index()
    t = json.loads((PROCESSED / f"today_{date}.json").read_text())
    fig, axs = plt.subplots(1, 2, figsize=(11, 4))
    for pol, s in g.groupby("policy"):
        axs[0].plot(s.fleet, s.wait, color=POL_C[pol], marker="o", ms=4, label=POL[pol])
        axs[1].plot(s.fleet, s.emptysh, color=POL_C[pol], marker="o", ms=4, label=POL[pol])
    for ax in axs:
        ax.axvline(t["peak_online_internal_equiv"], color=TXT, lw=1, ls="--")
        ax.set_xlabel("Robotaxi fleet size (vehicles)")
    axs[0].text(t["peak_online_internal_equiv"] + 200, 15, "Today's peak supply\n(scaled to same trips)",
                fontsize=8, color=TXT)
    axs[0].axhline(t["wait_mean_today"], color=TXT2, lw=1, ls=":")
    axs[0].text(12500, t["wait_mean_today"] + 1.2, f"Today's mean wait {t['wait_mean_today']:.1f} min", fontsize=8,
                color=TXT2)
    axs[0].set_ylabel("Mean wait, request to pickup (min)")
    axs[1].set_ylabel("Empty share of fleet km")
    pct(axs[1])
    axs[0].legend(fontsize=8)
    axs[0].set_title("Waits", fontweight="normal")
    axs[1].set_title("Empty share", fontweight="normal")
    title(fig, "About 6,500-8,300 robotaxis match today's wait, roughly today's peak supply for these trips",
                 fontweight="bold", x=0.02, ha="left")
    save(fig, "fig4_fleet_vs_wait", g,
         "Two line charts: mean wait and empty share versus fleet size for three idle policies, with today's "
         "peak supply as a vertical line and today's mean wait as a horizontal line.")


def fig5(cfg):
    date = cfg["rep_weekday"]
    f = PROCESSED / f"compare_{date}.csv"
    if not f.exists():
        return
    t = pd.read_csv(f)
    t["label"] = t.scenario.str.replace(r"Today.*", "Today (human, same trips)", regex=True) \
        .str.replace(" + C0_none", "\nno charging").str.replace(" + C2_depots", "\n+ depot charging") \
        .str.replace("_park", " park").str.replace("_rebalance", " rebal.").str.replace("_depot", " depot")
    cats = [("km_ontrip", "On trip", C[0]), ("km_enroute", "En route to pickup", C[1]),
            ("km_available", "Cruising while available", C[3]), ("km_rebalancing", "Rebalancing", C[2]),
            ("km_to_depot", "To depot", C[6]), ("km_to_charger", "To charger", C[4])]
    fig, ax = plt.subplots(figsize=(11, 4.8))
    x = np.arange(len(t))
    bottom = np.zeros(len(t))
    for k, lab, col in cats:
        v = t[k].to_numpy() / 1e6
        ax.bar(x, v, bottom=bottom, color=col, label=lab, width=0.62, edgecolor="white", linewidth=1.5)
        bottom += v
    lo, hi = cfg["benchmarks"]["waymo_ca_empty_share"]
    ontrip = t.km_ontrip.iloc[0] / 1e6
    ax.axhspan(ontrip / (1 - lo), ontrip / (1 - hi), color=C[7], alpha=0.15, lw=0)
    ax.text(len(t) - 0.6, ontrip / (1 - hi) + 0.03, "Same trips at Waymo-California empty share (43-45%)",
            ha="right", fontsize=8, color=TXT)
    for i, r in t.iterrows():
        ax.text(i, r.km_total / 1e6 + 0.03, f"{r.empty_share:.0%} empty", ha="center", fontsize=8, color=TXT)
    ax.set_xticks(x, t.label, fontsize=8)
    ax.set_ylabel("Vehicle-km per day (millions)")
    ax.set_ylim(0, ontrip / (1 - hi) * 1.12)
    ax.legend(ncol=3, fontsize=8, loc="upper left")
    title(fig, "Modelled central dispatch cuts empty km by 9-35%; Waymo-California-style operation would "
                 "about triple it", fontweight="bold", x=0.02, ha="left", fontsize=10.5)
    save(fig, "fig5_vkt_stacked", t.drop(columns=["label"]),
         "Stacked bars of daily vehicle-km by activity for today's ride-hail (scaled to Toronto-internal trips) "
         "and six robotaxi scenarios, with a shaded band showing total km at Waymo California's 43-45% empty share.")


def fig6(cfg):
    date = cfg["rep_weekday"]
    f = PROCESSED / f"charging_{date}.csv"
    if not f.exists():
        return
    c = pd.read_csv(f)
    g = c.groupby(["policy", "charging"]).agg(fleet=("fleet", "first"), served=("served_share", "mean"),
                                              wait=("wait_mean", "mean"), peak_charging=("peak_charging", "mean"),
                                              mw=("peak_charging_mw", "mean"), queue=("queue_min_mean", "mean"),
                                              queued=("peak_queued", "mean"),
                                              energy=("energy_kwh", "mean")).reset_index()
    fig, axs = plt.subplots(1, 2, figsize=(11, 4))
    pol = "P2_rebalance"
    for ch, col, lab in [("C2_depots", C[0], "C2: 10 depots, unlimited ports"),
                         ("C1_city_public", C[7], "C1: City Level 3 ports only (23)")]:
        sf = PROCESSED / f"state_{date}_{pol}_{ch}_{int(g[(g.policy == pol) & (g.charging == ch)].fleet.iloc[0])}.csv"
        if sf.exists():
            s = pd.read_csv(sf)
            s = s[(s.t >= 240) & (s.t < 1680)]
            axs[0].plot(s.t / 60, s.charging, color=col, label=f"{lab}: charging")
            if ch == "C1_city_public":
                axs[0].plot(s.t / 60, s.queued, color=col, ls="--", label=f"{lab}: queued")
    axs[0].axhline(cfg["benchmarks"]["city_l3_ports"], color=TXT2, lw=1, ls=":")
    axs[0].text(5, cfg["benchmarks"]["city_l3_ports"] + 350, "City L3 ports today: 23", fontsize=8, color=TXT2)
    axs[0].set_xlabel("Hour (04:00 to 04:00 next day)")
    axs[0].set_ylabel("Vehicles")
    axs[0].set_title(f"{POL[pol]} fleet", fontweight="normal")
    axs[0].legend(fontsize=7.5)
    s2 = g[g.charging == "C2_depots"]
    axs[1].bar([POL[p] for p in s2.policy], s2.mw, color=C[0], width=0.55)
    for i, r in enumerate(s2.itertuples()):
        axs[1].text(i, r.mw + 0.4, f"{r.peak_charging:.0f} ports\n{r.energy / 1000:.0f} MWh/day", ha="center",
                    fontsize=8)
    axs[1].set_ylabel("Peak charging power (MW)")
    axs[1].set_title("C2 depot charging needs", fontweight="normal")
    axs[1].set_ylim(0, s2.mw.max() * 1.35)
    title(fig, "The City's 23 fast-charging ports could not keep a robotaxi fleet running; it needs ~270 "
                 "ports and ~27 MW", fontweight="bold", x=0.02, ha="left", fontsize=10.5)
    save(fig, "fig6_charging", g,
         "Left: vehicles charging and queued over the day under depot charging versus City Level 3 ports only. "
         "Right: peak charging power by idle policy under depot charging.")


def fig7(cfg):
    f = PROCESSED / f"ward_empty_km_{cfg['rep_weekday']}.csv"
    if not f.exists():
        return
    from .geo import charger_summary, chargers, wards
    w = wards().merge(pd.read_csv(f, dtype={"code": str}), on="code")
    w["density"] = w.empty_km / w.area_km2
    ch = chargers()
    fig, ax = plt.subplots(figsize=(10, 5.2))
    w.plot(column="density", cmap="Blues", ax=ax, edgecolor="white", linewidth=0.8, legend=True,
           legend_kwds={"label": "Simulated empty km per km² per day (P2 + C2)", "shrink": 0.6})
    l2 = ch[ch.Level3_Charging_Ports == 0]
    l3 = ch[ch.Level3_Charging_Ports > 0]
    ax.scatter(l2.x, l2.y, s=10, color=C[3], edgecolor=TXT, lw=0.4, label="City charger, Level 2 only")
    ax.scatter(l3.x, l3.y, s=40, marker="^", color=C[7], edgecolor=TXT, lw=0.4, label="City charger with Level 3")
    ax.set_axis_off()
    ax.legend(loc="lower right", fontsize=8)
    top = w.sort_values("density", ascending=False).iloc[0]
    title(fig, f"Robotaxi empty driving would concentrate downtown ({top.label}); City fast chargers are sparse",
                 fontweight="bold", x=0.02, ha="left", fontsize=10.5)
    save(fig, "fig7_map_empty_km", w.drop(columns="geometry"),
         "Choropleth of simulated robotaxi empty km per square km by ward, darkest downtown, with City-operated "
         f"chargers overlaid ({charger_summary()['sites']} sites, 10 with Level 3).")


def fig9(cfg):
    f = PROCESSED / f"sensitivity_{cfg['rep_weekday']}.csv"
    if not f.exists():
        return
    s = pd.read_csv(f)
    sz = pd.read_csv(PROCESSED / f"sizing_{cfg['rep_weekday']}.csv")
    base = sz[(sz.policy == "P2_rebalance") & (sz.charging == "C2_depots")].iloc[0]
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    params = s.param.unique().tolist()
    rng = {p: abs(s[s.param == p].fleet_needed - base.fleet_needed).max() for p in params}
    params = sorted(params, key=lambda p: rng[p])
    for ax, col, b, fmt in [(axs[0], "fleet_needed", base.fleet_needed, "{:,.0f}"),
                            (axs[1], "empty_share", base.empty_share, "{:.1%}")]:
        for i, p in enumerate(params):
            for _, r in s[s.param == p].iterrows():
                v = r[col]
                ax.barh(i, v - b, left=b, color=C[0] if r.which == "low" else C[1], height=0.6)
                ax.text(v, i, " " + fmt.format(v) + " ", va="center", ha="left" if v >= b else "right", fontsize=7)
        ax.axvline(b, color=TXT, lw=1)
        ax.set_title(f"{'Fleet needed' if col == 'fleet_needed' else 'Empty share'} (base {fmt.format(b)})",
                     fontweight="normal")
    axs[0].set_yticks(range(len(params)), params)
    from matplotlib.patches import Patch
    axs[1].legend(handles=[Patch(color=C[0], label="low or alternative setting"), Patch(color=C[1], label="high setting")],
                  fontsize=8, loc="upper center", bbox_to_anchor=(0.0, -0.12), ncol=2)
    axs[0].xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v / 1000:.0f}k"))
    pct(axs[1], "x")
    title(fig, "Fleet size hinges on the pickup-time limit and empty-leg speed; battery and depot choices matter little",
                 fontweight="bold", x=0.02, ha="left")
    save(fig, "fig9_tornado", s, "Tornado chart of fleet size and empty share under one-at-a-time changes "
                                 "to each assumption, P2 rebalancing with depot charging.")


def fig8(cfg):
    f = PROCESSED / "chicago_bias.csv"
    if not f.exists():
        return
    c = pd.read_csv(f)
    fig, axs = plt.subplots(1, 2, figsize=(9, 3.6))
    for ax, col, lab in [(axs[0], "fleet_needed", "Fleet needed"), (axs[1], "empty_share", "Empty share")]:
        ax.bar(c.grain, c[col], color=[C[0], C[1]][: len(c)], width=0.5)
        ax.set_title(lab, fontweight="normal")
        if col == "empty_share":
            pct(ax)
    title(fig, "Chicago test: coarse ward-like aggregation changes fleet and empty share", fontweight="bold",
                 x=0.02, ha="left")
    save(fig, "fig8_chicago_bias", c, "Bars comparing fleet size and empty share from fine and coarse Chicago data.")


def fig10(cfg):
    f = PROCESSED / f"context_{cfg['rep_weekday']}.csv"
    if not f.exists():
        return
    from .geo import wards
    c = pd.read_csv(f, dtype={"code": str})
    w = wards().merge(c[["code", "share_today_all", "share_robotaxi", "est_vkt"]], on="code")
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.2))
    vmax = w.share_today_all.max()
    for ax, col, ttl in [(axs[0], "share_today_all", "All ride-hail today (routed km in Toronto)"),
                         (axs[1], "share_robotaxi", "Robotaxi fleet for Toronto-internal trips")]:
        w.plot(column=col, cmap="Oranges", vmin=0, vmax=vmax, ax=ax, edgecolor="white", linewidth=0.6)
        ax.set_axis_off()
        ax.set_title(ttl, fontweight="normal", fontsize=10)
    sm = matplotlib.cm.ScalarMappable(cmap="Oranges", norm=matplotlib.colors.Normalize(0, vmax))
    cb = fig.colorbar(sm, ax=axs, shrink=0.7, format=matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    cb.set_label("Share of estimated weekday vehicle-km in the ward")
    save(fig, "fig10_traffic_share", w.drop(columns="geometry"),
         "Two ward maps of ride-hail vehicle-km as a share of estimated weekday road traffic: today's ride-hail "
         "and a robotaxi fleet serving Toronto-internal trips. Shares are highest downtown.")


def main():
    cfg = config.load()
    for f in (fig1, fig2, fig3, fig4, fig5, fig6, fig7, fig8, fig9, fig10):
        try:
            f(cfg)
        except Exception as e:  # keep going; report
            print(f"skip {f.__name__}: {type(e).__name__}: {e}")
    old = json.loads((FIGS / "alt.json").read_text()) if (FIGS / "alt.json").exists() else {}
    old.update(ALT)
    (FIGS / "alt.json").write_text(json.dumps(old, indent=1))


if __name__ == "__main__":
    main()
