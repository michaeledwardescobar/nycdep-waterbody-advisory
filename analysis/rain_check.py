"""
rain_check.py — finds rain in DEP's gauge record that almost certainly never fell.

Rain really does differ across the city, so a gauge that disagrees with the rest
isn't wrong for that reason. A summer cloudburst can soak one neighborhood and miss
the next. The checks therefore use how a gauge works and its four NEAREST gauges
(1 to 12 miles away), never the citywide average.

Three kinds of false rain are listed in false_rain.csv:

  recount    Each gauge keeps a running total. Sometimes that total is logged again
             as a single hour of new rain: either all of it, or 72.25% of it. Rain
             can't fall in an exact fraction of what fell before, so the 72.25% kind
             is identified by its arithmetic alone. (0.7225 is also how DEP's feed
             splits one 0.01 in tip between two hours: 0.007225 + 0.002775.) A full
             recount must also have no rain at the gauge or its four nearest
             gauges from the hour before to the hour after.
  isolated   0.8 in or more in a single hour, with at most one 0.01 in tip at the
             gauge in the hours before and after, and no rain (0.02 in at most) at
             the four nearest gauges. A storm cell moves 10 to 30 mph, so a real one
             would leave a trace. If any of the four caught rain, the reading stays.

Also compares each gauge with its three nearest neighbors in every storm, year by year
(gauge_vs_neighbors.csv). A gauge near 1.0 agrees with them over time. Cloudbursts
push single storms up or down but average out; a gauge that reads twice its
neighbors in nearly every storm for months has a gauge problem.

The opposite problem is listed in silent_storms.csv: storms where a gauge recorded
nothing (0.02 in at most) while each of its three nearest gauges caught half an inch or
more. Most are probably short outages, though a few could be real gaps in the rain.
They are not filled in anywhere.

The advisory history does NOT use this. DEP's own advisories used the false rain,
so removing it would make the history less like what DEP posted. It is used only
for the second overflow volume estimate in cso_volume_history.py.

Usage:  python analysis/rain_check.py
Writes: analysis/false_rain.csv, gauge_vs_neighbors.csv, silent_storms.csv
"""
from pathlib import Path

import numpy as np
import pandas as pd

from rainfall_map import GAUGE_SITES
from reconstruct_all import STAND_IN, load_panel, qc, substitute

OUT = Path(__file__).resolve().parent
RECOUNT = 0.7225      # share of the running total that gets logged again
TIP = 0.01            # inches per tip of the gauge's bucket
MIN_RECOUNT = 0.10    # smallest partial recount worth listing (running total, inches)
MIN_FULL = 0.25       # smallest full recount
MIN_ISOLATED = 0.8    # inches in one hour
DRY = 0.02            # most rain a "dry" neighbor may show in three hours
WINDOW = 96           # hours a running total can reach back
SITES = {("26" if g[0] == "26W" else g[0]): (g[3], g[4]) for g in GAUGE_SITES}


def miles(a, b):
    """Distance between two (lat, lon) points, fine at city scale."""
    return 69.0 * np.hypot(a[0] - b[0],
                           (a[1] - b[1]) * np.cos(np.radians(40.7)))


def nearest(gauge, n=4, leave_out=()):
    others = [g for g in SITES if g != gauge and g not in leave_out]
    return sorted(others, key=lambda g: miles(SITES[gauge], SITES[g]))[:n]


def false_rain(panel):
    """One row per false reading, with what the nearest gauges caught."""
    rain = panel.fillna(0)
    three = rain.rolling(3, center=True, min_periods=1).sum()
    rows = []
    for g in rain.columns:
        near = nearest(g)
        s = rain[g].to_numpy()
        total = np.r_[0, np.cumsum(s)]
        own = three[g].to_numpy() - s
        others = three[near].max(axis=1).to_numpy()
        for i in np.flatnonzero(s >= RECOUNT * MIN_RECOUNT - 1e-4):
            running = total[i] - total[np.maximum(i - np.arange(1, WINDOW + 1), 0)]
            before = round(s[i] / (RECOUNT * TIP)) * TIP
            whole_tips = abs(s[i] / TIP - round(s[i] / TIP)) < 0.02
            if (not whole_tips and abs(s[i] - RECOUNT * before) < 4e-5
                    and np.abs(running - before).min() <= 1.2 * TIP):
                kind = "recount (72.25%)"
            elif own[i] > 1.1 * TIP or others[i] > DRY + 1e-4:
                continue
            elif s[i] >= MIN_FULL and np.abs(running - s[i]).min() < 0.006:
                kind, before = "recount (all)", s[i]
            elif s[i] >= MIN_ISOLATED:
                kind, before = "isolated", np.nan
            else:
                continue
            rows.append(dict(
                gauge=g, hour=rain.index[i], inches=round(s[i], 3), kind=kind,
                running_total_in=round(before, 2), nearest_gauges=" ".join(near),
                nearest_miles=" ".join(f"{miles(SITES[g], SITES[n]):.1f}" for n in near),
                nearest_most_in=round(others[i], 2)))
    return pd.DataFrame(rows).sort_values(["hour", "gauge"]).reset_index(drop=True)


def load_without_false_rain():
    """Like reconstruct_all.load_clean(), with the false rain set to zero first."""
    panel = load_panel()
    for r in false_rain(panel).itertuples():
        panel.loc[r.hour, r.gauge] = 0.0
    return substitute(qc(panel))


def storm_totals(panel):
    """Rain at every gauge in each storm, where a storm ends after 6 dry hours
    citywide. Gauges with missing hours in a storm are left blank for it."""
    wet = np.flatnonzero((panel.fillna(0).max(axis=1) >= 0.02).to_numpy())
    label = pd.Series(np.nan, index=panel.index)
    label.iloc[wet] = np.r_[0, np.cumsum(np.diff(wet) > 6)]
    label = label.ffill(limit=6)
    totals = panel.groupby(label).sum(min_count=1).mask(panel.isna().groupby(label).any())
    totals.index = pd.Series(panel.index, index=panel.index).groupby(label).min()
    return totals[totals.median(axis=1) >= 0.1]


def gauge_vs_neighbors(storms):
    rows = []
    for g in storms.columns:
        # Port Richmond has read about double since July 2024, so it isn't used
        # to judge others.
        near = nearest(g, 3, leave_out=("PR",))
        pair = pd.DataFrame(dict(own=storms[g], near=storms[near].mean(axis=1,
                                                                      skipna=False)))
        for year, s in pair.dropna().groupby(lambda t: t.year):
            rows.append(dict(gauge=g, year=year, neighbors=" ".join(near),
                             storms=len(s), gauge_in=round(s.own.sum(), 1),
                             neighbors_in=round(s.near.sum(), 1),
                             ratio=round(s.own.sum() / s.near.sum(), 2),
                             pct_storms_above=round(100 * (s.own > s.near).mean())))
    return pd.DataFrame(rows)


def silent_storms(storms):
    """Storms a gauge missed completely, unless DEP was already using another gauge."""
    rows = []
    for g in storms.columns:
        near = nearest(g, 3)
        around = storms[near].min(axis=1, skipna=False)
        for t in storms.index[(storms[g] <= DRY) & (around >= 0.5)]:
            if any(g == a and pd.Timestamp(b) <= t.normalize() <= pd.Timestamp(c)
                   for a, _, b, c in STAND_IN):
                continue
            rows.append(dict(gauge=g, storm_start=t, gauge_in=round(storms.loc[t, g], 2),
                             nearest_gauges=" ".join(near),
                             nearest_in=" ".join(f"{storms.loc[t, n]:.2f}" for n in near)))
    return pd.DataFrame(rows).sort_values(["storm_start", "gauge"])


def main():
    raw = load_panel()
    found = false_rain(raw)
    found.to_csv(OUT / "false_rain.csv", index=False)
    clean = raw.copy()
    for r in found.itertuples():
        clean.loc[r.hour, r.gauge] = 0.0
    storms = storm_totals(qc(clean))
    table = gauge_vs_neighbors(storms)
    table.to_csv(OUT / "gauge_vs_neighbors.csv", index=False)
    silent = silent_storms(storms)
    silent.to_csv(OUT / "silent_storms.csv", index=False)
    print(f"Wrote false_rain.csv ({len(found)} hours, {found.inches.sum():.0f} in), "
          f"gauge_vs_neighbors.csv and silent_storms.csv ({len(silent)})")
    print(found.groupby("kind").inches.agg(["size", "sum"]).round(1).to_string())
    now = table[table.year == table.year.max()]
    for r in now[(now.ratio > 1.4) | (now.ratio < 0.6)].itertuples():
        print(f"::warning::{r.gauge} has read {r.ratio}x its nearest gauges this year.")


if __name__ == "__main__":
    main()
