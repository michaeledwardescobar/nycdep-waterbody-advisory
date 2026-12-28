#!/usr/bin/env python3
"""
advisory_page.py — build the public advisory page (one self-contained HTML file).

Pick a waterbody and see: whether DEP listed it under advisory at the last check,
how often it has been under advisory since 2018, and how it ranks citywide.

Inputs (all already in the repo):
  analysis/all_waterbody_episodes*.csv, analysis/waterbody_summary*.csv
      the reconstruction, written by reconstruct_all.py. The page can show it
      under DEP's rules at the time (the default) or today's rules throughout
  analysis/cso_volume_by_year.csv, written by cso_volume_history.py
  data/rain_history/      to know when each gauge was reliable
  data/advisory_log_*.csv DEP's own advisories, for the status at the last poll

The page also fetches data/latest_status.json (written by every complete poll) when
it is opened, so its status is as fresh as the last poll, not the last build.

Usage:  python analysis/advisory_page.py --out site/index.html
"""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

import reconstruct_all as ra

ROOT = ra.ROOT
HERE = Path(__file__).resolve().parent
NY = ZoneInfo("America/New_York")
EPOCH = pd.Timestamp("2018-01-01")
HOUR = pd.Timedelta(hours=1)
MIN_RELIABLE = 0.5      # hide a year when its gauge worked less than half the time

GAUGES = {"26": "26th Ward", "BB": "Bowery Bay", "CI": "Coney Island",
          "HP": "Hunts Point", "JA": "Jamaica", "NC": "Newtown Creek",
          "NR": "North River", "OB": "Oakwood Beach", "OH": "Owls Head",
          "PR": "Port Richmond", "RH": "Red Hook", "RK": "Rockaway",
          "TI": "Tallman Island", "WI": "Wards Island"}


def last_status(n_bodies):
    """DEP's WQ advisories at the most recent complete poll, in the same shape
    as data/latest_status.json."""
    for f in sorted((ROOT / "data").glob("advisory_log_*.csv"), reverse=True):
        log = pd.read_csv(f)
        log = log[log.advisory_type == "WQ"]
        rows = log.groupby("poll_time_utc").size()
        full = rows[rows == n_bodies]
        if full.empty:
            continue
        poll = full.index.max()
        until = {}
        for r in log[log.poll_time_utc == poll].itertuples():
            end = None
            if r.duration_hr > 0:
                start = datetime.fromisoformat(r.occurred_on).replace(tzinfo=NY)
                end = (start.astimezone(timezone.utc)
                       + timedelta(hours=float(r.duration_hr))
                       ).strftime("%Y-%m-%dT%H:%M:%SZ")
            until[r.waterbody] = end
        return {"polled": poll, "until": until}
    return {"polled": None, "until": {}}


def day_ranges(mask):
    """[first_day, last_day] offsets from 2018-01-01 for runs of flagged days."""
    out = []
    for d in ((t - EPOCH).days for t in mask.index[mask]):
        if out and d == out[-1][1] + 1:
            out[-1][1] = d
        else:
            out.append([d, d])
    return out


def by_year(e, years, good_hours, start, data_end):
    """Percent of each year's reliable gauge hours spent under advisory."""
    out = []
    for y in years:
        a = max(pd.Timestamp(y, 1, 1), start)
        b = min(pd.Timestamp(y + 1, 1, 1), data_end)
        if b <= a or good_hours.get(y, 0) < MIN_RELIABLE * ((b - a) / HOUR):
            out.append(None)
            continue
        under = ((e.until.clip(upper=b) - e.start.clip(lower=a)) / HOUR).clip(lower=0)
        out.append(round(min(100, 100 * under.sum() / good_hours[y]), 1))
    return out


def hour_pairs(e):
    return [[int((s - EPOCH) / HOUR), int((u - s) / HOUR)]
            for s, u in zip(e.start, e.until)]


def build_data():
    summary = pd.read_csv(HERE / "waterbody_summary.csv", dtype={"gauge": str})
    eps = pd.read_csv(HERE / "all_waterbody_episodes.csv",
                      parse_dates=["start", "until"])
    panel, filled = ra.load_clean()
    data_end = panel.index.max() + HOUR      # hour labels mark the hour's start
    years = list(range(EPOCH.year, data_end.year + 1))

    ok = panel.notna()
    good_hours = ok.groupby(ok.index.year).sum()
    out_days = {g: day_ranges((~ok[g]).groupby(ok.index.normalize()).mean() >= 0.5)
                for g in panel.columns}

    stand_in = {g: dict(by=by, named=g not in ra.GUESSED, days=day_ranges(
        filled[g].groupby(ok.index.normalize()).mean() >= 0.5))
        for g, by, _, _ in ra.STAND_IN}
    rules = pd.read_csv(ra.ROOT / "data/model_config/rules_2019_2025.csv").set_index("waterbody")
    then = pd.read_csv(HERE / "waterbody_summary_at_the_time.csv",
                       dtype={"gauge_then": str, "gauge_now": str})
    then["rank"] = then.pct_time.rank(method="min", ascending=False)
    then = then.set_index("waterbody")
    eps_then = pd.read_csv(HERE / "all_waterbody_episodes_at_the_time.csv",
                           parse_dates=["start", "until"])
    cso = pd.read_csv(HERE / "cso_volume_by_year.csv")

    summary = summary.sort_values("pct_time", ascending=False, kind="stable")
    # Equal percentages share a rank.
    summary["rank"] = summary.pct_time.rank(method="min", ascending=False).astype(int)

    bodies = []
    for w in summary.itertuples():
        e = eps[eps.waterbody == w.waterbody].sort_values("start")
        volumes = cso[cso.waterbody == w.waterbody]
        t = then.loc[w.waterbody]
        old = dict(seen=[int(t.listed), int(t.checkable)])
        if pd.notna(rules.over_in[w.waterbody]):
            old["over"] = rules.over_in[w.waterbody]
        elif isinstance(rules.note[w.waterbody], str):
            old["rough"] = True
        if pd.notna(t.pct_time):
            good = pd.concat([ok[t.gauge_then][ra.RULES_FROM:ra.RULES_CHANGED - HOUR],
                              ok[t.gauge_now][ra.RULES_CHANGED:]])
            et = eps_then[eps_then.waterbody == w.waterbody].sort_values("start")
            old.update(
                g0=t.gauge_then, thr0=t.threshold_then_in, pct=t.pct_time,
                rank=int(t["rank"]), per=round(t.episodes_per_yr),
                med=int(t.median_dur_hr), ep=hour_pairs(et),
                yr=by_year(et, years, good.groupby(good.index.year).sum(),
                           ra.RULES_FROM, data_end),
                cso=[[int(v.year), round(v.volume_then_mg), int(v.gauge_then_pct)]
                     for v in volumes.dropna().itertuples()])
        bodies.append(dict(
            n=w.waterbody, g=w.gauge, thr=w.threshold_in, pct=w.pct_time,
            rank=w.rank, per=round(w.episodes_per_yr), med=w.median_dur_hr,
            yr=by_year(e, years, good_hours[w.gauge], EPOCH, data_end), then=old,
            cso=[[int(v.year), round(v.volume_mg), int(v.gauge_pct)] for v in
                 volumes.itertuples()],
            ep=hour_pairs(e)))
    return dict(
        bodies=bodies, years=years, gauges=GAUGES, out=out_days, standIn=stand_in,
        endHour=int((data_end - EPOCH) / HOUR),
        thenFrom=(ra.RULES_FROM - EPOCH).days, changed=(ra.RULES_CHANGED - EPOCH).days,
        status=last_status(len(bodies)),
        built=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="site/index.html")
    out = Path(p.parse_args().out)
    data = json.dumps(build_data(), separators=(",", ":")).replace("</", "<\\/")
    html = (HERE / "advisory_page.html").read_text(encoding="utf-8")
    assert html.count("__DATA__") == 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html.replace("__DATA__", data), encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
