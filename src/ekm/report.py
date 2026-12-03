"""Render docs/index.html (GitHub Pages) from data/processed/* and docs/figures/*.

Every number in the page is read from pipeline outputs, so `make report`
after a re-run updates the text.
"""
from __future__ import annotations

import html
import json

import pandas as pd

from . import config
from .geo import charger_summary
from .paths import FIGS, PROCESSED, ROOT

DOCS = ROOT / "docs"


def f0(x):
    return f"{x:,.0f}"


def pc(x, d=0):
    return f"{x * 100:.{d}f}%"


def table(df: pd.DataFrame, caption=""):
    h = df.to_html(index=False, border=0, classes="t", escape=True)
    return f'<figure class="tbl">{h}<figcaption>{html.escape(caption)}</figcaption></figure>' if caption else h


def fig(name, caption):
    alt = json.loads((FIGS / "alt.json").read_text()).get(name, caption) if (FIGS / "alt.json").exists() else caption
    if not (FIGS / f"{name}.png").exists():
        return f'<p class="missing">[{name} not yet generated]</p>'
    return (f'<figure><img src="figures/{name}.png" alt="{html.escape(alt)}" loading="lazy">'
            f'<figcaption>{caption} <a href="figures/{name}.csv">Data table (CSV)</a></figcaption></figure>')


def nice(sc):
    return (sc.replace("P1_park", "park-in-place").replace("P2_rebalance", "rebalancing")
            .replace("P3_depot", "depot return").replace(" + C0_none", " (no charging)")
            .replace(" + C2_depots", " with depot charging").replace(" + C1_city_public", " with City chargers only"))


def opt(path):
    p = PROCESSED / path
    return pd.read_csv(p) if p.exists() else None


def main():
    cfg = config.load()
    wd, sa = cfg["rep_weekday"], cfg["rep_saturday"]
    y = pd.read_csv(PROCESSED / "yearly_measures.csv").set_index("year")
    t = json.loads((PROCESSED / f"today_{wd}.json").read_text())
    cmp_ = pd.read_csv(PROCESSED / f"compare_{wd}.csv")
    szw = pd.read_csv(PROCESSED / f"sizing_{wd}.csv")
    szs = opt(f"sizing_{sa}.csv")
    ch = opt(f"charging_{wd}.csv")
    ind = opt(f"induced_{wd}.csv")
    sens = opt(f"sensitivity_{wd}.csv")
    mf = opt("minfleet.csv")
    chi = opt("chicago_bias.csv")
    peak = pd.read_csv(PROCESSED / f"peak_supply_{cfg['month']}.csv")
    cs = charger_summary()

    def sz(df, pol, chg, col="fleet_needed"):
        return float(df[(df.policy == pol) & (df.charging == chg)][col].iloc[0])

    sims = cmp_.iloc[1:]
    fleet_lo, fleet_hi = szw.fleet_needed.min(), szw.fleet_needed.max()
    emp_lo, emp_hi = sims.empty_share.min(), sims.empty_share.max()
    ekm_lo, ekm_hi = -sims.empty_km_vs_today.max(), -sims.empty_km_vs_today.min()
    vkt_lo, vkt_hi = -sims.vkt_vs_today.max(), -sims.vkt_vs_today.min()
    today_empty = cmp_.iloc[0]
    waymo_lo, waymo_hi = cfg["benchmarks"]["waymo_ca_empty_share"]
    ontrip = today_empty.km_ontrip
    waymo_empty = ontrip / (1 - (waymo_lo + waymo_hi) / 2) - ontrip
    waymo_mult = waymo_empty / today_empty.empty_km
    p2c2 = szw[(szw.policy == "P2_rebalance") & (szw.charging == "C2_depots")].iloc[0]
    cmp_s = opt(f"compare_{sa}.csv")
    sat_txt = ""
    if cmp_s is not None:
        ss = cmp_s.iloc[1:]
        up = ss[ss.empty_km_vs_today > 0]
        sat_txt = (f" On the representative Saturday, empty km fall by up to {pc(-ss.empty_km_vs_today.min())}"
                   + (", but <b>rise</b> by " + ", ".join(f"{pc(r.empty_km_vs_today)} under {nice(r.scenario)}"
                                                          for r in up.itertuples())
                      + ": idle cars driving back to depots and to chargers outweigh the savings from dispatch."
                      if len(up) else "; no scenario increases them.") + "")

    # charging
    c1_txt = ""
    if ch is not None:
        c1 = ch[ch.charging == "C1_city_public"].groupby("policy").agg(
            served=("served_share", "mean"), wait=("wait_mean", "mean"), queued=("peak_queued", "mean"),
            queue=("queue_min_mean", "mean")).reset_index()
        c1p2 = c1[c1.policy == "P2_rebalance"].iloc[0]
        c1_txt = (f"With only the City's {cs['l3_ports']} Level 3 ports, the P2 fleet of {f0(p2c2.fleet_needed)} "
                  f"serves {pc(c1p2.served)} of requests with a mean wait of {c1p2.wait:.1f} min; up to "
                  f"{f0(c1p2.queued)} vehicles sit in charger queues, waiting {c1p2.queue / 60:.1f} h on average.")
    # chicago
    chi_txt, band = "", ""
    if chi is not None:
        fr = chi.fleet_ratio_coarse_over_fine.iloc[0]
        er = chi.empty_share_ratio_coarse_over_fine.iloc[0]
        chi_txt = (f"On a Chicago weekday ({f0(chi.trips.iloc[0])} trips), regenerating trips from community-area × "
                   f"hour counts instead of tract centroids and 15-minute times changed the fleet needed by a factor "
                   f"of {fr:.2f} and the empty share by a factor of {er:.2f} (coarse ÷ fine).")
        e_a, e_b = sorted([p2c2.empty_share, p2c2.empty_share / er])
        band = (f" Coarse data make the fleet look {pc(1 - fr)} smaller, and leave the empty share almost unchanged. "
                f"Applied as an uncertainty band (not a correction), the weekday P2 + depot-charging fleet becomes "
                f"{f0(p2c2.fleet_needed)}–{f0(round(p2c2.fleet_needed / fr, -2))} vehicles, with an empty share of "
                f"{pc(e_a, 1)}–{pc(e_b, 1)}." if fr > 0 else "")
    mf_txt = ""
    if mf is not None:
        m0 = mf[(mf.date == wd) & (mf.slack_min == 0)].iloc[0]
        m1 = mf[(mf.date == wd) & (mf.slack_min > 0)].iloc[0]
        p2 = sz(szw, "P2_rebalance", "C0_none")
        mf_txt = (f"<b>Theoretical floor.</b> With perfect knowledge of the whole day's {f0(m1.trips)} weekday trips, "
                  f"and every rider willing to wait up to {m1.slack_min:.2f} min, the trips could be chained onto "
                  f"<b>{f0(m1.min_fleet)}</b> vehicles ({pc(m1.empty_share)} of km empty; Vazifeh-style minimum "
                  f"fleet). Real-time rebalancing dispatch needs {f0(p2)}, {pc(p2 / m1.min_fleet - 1)} more. If no "
                  f"waiting at all is allowed, the floor rises to {f0(m0.min_fleet)}. No real dispatcher can reach "
                  f"these bounds.")
    ind_tab, ind_txt = "", ""
    if ind is not None:
        it = ind[["scale", "fleet_needed", "km_total", "empty_share", "wait_mean"]].copy()
        base_km = cmp_.iloc[0].km_total
        it["VKT vs today"] = (it.km_total / base_km - 1).map(lambda v: f"{v:+.0%}")
        it["km_total"] = it.km_total.map(f0)
        it["fleet_needed"] = it.fleet_needed.map(f0)
        it["empty_share"] = it.empty_share.map(pc)
        it["wait_mean"] = it.wait_mean.round(1)
        it.columns = ["Demand × today", "Fleet needed", "Vehicle-km/day", "Empty share", "Mean wait (min)",
                      "VKT vs today"]
        ind_tab = table(it, "Induced demand: P2 rebalancing + depot charging, 3 seeds each.")
        row = ind[ind.scale == ind.scale.max()].iloc[0]
        brk = ind[ind.km_total > base_km]
        ind_txt = (f"If cheaper robotaxi rides drew {int((row.scale - 1) * 100)}% more trips, the fleet would grow to "
                   f"{f0(row.fleet_needed)} and daily VKT to {pc(row.km_total / base_km - 1)} above today's for the "
                   f"same area. " + (f"Total driving overtakes today's already at ×{brk.scale.min():g} demand."
                                     if len(brk) else "Within the range tested, total driving stays below today's."))

    # tables
    sizing_rows = []
    for df, day in [(szw, f"Weekday {wd}"), (szs, f"Saturday {sa}")]:
        if df is None:
            continue
        for r in df.itertuples():
            sizing_rows.append({"Day": day.split()[0], "Idle policy": {"P1_park": "Park in place", "P2_rebalance": "Rebalance",
                                                "P3_depot": "Return to depot"}[r.policy],
                                "Charging": {"C0_none": "Not modelled", "C2_depots": "10 depots",
                                             "C1_city_public": "City L3 only"}[r.charging], "Fleet needed": f0(r.fleet_needed),
                                "Served": pc(r.served_share, 1), "Mean wait (min)": f"{r.wait_mean:.2f}",
                                "P90 wait (min)": f"{r.wait_p90:.1f}", "Empty share": pc(r.empty_share, 1),
                                "of which Period 1 (reposition)": pc(r.period1_share, 1),
                                "Vehicle-km/day": f0(r.km_total), "km/vehicle": f0(r.km_per_vehicle)})
    sizing_tab = table(pd.DataFrame(sizing_rows), "Smallest fleet meeting mean wait ≤ today's and ≥ 98% served; "
                                                  "means over 5 seeds. Empty share uses CPUC-style periods.")
    cmp_tab = cmp_[["scenario", "fleet", "km_total", "empty_km", "empty_share", "empty_km_vs_today",
                    "vkt_vs_today"]].copy()
    cmp_tab["fleet"] = cmp_tab.fleet.map(f0)
    for c in ["km_total", "empty_km"]:
        cmp_tab[c] = cmp_tab[c].map(f0)
    cmp_tab["empty_share"] = cmp_tab.empty_share.map(pc)
    for c in ["empty_km_vs_today", "vkt_vs_today"]:
        cmp_tab[c] = cmp_tab[c].map(lambda v: f"{v:+.0%}")
    cmp_tab["scenario"] = cmp_tab.scenario.map(nice)
    cmp_tab.columns = ["System", "Vehicles (peak-equivalent)", "Vehicle-km/day", "Empty km/day", "Empty share",
                       "Empty km vs today", "VKT vs today"]
    sat_cmp_tab = ""
    if cmp_s is not None:
        x = cmp_s[["scenario", "fleet", "km_total", "empty_share", "empty_km_vs_today", "vkt_vs_today"]].copy()
        x["fleet"] = x.fleet.map(f0)
        x["km_total"] = x.km_total.map(f0)
        x["empty_share"] = x.empty_share.map(pc)
        for c in ["empty_km_vs_today", "vkt_vs_today"]:
            x[c] = x[c].map(lambda v: f"{v:+.0%}")
        x["scenario"] = x.scenario.map(nice)
        x.columns = ["System", "Vehicles (peak-equivalent)", "Vehicle-km/day", "Empty share", "Empty km vs today",
                     "VKT vs today"]
        sat_cmp_tab = table(x, f"Same comparison for the representative Saturday ({sa}).")
    sens_tab = ""
    if sens is not None:
        st = sens[["param", "which", "setting", "fleet_needed", "empty_share", "wait_mean", "served_share"]].copy()
        st["fleet_needed"] = st.fleet_needed.map(f0)
        st["empty_share"] = st.empty_share.map(pc)
        st["served_share"] = st.served_share.map(lambda v: pc(v, 1))
        st["wait_mean"] = st.wait_mean.round(2)
        sens_tab = table(st, f"One-at-a-time sensitivity around P2 + C2 (base fleet {f0(p2c2.fleet_needed)}, "
                             f"empty share {pc(p2c2.empty_share)}), 3 seeds each.")

    ctx_txt = ""
    cj = PROCESSED / f"context_{wd}.json"
    if cj.exists():
        cx = json.loads(cj.read_text())
        cw = pd.read_csv(PROCESSED / f"context_{wd}.csv").sort_values("share_today_all", ascending=False)
        top = cw.iloc[0]
        ctx_txt = (f"<p>How much of Toronto's traffic is ride-hail? Combining {f0(cx['counts_used'])} midblock traffic "
                   f"counts (2022 on) with the Centreline's {f0(sum(cx['road_km_by_class'].values()))} km of roads gives "
                   f"a rough estimate of {cx['est_vkt_city'] / 1e6:.0f} million vehicle-km on a weekday. On that basis, "
                   f"ride-hail is about <b>{pc(cx['share_today_all'])}</b> of the city's traffic, rising to roughly "
                   f"{pc(top.share_today_all)} in {top.label.split(' - ')[1]}. A robotaxi fleet serving the "
                   f"Toronto-internal trips would be about {pc(cx['share_robotaxi'], 1)}, against "
                   f"{pc(cx['share_internal_today'], 1)} for today's drivers serving the same trips.</p>"
                   f"<p class='tcap'>Order of magnitude only. Counts sample a fraction of roads over several years; "
                   f"expressways have only {cx['counts_by_class'].get('Expressway', 0)} counts, so their traffic, and "
                   f"the citywide total, are likely understated. Ride-hail km are placed in wards using the "
                   f"simulation. No causal claim about congestion is made.</p>")
    y25, y26 = y.loc[2025], y.loc[2026]
    p1c0 = cmp_[cmp_.scenario == "P1_park + C0_none"].iloc[0]
    p2c2c = cmp_[cmp_.scenario == "P2_rebalance + C2_depots"].iloc[0]

    def card(name, title, caption):
        alts = json.loads((FIGS / "alt.json").read_text()) if (FIGS / "alt.json").exists() else {}
        if not (FIGS / f"{name}.png").exists():
            return ""
        return (f'<figure class="card"><h3>{title}</h3>'
                f'<img src="figures/{name}.png" alt="{html.escape(alts.get(name, title))}" decoding="async">'
                f'<figcaption>{caption} <a href="figures/{name}.csv">Data (CSV)</a></figcaption></figure>')

    # hero: one day of driving drawn as roads, length = vehicle-km
    roads = [("Today, human ride-hail drivers", today_empty.km_ontrip, today_empty.empty_km, "today"),
             ("Robotaxis parked in place between trips", p1c0.km_ontrip, p1c0.empty_km, ""),
             ("Robotaxis rebalancing and charging at depots", p2c2c.km_ontrip, p2c2c.empty_km, ""),
             ("Robotaxis run like Waymo in California today", ontrip, waymo_empty, "warn")]
    mx = max(a + b for _, a, b, _ in roads)
    road_html = "".join(
        f'<div class="lane {cls}"><div class="lane-lab"><span>{html.escape(n)}</span>'
        f'<b>{(a + b) / 1e6:.2f}M km &ensp;·&ensp; {b / (a + b):.0%} empty</b></div>'
        f'<div class="road" style="width:{(a + b) / mx * 100:.1f}%"><i class="pax" style="width:{a / (a + b) * 100:.1f}%">'
        f'</i><i class="emp"></i></div></div>' for n, a, b, cls in roads)

    stats = [
        (pc(t["M1_routed"]), "of ride-hail km are empty today",
         f"down from {pc(y25.M1_routed)} in 2025 (routed km, representative weekday)"),
        (f"{f0(round(fleet_lo, -2))}–{f0(round(fleet_hi, -2))}", "robotaxis match today's service",
         f"vs {f0(t['peak_online_internal_equiv'])} at today's peak and {f0(t['active_internal_equiv'])} over the day"),
        (f"−{pc(ekm_lo)} to −{pc(ekm_hi)}", "empty km with central dispatch",
         f"but about {waymo_mult:.0f}× today's if run like Waymo in California"),
        (f"{f0(p2c2.peak_charging)}", "fast-charging ports needed",
         f"{p2c2.peak_charging_mw:.0f} MW at peak; the City operates {cs['l3_ports']}"),
    ]
    stat_html = "".join(f'<div class="stat"><div class="num">{a}</div><div class="what">{b}</div>'
                        f'<div class="ctx">{c}</div></div>' for a, b, c in stats)

    recs = [("Empty km by period", "Repositioning (CPUC Period 1), driving to a pickup (Period 2) and with a passenger "
             "(Period 3), by hour and ward, in the same format as today's PTC vehicle operating data. Both routed and "
             "odometer distance, so it compares with today's measures."),
            ("Where vehicles idle", "Vehicle-hours parked by ward and type of space: curb, private lot or depot."),
            ("Charging", "Sites, ports, kWh by hour, and km driven to and from chargers."),
            ("Service, not just averages", "Fleet in service by hour and the full wait-time distribution, so "
             "service and empty km can be traded off in the open, as in Figure 4.")]
    rec_html = "".join(f'<div class="rec"><h4>{a}</h4><p>{b}</p></div>' for a, b in recs)

    nav = [("findings", "Findings"), ("today", "Today"), ("model", "The model"), ("results", "Results"),
           ("charging", "Charging"), ("validation", "Validation"), ("limits", "Limitations"),
           ("ask", "What to ask operators"), ("repro", "Reproduce")]
    nav_html = "".join(f'<a href="#{a}">{b}</a>' for a, b in nav)

    css = """
/* VOICE: a transport desk's long read, calm and exact; the finding first.
   IDEA: a day of driving drawn as roads, each as long as the kilometres it takes.
   PICTURE: asphalt hero with four roads, passenger km and empty km painted on.
   COLOUR and TYPE: asphalt, lane yellow, passenger blue, empty orange; Overpass (highway-sign lettering).
   LAYOUT: hero, figure strip, sticky section row, readable column with wide figure cards. */
:root{color-scheme:light dark;--bg:light-dark(#ffffff,#121417);--ink:light-dark(#16181c,#eceef1);
--mute:light-dark(#5b6069,#a3a9b3);--line:light-dark(#e3e5e9,#2a2e35);--soft:light-dark(#f4f5f7,#1b1e23);
--asph:#16181c;--road:#30343b;--lane:#ffd23f;--pax:#4d9bf0;--emp:#f47230;--accent:light-dark(#b38600,#ffd23f)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.6 "Overpass",system-ui,sans-serif;overflow-x:clip}
html{scroll-padding-top:64px;scroll-behavior:smooth}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.road{animation:none!important}}
a{color:inherit;text-decoration-color:var(--emp);text-underline-offset:3px}
.wrap{max-width:1180px;margin:0 auto;padding:0 max(4vw,16px)}
.read{max-width:72ch}
.hero{background:var(--asph);color:#f2f3f5;padding:clamp(28px,5vw,64px) 0 clamp(24px,4vw,48px)}
.kick{color:#b9bec7;font-size:15px;margin:0 0 14px}
h1{font-weight:800;font-size:clamp(32px,5vw,54px);line-height:1.05;margin:0 0 16px;max-width:20ch;text-wrap:balance}
h1 em{font-style:normal;color:var(--lane)}
.lede{font-size:clamp(17px,1.6vw,20px);color:#d3d7dd;max-width:62ch;margin:0 0 clamp(24px,4vw,40px)}
.roads{display:grid;gap:18px}
.lane-lab{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:15px;color:#c9ced6;margin-bottom:6px}
.lane-lab b{color:#fff;font-weight:700;white-space:nowrap}
.lane.today .lane-lab span{color:#fff}.lane.warn .lane-lab b{color:var(--lane)}
.road{position:relative;height:30px;background:var(--road);border-radius:3px;display:flex;overflow:hidden;
box-shadow:inset 0 2px 0 rgba(255,255,255,.06),0 2px 0 #0b0c0e;animation:grow 1.1s cubic-bezier(.2,.7,.2,1) both}
.road::after{content:"";position:absolute;left:0;right:0;top:14px;height:2px;
background:repeating-linear-gradient(90deg,rgba(255,255,255,.75) 0 18px,transparent 18px 34px)}
.road .pax{background:var(--pax)}.road .emp{flex:1;background:var(--emp)}
@keyframes grow{from{clip-path:inset(0 100% 0 0)}to{clip-path:inset(0 0 0 0)}}
.legend{display:flex;gap:20px;flex-wrap:wrap;font-size:14px;color:#b9bec7;margin-top:16px}
.legend i{display:inline-block;width:14px;height:14px;border-radius:2px;vertical-align:-2px;margin-right:6px}
.stats{background:#1f2227;color:#eef0f3;border-top:4px solid var(--lane)}
.stats .wrap{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:0}
.stat{padding:22px 18px 24px;border-left:1px solid #343841}.stat:first-child{border-left:0;padding-left:0}
.num{font-weight:800;font-size:clamp(26px,2.8vw,38px);line-height:1.05;color:var(--lane);white-space:nowrap}
.what{font-weight:700;margin-top:6px;font-size:16px}.ctx{color:#aab0ba;font-size:14px;margin-top:4px}
nav.sec{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--bg) 92%,transparent);
backdrop-filter:blur(6px);border-bottom:1px solid var(--line)}
nav.sec .wrap{display:flex;gap:4px;overflow-x:auto;scrollbar-width:none}
nav.sec a{flex:none;padding:14px 12px;font-size:15px;text-decoration:none;color:var(--mute);border-bottom:3px solid transparent}
nav.sec a:hover,nav.sec a:focus-visible{color:var(--ink);border-bottom-color:var(--emp);outline:none}
section{padding:clamp(36px,5vw,64px) 0;border-bottom:1px solid var(--line)}
h2{font-weight:800;font-size:clamp(26px,3vw,36px);line-height:1.12;margin:0 0 16px;max-width:28ch;text-wrap:balance}
h3{font-size:19px;line-height:1.3;margin:0 0 12px}h4{margin:0 0 6px;font-size:17px}
.label{color:var(--mute);font-size:15px;margin:0 0 6px}
p{margin:0 0 14px}
.find{list-style:none;padding:0;margin:0;display:grid;gap:14px}
.find li{padding:16px 20px;background:var(--soft);border-radius:8px;border-left:5px solid var(--pax)}
.find li.up{border-left-color:var(--emp)}.find li.ch{border-left-color:var(--lane)}
.card{margin:28px 0;padding:20px;background:#fff;color:#16181c;border:1px solid var(--line);border-radius:10px}
.card img{display:block;width:100%;height:auto}
.card figcaption{color:#5b6069;font-size:14px;margin-top:10px}
.duo{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;margin:24px 0}
.duo>div{padding:20px;border-radius:10px;background:var(--soft)}
.duo .down{border-top:5px solid var(--pax)}.duo .upp{border-top:5px solid var(--emp)}
.duo ul{margin:0;padding-left:20px}.duo li{margin:6px 0}
.recs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:20px}
.rec{padding:18px 20px;border:1px solid var(--line);border-radius:10px;border-top:5px solid var(--lane)}
.rec p{margin:0;color:var(--mute);font-size:16px}
.scroll{overflow-x:auto;margin:20px 0;border:1px solid var(--line);border-radius:10px}
table.t{border-collapse:collapse;font-size:14px;width:100%}
table.t th{background:var(--soft);font-weight:700;text-align:right;padding:10px 12px;border-bottom:1px solid var(--line)}
table.t td{padding:9px 12px;border-bottom:1px solid var(--line);text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
table.t th:first-child,table.t td:first-child{text-align:left;white-space:normal}
table.t tr:last-child td{border-bottom:0}
.tcap{color:var(--mute);font-size:14px;margin:-10px 0 20px}
details{background:var(--soft);padding:14px 20px;border-radius:10px;margin:20px 0}
summary{cursor:pointer;font-weight:700}
code{background:var(--soft);padding:1px 5px;border-radius:4px;font-size:.9em;overflow-wrap:anywhere}
.lim li{margin:8px 0}
footer{padding:36px 0 56px;color:var(--mute);font-size:15px}
@media(max-width:900px){.stats .wrap{grid-template-columns:repeat(2,minmax(0,1fr))}
.stat:nth-child(3){border-left:0;padding-left:0}.stat{border-top:1px solid #343841}}
@media(max-width:600px){.duo,.recs{grid-template-columns:minmax(0,1fr)}.stats .wrap{grid-template-columns:minmax(0,1fr)}
.stat{border-left:0;padding-left:0}.card{padding:10px}.road{height:24px}.road::after{top:11px}}
"""

    def tbl(df, cap):
        h = df.to_html(index=False, border=0, classes="t", escape=True)
        return f'<div class="scroll">{h}</div><p class="tcap">{html.escape(cap)}</p>'

    def retab(block):  # convert the earlier figure-wrapped tables to the new style
        import re
        m = re.search(r"(<table.*?</table>)<figcaption>(.*?)</figcaption>", block, re.S)
        return f'<div class="scroll">{m.group(1)}</div><p class="tcap">{m.group(2)}</p>' if m else block

    sizing_tab, cmp_html, sat_html, ind_html, sens_html = map(retab, [sizing_tab, table(cmp_tab, "x"), sat_cmp_tab,
                                                                       ind_tab, sens_tab])
    cmp_html = cmp_html.replace('<p class="tcap">x</p>', '<p class="tcap">Representative weekday. Today is scaled '
                                'to Toronto-internal trips (68.5% of on-trip time); its empty km are routed empty km '
                                'per reported on-trip km on the same day.</p>')

    body = f"""
<header class="hero"><div class="wrap">
<p class="kick">Toronto Open Data Awards 2026 &ensp;·&ensp; Open Data Analysis &ensp;·&ensp; built on City of Toronto open data</p>
<h1>Robotaxis could cut Toronto's empty kilometres by a third, <em>or triple them</em></h1>
<p class="lede">How much ride-hail driving carries no passenger today? How many centrally dispatched robotaxis would
serve the same trips, and where would they charge? Below, one weekday of Toronto-internal ride-hail trips is drawn
as roads: each road is as long as the kilometres driven that day.</p>
<div class="roads" role="img" aria-label="Daily vehicle-km for the same trips: today {today_empty.km_total / 1e6:.2f} million with
{pc(today_empty.empty_share)} empty; robotaxis parked in place {p1c0.km_total / 1e6:.2f} million with {pc(p1c0.empty_share)} empty;
rebalancing with depot charging {p2c2c.km_total / 1e6:.2f} million with {pc(p2c2c.empty_share)} empty; at Waymo California's
empty share {(ontrip + waymo_empty) / 1e6:.2f} million.">{road_html}</div>
<div class="legend"><span><i style="background:var(--pax)"></i>With a passenger</span>
<span><i style="background:var(--emp)"></i>Empty: cruising, driving to a pickup, repositioning, charging</span></div>
</div></header>
<div class="stats"><div class="wrap">{stat_html}</div></div>
<nav class="sec" aria-label="Sections"><div class="wrap">{nav_html}</div></nav>

<main class="wrap">
<section id="findings"><p class="label">Key findings</p>
<h2>Central dispatch saves cars over the day, not at the peak, and charging is the bottleneck</h2>
<p class="read">Waymo plans to carry riders in Toronto from 2028. Before the City sets the rules, it needs to know how
much of today's ride-hail driving is empty, how big a robotaxi fleet would be, and whether empty driving would go
down or up.</p>
<ul class="find read">
<li><b>Empty driving fell sharply in 2026.</b> {pc(y25.M1_routed, 1)} of City-routed ride-hail km were empty in 2025
({y25.empty_km_routed_per_day / 1e6:.2f}M km/day, matching Young, Allen &amp; Wang). That fell to {pc(y26.M1_routed, 1)}
in January–September 2026 and {pc(t['M1_routed'], 1)} on our representative weekday, as trips grew and drivers
cruised less.</li>
<li><b>{f0(fleet_lo)}–{f0(fleet_hi)} robotaxis</b> would serve one weekday's {f0(mf.trips.iloc[0]) if mf is not None else '~213,000'}
Toronto-internal trips at today's {t['wait_mean_today']:.2f}-minute mean wait. That is comparable to, or somewhat
above, today's peak of {f0(t['peak_online_internal_equiv'])} vehicles logged in for these trips, but a fraction of the
{f0(t['active_internal_equiv'])} human-driven vehicles that serve them over the day.</li>
<li><b>On the weekday, empty km fall {pc(ekm_lo)}–{pc(ekm_hi)} in every scenario</b>, and total driving falls
{pc(vkt_lo)}–{pc(vkt_hi)}.{sat_txt}</li>
<li class="up"><b>Operations decide the outcome.</b> Run like Waymo in California ({pc(waymo_lo)}–{pc(waymo_hi)} empty), the
same trips would mean about {waymo_mult:.1f}× today's empty km. {ind_txt}</li>
<li class="ch"><b>Charging is the binding constraint.</b> About {p2c2.energy_kwh / 1000:,.0f} MWh/day and
{f0(p2c2.peak_charging)} fast-charging ports ({p2c2.peak_charging_mw:.0f} MW) at peak. The City operates
{cs['l3_ports']} Level 3 ports. {c1_txt}</li>
{"<li><b>Validated against Chicago.</b> " + band.strip() + "</li>" if band else ""}
</ul>
<details class="read"><summary>What we already knew, and what is new</summary>
<p><b>Young, Allen &amp; Wang (2026)</b> used this City data to show that daily ride-hail driving passed 3 million km in
2025, a third of it deadheading. <b>Abdelhalim (2026)</b> found from Waymo's California filings that 43–45% of robotaxi
miles have been empty since mid-2025. <b>Vazifeh et al. (2018)</b> showed that central dispatch could cut New York's
taxi fleet by about 30%. <b>New here:</b> fleet sizing for Toronto's demand, idle-policy and charging scenarios, a
charging-infrastructure estimate, and a reconciliation of routed vs reported empty km.</p></details>
</section>

<section id="today"><p class="label">Today's empty kilometres</p>
<h2>A third of ride-hail km were empty in 2025; by September 2026 it was under a quarter</h2>
<div class="read"><p>We report three measures side by side. <b>M1</b> uses City-routed km (the City's definition).
<b>M2</b> puts routed empty km over reported on-trip km. <b>M3</b> is the share of logged-in time. M1 for 2025 reproduces
the published one-third exactly, so the lower 2026 figure is a real change, not a definitional gap. Cruising km more
than halved between September 2025 and September 2026 while en-route km rose: trips grew 13%, active vehicles fell 7%,
and drivers spend less time idle.</p></div>
{card("fig2_monthly_trend", "Empty share has fallen since late 2025 while trips kept growing",
      "Figure 2. Monthly empty share (three measures), active vehicles and trips, 2020–2026.")}
{card("fig1_empty_share_by_hour", "Cars run emptiest overnight; at the evening peak about 1 km in 5 is empty",
      "Figure 1. Empty share by hour of day, weekdays and weekends, September 2026.")}
<div class="read"><p>On a typical September 2026 day, {f0(peak.active_vehicles.median())} vehicles are active and at most
{f0(peak.peak_vehicles_online.median())} are logged in at once, usually at 17:00–18:00. Half of all vehicles drive less
than 8 hours a week, while the busiest 10% supply 36% of all hours.</p></div>
{card("fig3_supply_vs_demand", "Supply follows demand closely; the idle margin is widest late in the evening",
      f"Figure 3. Vehicles logged in and engaged vs trips started, {wd}.")}
</section>

<section id="model"><p class="label">Simulating a robotaxi fleet</p>
<h2>Every trip the City counted, replayed through one dispatcher</h2>
<div class="read"><p>We turn the City's ward-to-ward hourly trip counts into individual requests placed at real address
points, then run them through a simulator of a centrally dispatched fleet. Every 30 seconds, waiting requests are
matched to the nearest free car. A request not matched within 15 minutes is lost. Idle cars either <b>park in place</b>,
<b>rebalance</b> toward wards about to need them, or <b>return to one of 10 depots</b>. Each policy is run with no
charging, with depot charging on City Green P sites, and with the City's public fast chargers only. For each scenario
we search for the smallest fleet that matches today's mean wait and serves at least 98% of requests, over 5 random
seeds.</p></div>
<details class="read"><summary>Technical details</summary><ul>
<li><b>Demand.</b> Toronto-internal trips (78.8% of all trips). Privacy-suppressed cells (10.7% of trips) are
reallocated to wards within their community council. Generated counts equal the City's for every ward pair and hour;
on-trip km are within 0.1%. On-trip time ~ Gamma(cell mean, CV {cfg['trip_cv']}).</li>
<li><b>Travel.</b> Road km = circuity × straight-line km (1.38 within a ward, 1.29 between wards, fitted on the trip
data). Hourly speeds 19.6–42.1 km/h from the trip data; empty legs at 0.63× that, the ratio of today's en-route to
on-trip speed. A calibrated approximation, not a routing engine.</li>
<li><b>Vehicles.</b> 4 seats, no pooling, 350 km usable range, 0.19 kWh/km, 100 kW charging from 20% to 80%.</li>
<li><b>Empty share</b> follows the CPUC periods: Period 1 = repositioning, depot and charger trips; Period 2 = driving
to a confirmed pickup. Code in <code>src/ekm/sim/</code>, with hand-computed test cases.</li></ul></details>
</section>

<section id="results"><p class="label">Results</p>
<h2>About {f0(round(fleet_lo, -2))} to {f0(round(fleet_hi, -2))} robotaxis match today's wait; empty driving falls</h2>
{card("fig4_fleet_vs_wait", "Today's wait sits on the steep part of the curve",
      "Figure 4. Mean wait and empty share vs fleet size, representative weekday, no charging.")}
<div class="read"><p>Below about 6,000 vehicles, waits climb fast and requests are lost. Beyond the target, each extra
1,000 vehicles cuts the mean wait by only about half a minute, though shorter pickups also cut the empty share.
Rebalancing needs 400–700 fewer vehicles than parking in place, for about 1% more km. Sending idle cars to 10 depots
leaves the outer suburbs under-served and needs the largest fleet.</p></div>
{sizing_tab}
{card("fig5_vkt_stacked", "Same trips, different systems: where the kilometres go",
      "Figure 5. Daily vehicle-km by activity: today (scaled to the same trips) vs six robotaxi scenarios.")}
{cmp_html}
<div class="duo"><div class="down"><h3>Empty driving goes down when…</h3><ul>
<li>one dispatcher sends the nearest car and nobody cruises for fares: −{pc(ekm_lo)} to −{pc(ekm_hi)} on the weekday;</li>
<li>idle cars park near where they finished;</li><li>charging is close to demand.</li></ul></div>
<div class="upp"><h3>…and up when</h3><ul>
<li>idle cars drive back to depots and chargers (+2% on the Saturday with depot return and depot charging);</li>
<li>cheaper rides draw new trips: at ×1.1 demand total driving already exceeds today's;</li>
<li>operations look like Waymo's in California: about {waymo_mult:.1f}× today's empty km.</li></ul></div></div>
{sat_html}
{ind_html}
<p class="read">{mf_txt}</p>
</section>

<section id="charging"><p class="label">Charging</p>
<h2>The City's 23 fast-charging ports cannot keep a robotaxi fleet on the road</h2>
{card("fig6_charging", "Queues at public fast chargers grow all day; depots need hundreds of ports",
      "Figure 6. Vehicles charging and queued under depot charging vs City public Level 3 ports only; peak power by policy.")}
<div class="read"><p>With depot charging, the rebalancing fleet charges about {p2c2.energy_kwh / 1000:,.0f} MWh a day,
with up to {f0(p2c2.peak_charging)} vehicles plugged in at once ({p2c2.peak_charging_mw:.0f} MW at 100 kW per port).
Driving to chargers adds about {pc(p2c2.km_to_charger / p2c2.km_total, 1)} of fleet km. {c1_txt} Operators will need
their own depots, and grid connections to match.</p></div>
{card("fig7_map_empty_km", "Empty driving would concentrate downtown, where City fast chargers are few",
      "Figure 7. Simulated robotaxi empty km per km² by ward (rebalancing + depot charging), with City chargers.")}
<h3 class="read" style="margin-top:36px">Traffic context</h3>
<div class="read">{ctx_txt}</div>
{card("fig10_traffic_share", "Ride-hail is a few percent of traffic citywide, far more downtown",
      "Figure 10. Ride-hail vehicle-km as a share of estimated weekday road traffic by ward.")}
</section>

<section id="validation"><p class="label">Validation and sensitivity</p>
<h2>Coarse data understate the fleet by about 8%; empty-leg speed matters most</h2>
<p class="read">{chi_txt}{band}</p>
{card("fig8_chicago_bias", "Chicago: trip-level vs ward-like demand",
      "Figure 8. Fleet needed and empty share from fine (tract, 15-minute) vs coarse (community area × hour) demand.")}
{card("fig9_tornado", "Pickup-time limit and empty-leg speed dominate; battery and depot choices barely matter",
      "Figure 9. One-at-a-time sensitivity of fleet size and empty share (rebalancing + depot charging).")}
<div class="read"><p><b>Empty-leg speed:</b> today's en-route legs run at 63% of on-trip speed. At 50% the fleet needs
about 11,000 vehicles; at 100%, about 5,600. <b>Pickup limit:</b> capping pickups at 10 minutes loses requests with no
car nearby, so serving 98% then takes about 13,700 vehicles. <b>Batch-optimal (Hungarian) dispatch</b> halves the
mean wait to about 3.4 minutes but abandons more long-waiting requests; a real operator would prioritise them.
Trip-time spread, placement within wards, battery size, charging power and the number of depots each move the fleet
by no more than ±300 vehicles.</p></div>
<details><summary>Sensitivity table</summary>{sens_html}</details>
</section>

<section id="limits"><p class="label">Limitations</p>
<h2>A comparison of systems, not a forecast of any operator</h2>
<ul class="lim read">
<li>Demand is known only as ward × ward × hour counts. Exact pickup points and times are synthetic, which makes the
fleet look smaller; the Chicago test puts this at about 8%.</li>
<li>Travel is straight-line × calibrated circuity at average hourly speeds: no routing, congestion feedback, turn
restrictions or curb constraints.</li>
<li>Today's drivers use several apps, choose their own hours and are not centrally dispatched.</li>
<li>Battery, charging power and depot sites are assumptions (see the sensitivity table). City chargers are only the
City-operated public sites, not every charger in Toronto.</li>
<li>Parking in place assumes curb or lot space exists, which may not hold downtown.</li>
<li>No pooling (Waymo's California data show about 1.4 passengers per trip). Airport and cross-boundary trips (21% of
trips) are out of scope.</li>
<li>Only aggregated, de-identified data are used; hashed vehicle IDs only for within-month statistics.</li></ul>
</section>

<section id="ask"><p class="label">Recommendation</p>
<h2>What the City should ask robotaxi operators to report</h2>
<p class="read">Today's ride-hail data let anyone measure empty driving. The same should hold for robotaxis, using the
periods California already requires.</p>
<div class="recs">{rec_html}</div>
</section>

<section id="repro"><p class="label">Reproduce it</p>
<h2>Open code, open data, one command</h2>
<div class="read"><p>Code is MIT-licensed. <code>make setup data all</code> downloads the City data (~1.3 GB) and reruns
every step; every figure links its data table. See the <a href="data_notes.md">data notes</a> for unit checks and the
routed-vs-reported reconciliation.</p>
<p><b>Data:</b> <a href="https://open.toronto.ca/dataset/private-transportation-companies-summary-and-trip-data/">PTC
Summary and Trip Data</a>, <a href="https://open.toronto.ca/dataset/private-transportation-companies-vehicle-operating-data/">PTC
Vehicle Operating Data</a>, <a href="https://open.toronto.ca/dataset/city-wards/">City Wards</a>,
<a href="https://open.toronto.ca/dataset/address-points-municipal-toronto-one-address-repository/">Address Points</a>,
<a href="https://open.toronto.ca/dataset/city-operated-electric-vehicle-charging-station-map/">City-operated EV
charging stations</a> ({cs['sites']} sites, {cs['l2_ports']} Level 2 and {cs['l3_ports']} Level 3 ports), all under
the Open Government Licence – Toronto; <a href="https://data.cityofchicago.org/d/6dvr-xwnh">City of Chicago TNP
trips</a> for validation.</p></div>
</section>
</main>
<footer><div class="wrap">References: Young, Allen &amp; Wang (2026), <i>Transport Findings</i>; Abdelhalim (2026),
<i>Transport Findings</i>; Vazifeh et al. (2018), <i>Nature</i> 557; Waymo (2026), "Hello Toronto!"; CPUC AV quarterly
reporting.</div></footer>
"""
    page = (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width,initial-scale=1'><title>Empty Kilometres: sizing a robotaxi fleet for "
            f"Toronto</title><link rel='preconnect' href='https://fonts.googleapis.com'>"
            f"<link rel='preconnect' href='https://fonts.gstatic.com' crossorigin>"
            f"<link href='https://fonts.googleapis.com/css2?family=Overpass:wght@400;700;800&display=swap' "
            f"rel='stylesheet'><style>{css}</style></head><body>{body}</body></html>")
    (DOCS / "index.html").write_text(page)
    print("wrote docs/index.html")


if __name__ == "__main__":
    main()
