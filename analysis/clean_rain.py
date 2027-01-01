"""
clean_rain.py — builds the cleaned rain record from DEP's raw gauge readings.

There are two rain datasets:
  data/rain_history/   RAW. Exactly what DEP's website serves. Never edited.
  data/rain_cleaned/   CLEANED. This project's best estimate of the rain that fell
                       at each gauge, built here from the raw record alone.
Every difference between them is a row in data/rain_cleaned/corrections.csv.

Recreating DEP's advisories uses neither as is: it uses the raw readings plus the few
changes DEP itself made (data/model_config/dep_rain_decisions.csv). Nothing in this
script feeds into that.

What gets corrected, in order
  1. False rain is set to zero: totals counted twice, and single-hour bursts that no
     storm could cause (see rain_check.py), and "steady drip": half an inch or more
     logged over 10 or more hours in a day while the four nearest gauges stay dry.
  2. A gauge that reads high or low by a steady factor for months is divided by that
     factor (DRIFT). This is the standard double-mass correction. It keeps the
     gauge's own storms, so local cloudbursts survive.
  3. Readings that can't be trusted are replaced using the nearest working gauges:
       broken     within 3 days of an impossible hour (over 3.2 in while no other
                  gauge has 0.2 in)
       outage     under 0.1 in over 30 days while the others caught over 2 in
       unsteady   wrong in nearly every storm for a season, but not by a steady
                  factor: over 15 storms in a row, the typical (median) one is under
                  0.6 or over 1.5 times what the nearest gauges caught. One or two big
                  local storms can't trigger this, so cloudbursts stay in.
       missed     nothing (0.02 in at most) in a storm that gave each of its three
                  nearest working gauges at least a quarter inch
     DEP's own gauge swaps are NOT copied. At Newtown Creek and Tallman Island, for
     example, DEP used Bowery Bay for months while the gauge itself was working.

How a gap is filled
  Each storm's depth is the average of the four nearest working gauges, weighted by
  1/distance squared. Its timing, hour by hour, is that of the nearest one. Averaging
  every hour instead would smear the storm out and make it look longer and gentler.

What isn't corrected
  A gauge that merely differs from its neighbors in a storm. Storms differ over a few
  miles. All of these gauges also read about 10% below radar, as rain gauges usually
  do; that is left alone.

Usage:  python analysis/clean_rain.py
Writes: data/rain_cleaned/YEAR.csv         hourly inches, one column per gauge
        data/rain_cleaned/corrections.csv  every change, with the reason
        analysis/rain_vs_radar.csv         both datasets against DEP's radar rain
"""
from pathlib import Path

import numpy as np
import pandas as pd

from rain_check import SITES, false_rain, miles, nearest
from reconstruct_all import load_panel

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "rain_cleaned"
RADAR = ROOT / "data" / "radar_rain" / "dep_radar_rain.csv"
# (gauge, from, to, times what its nearest gauges caught). The totals come from
# storms of 0.1 in or more. An open end means it is still happening; the script
# warns if the factor stops fitting, for example because DEP fixed the gauge.
DRIFT = [("PR", "2018-01-01", "2019-06-30", 0.61),
         ("PR", "2024-05-05", None, 1.95),
         ("RK", "2025-11-01", None, 1.60)]
GAP = 6               # dry hours that end a storm
DRY = 0.02            # inches; the most a gauge may show and still have "missed" a storm
MISSED = 0.25         # inches at each of the three nearest gauges
RUN = 15              # storms in a row used to judge a gauge
LOW, HIGH = 0.6, 1.5  # limits for the typical storm in a run, against the nearest gauges


def windows(mask):
    """First and last hour of each unbroken stretch of True."""
    edge = np.diff(np.r_[0, mask.to_numpy().astype(int), 0])
    return zip(mask.index[np.flatnonzero(edge == 1)],
               mask.index[np.flatnonzero(edge == -1) - 1])


def storms(rain, limit=0.0):
    """Number the storms at one place: rainy hours no more than GAP apart."""
    wet = np.flatnonzero((rain > limit).to_numpy())
    label = pd.Series(-1, index=rain.index)
    if len(wet):
        label.iloc[wet] = np.r_[0, np.cumsum(np.diff(wet) > GAP)]
    return label


def around(panel, g, n=4):
    """Median of the nearest working gauges, hour by hour."""
    return panel[nearest(g, n)].median(axis=1)


def steady_drip(panel, g):
    """Rainy hours at one gauge, 10 or more in a day, with its neighbors all dry."""
    near = panel[nearest(g, 4)].rolling(3, center=True, min_periods=1).max().max(axis=1)
    alone = (panel[g] > 0) & (near < 0.001)
    many = ((alone.rolling("24h").sum() >= 10)
            & (panel[g].where(alone, 0).rolling("24h").sum() >= 0.5))
    many = many[::-1].rolling(24, min_periods=1).max()[::-1].astype(bool)
    return alone & many


def find_bad(panel):
    """Why each untrusted reading is untrusted ('' where it is fine)."""
    why = pd.DataFrame("", index=panel.index, columns=panel.columns)
    half = pd.Timedelta(days=3)
    for g in panel:
        rest = panel.drop(columns=g)
        for t in panel.index[(panel[g] > 3.2) & (rest.max(axis=1) < 0.2)]:
            why.loc[t - half:t + half, g] = "broken"
        dead = ((panel[g].rolling("30D").sum() < 0.1)
                & (rest.median(axis=1).rolling("30D").sum() > 2.0))
        dead = dead[::-1].rolling("30D", min_periods=1).max()[::-1].astype(bool)
        why.loc[dead, g] = "outage"
    working = panel.mask(why != "")
    for g in panel:
        near = around(working, g).where(working[g].notna())
        label = storms(near.fillna(0), DRY / 2)
        t = pd.DataFrame(dict(own=working[g], near=near, k=label, hour=panel.index))
        t = t[t.k >= 0].groupby("k").agg(own=("own", "sum"), near=("near", "sum"),
                                         start=("hour", "min"), end=("hour", "max"))
        t = t[t.near >= 0.15]
        typical = (t.own / t.near).rolling(RUN).median().to_numpy()
        for i in np.flatnonzero((typical < LOW) | (typical > HIGH)):
            span = slice(t.start.iloc[i - RUN + 1], t.end.iloc[i])
            why.loc[span, g] = why.loc[span, g].replace("", "unsteady")
    working = panel.mask(why != "")
    for g in panel:
        three = [n for n in nearest(g, len(SITES) - 1)]
        label = storms(around(working, g), DRY / 2)
        for _, hours in label[label >= 0].groupby(label[label >= 0]).groups.items():
            span = slice(hours[0], hours[-1])
            if working[g][span].isna().any() or working[g][span].sum() > DRY:
                continue
            near = [working[n][span].sum() for n in three
                    if working[n][span].notna().all()][:3]
            if len(near) == 3 and min(near) >= MISSED:
                why.loc[span, g] = "missed"
    return why


def fill(panel, why):
    """Replace untrusted readings: depth from four gauges, timing from the nearest."""
    working = panel.mask(why != "")
    out = panel.copy()
    for g in panel:
        bad = why[g] != ""
        if not bad.any():
            continue
        order = nearest(g, len(SITES) - 1)
        near = working[order]
        rank = near.notna().cumsum(axis=1).where(near.notna())
        weight = (rank <= 4) * np.array([1 / miles(SITES[g], SITES[n]) ** 2
                                         for n in order])
        depth = (near.fillna(0) * weight).sum(axis=1) / weight.sum(axis=1)
        new = pd.Series(0.0, index=panel.index)
        label = storms(depth.where(bad, 0.0))
        for _, hours in label[label >= 0].groupby(label[label >= 0]).groups.items():
            total = depth[hours].sum()
            for n in order:
                shape = near[n][hours]
                if shape.notna().all() and shape.sum() > 0.25 * total:
                    new[hours] = shape * total / shape.sum()
                    break
            else:
                new[hours] = depth[hours]
        out.loc[bad, g] = new[bad]
    return out


def build():
    """Returns (raw, cleaned, corrections)."""
    raw = load_panel()
    panel = raw.copy()
    log = []
    for r in false_rain(raw).itertuples():
        panel.loc[r.hour, r.gauge] = 0.0
        log.append((r.gauge, r.hour, r.hour, "false rain: " + r.kind, "set to zero"))
    drips = {g: steady_drip(panel, g) for g in panel}
    for g, drip in drips.items():
        if drip.any():
            panel.loc[drip, g] = 0.0
            hours = drip.index[drip]
            log.append((g, hours[0], hours[-1], "false rain: steady drip",
                        f"{len(hours)} hours set to zero"))
    for g, start, end, factor in DRIFT:
        panel.loc[start:end, g] /= factor
        stretch = panel.loc[start:end].index
        log.append((g, stretch[0], stretch[-1],
                    f"reads {factor} times its nearest gauges",
                    f"divided by {factor}"))
    why = find_bad(panel)
    cleaned = fill(panel, why)
    for g in panel:
        for reason in ("broken", "outage", "unsteady", "missed"):
            for a, b in windows(why[g] == reason):
                log.append((g, a, b, reason, "filled from the nearest working gauges"))
    log = pd.DataFrame(log, columns=["gauge", "start", "end", "problem", "correction"])
    log["raw_in"] = [round(raw.loc[r.start:r.end, r.gauge].sum(), 2)
                     for r in log.itertuples()]
    log["cleaned_in"] = [round(cleaned.loc[r.start:r.end, r.gauge].sum(), 2)
                         for r in log.itertuples()]
    return raw, cleaned, log.sort_values(["start", "gauge", "problem"])


def load_cleaned():
    """The cleaned record, as written by this script."""
    parts = [pd.read_csv(f, index_col=0, parse_dates=True)
             for f in sorted(OUT.glob("2*.csv"))]
    return pd.concat(parts)


def against_radar(raw, cleaned):
    """Monthly and yearly totals next to DEP's radar rain, which isn't used above."""
    radar = pd.read_csv(RADAR, dtype={"gauge": str})
    rows = []
    for r in radar.itertuples():
        span = str(r.year) if r.month == "all" else f"{r.year}-{int(r.month):02d}"
        rows.append(dict(gauge=r.gauge, year=r.year, month=r.month,
                         radar_in=r.radar_in,
                         raw_in=round(raw.loc[span, r.gauge].sum(), 2),
                         cleaned_in=round(cleaned.loc[span, r.gauge].sum(), 2)))
    return pd.DataFrame(rows)


def main():
    raw, cleaned, log = build()
    OUT.mkdir(exist_ok=True)
    for year, part in cleaned.groupby(cleaned.index.year):
        part.round(4).to_csv(OUT / f"{year}.csv", index_label="hour", float_format="%.5g")
    log.to_csv(OUT / "corrections.csv", index=False)
    table = against_radar(raw, cleaned)
    table.to_csv(ROOT / "analysis" / "rain_vs_radar.csv", index=False)
    changed = (raw - cleaned).abs() > 1e-4
    print(f"Wrote the cleaned rain record: {len(log)} corrections, "
          f"{100 * changed.sum().sum() / raw.size:.1f}% of hours changed")
    for g, start, end, factor in DRIFT:
        if end is None:
            recent = raw[g].index >= raw.index[-1] - pd.Timedelta(days=90)
            own, near = raw[g][recent].sum(), around(cleaned, g)[recent].sum()
            if near > 4 and not 0.7 < own / near / factor < 1.4:
                print(f"::warning::{g} no longer reads {factor} times its neighbors "
                      f"({own / near:.2f} over 90 days). Check DRIFT in clean_rain.py.")


if __name__ == "__main__":
    main()
