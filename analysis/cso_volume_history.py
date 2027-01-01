"""
cso_volume_history.py — estimated sewer overflow (CSO) volume for every storm
since 2018, at the 32 waterbodies DEP publishes a volume formula for.

Applies DEP's formula (see estimate_cso_volume.py) to each finished storm: its
total rain, its length in hours, at the waterbody's DEP gauge. Two versions:

  volume_mg       today's coefficients for every year. The formula has been
                  checked against DEP's own output from July 2026 onward.
  volume_then_mg  the coefficients and gauges in DEP's old settings table, dated
                  April 2019 and in use until June 26, 2026; today's after
                  that. Blank before May 3, 2019. DEP never published volumes
                  per storm from the old system; analysis/outfalls/ compares
                  the yearly totals with its annual reports.

volume_then_mg is the recreation of DEP: its formula and the rain as it used it, bad
readings included. Each volume also comes with the cleaned rain record instead (see
clean_rain.py): volume_cleaned_rain_mg and volume_then_cleaned_rain_mg. Comparing
them shows what the bad readings do. gauge_then_pct is the share of the year
without an outage DEP didn't notice; those weeks count as dry in volume_then_mg.

Read them all as what DEP's formula gives, not as measured overflow.

Broken gauges: see STAND_IN in reconstruct_all.py for the ones another gauge
fills. Other outages are left out, so those years are undercounts: see
gauge_pct (today's gauge) and gauge_then_pct.

Usage:  python analysis/cso_volume_history.py      (after reconstruct_all.py)
Writes: analysis/cso_storms.csv          one row per storm with a volume (today's
                                         formula, DEP's readings as they are)
        analysis/cso_volume_by_year.csv  volume_mg = million gallons,
                                         gauge_pct = share of the year with rain data
"""
from pathlib import Path

import numpy as np
import pandas as pd

import estimate_cso_volume as cso
from clean_rain import load_cleaned
from reconstruct_all import (EPOCH, HOUR, RULES_FROM, STAND_IN, load_as_dep_used,
                             load_clean, load_old_rules, to_hours)

OUT = Path(__file__).resolve().parent
NEW_SYSTEM = pd.Timestamp("2026-06-26")


def storms(series, filled):
    """Finished storms at one gauge, leaving out any touching an outage."""
    rain = series[series > 0]
    t = np.asarray(to_hours(rain.index))
    group = np.r_[0, np.cumsum(np.diff(t) > cso.GAP_HR)]
    g = pd.DataFrame(dict(t=t, inches=rain.to_numpy(),
                          stand_in=filled.reindex(rain.index).to_numpy()))
    s = g.groupby(group).agg(first=("t", "min"), last=("t", "max"),
                             depth=("inches", "sum"), peak=("inches", "max"),
                             stand_in=("stand_in", "any"))
    s["depth"] = s.depth.round(2)
    s["hours"] = s["last"] - s["first"] + 1
    out = np.asarray(to_hours(series.index[series.isna()]))
    lo = np.searchsorted(out, s["first"] - cso.GAP_HR)
    hi = np.searchsorted(out, s["last"] + cso.GAP_HR, "right")
    return s[(lo == hi) & (s.depth >= cso.MIN_DEPTH - cso.TOL)
             & (s.peak >= cso.MIN_PEAK - cso.TOL)]


def volumes(by_gauge, gauge, coefficients):
    """Storms at a gauge with their volume and clock times."""
    s = by_gauge[gauge].assign(gauge=gauge, **dict(zip("abcdef", coefficients)))
    s["volume_mg"] = cso.volume(s).clip(lower=0).round(1)
    # +1: from DEP's hour labels (the hour's start) to clock time.
    s["start"] = EPOCH + s["first"] * HOUR
    s["end"] = EPOCH + (s["last"] + 1) * HOUR
    return s[s.volume_mg > 0]


def both_versions(panel, filled, rules, old, old_gauge):
    """Every storm's volume at each waterbody: today's formula, and DEP's at the time."""
    by_gauge = {g: storms(panel[g], filled[g]) for g in panel.columns}
    for r in rules.itertuples():
        now = volumes(by_gauge, r.gauge, r[3:9]).assign(waterbody=r.waterbody)
        then = volumes(by_gauge, old_gauge[r.waterbody],
                       [old.loc[r.waterbody, f"{k}_2019"] for k in "ABCDEF"])
        then = pd.concat([then[(then.start >= RULES_FROM) & (then.start < NEW_SYSTEM)],
                          now[now.start >= NEW_SYSTEM]])
        yield r, now, then


def yearly(s):
    return s.groupby(s.start.dt.year).volume_mg.sum()


def main():
    panel, filled = load_clean()
    as_dep, swapped_in, dead = load_as_dep_used()
    good = panel.notna()
    share = (100 * good.groupby(good.index.year).mean()).round()
    since = ~dead[RULES_FROM:]
    share_then = (100 * since.groupby(since.index.year).mean()).round()
    old = pd.read_csv(OUT / "cso_params_2019_vs_2026.csv").set_index("waterbody")
    old_gauge = load_old_rules().set_index("waterbody").sensor_id
    setup = (cso.load_rules(), old, old_gauge)
    cleaned = load_cleaned()
    fixed = {r.waterbody: (yearly(now), yearly(then)) for r, now, then
             in both_versions(cleaned, cleaned.isna(), *setup)}
    dep = {r.waterbody: yearly(then) for r, _, then
           in both_versions(as_dep, swapped_in, *setup)}
    rows, years = [], []
    for r, now, _ in both_versions(panel, filled, *setup):
        rows.append(now)
        year = now.start.dt.year
        g_then = old_gauge[r.waterbody]
        by_now, by_then = yearly(now), dep[r.waterbody]
        fix_now, fix_then = fixed[r.waterbody]
        for y in share.index:
            had_rules = y in share_then.index
            years.append(dict(
                waterbody=r.waterbody, year=y,
                volume_mg=round(by_now.get(y, 0.0), 1),
                storms=int((year == y).sum()),
                gauge_pct=int(share.loc[y, r.gauge]),
                volume_then_mg=round(by_then.get(y, 0.0), 1) if had_rules else None,
                gauge_then_pct=share_then.loc[y, g_then] if had_rules else None,
                volume_cleaned_rain_mg=round(fix_now.get(y, 0.0), 1),
                volume_then_cleaned_rain_mg=(round(fix_then.get(y, 0.0), 1)
                                             if had_rules else None)))
    allrows = pd.concat(rows)
    for g, other, a, b in STAND_IN:
        swapped = (allrows.stand_in & (allrows.gauge == g) & (allrows.start >= a)
                   & (allrows.start < pd.Timestamp(b) + pd.Timedelta(days=1)))
        allrows.loc[swapped, "gauge"] = other
    allrows[["waterbody", "gauge", "start", "end", "depth", "hours", "volume_mg"]].rename(
        columns=dict(depth="rain_in")).sort_values(["waterbody", "start"]).to_csv(
        OUT / "cso_storms.csv", index=False)
    pd.DataFrame(years).to_csv(OUT / "cso_volume_by_year.csv", index=False)
    print(f"Wrote cso_storms.csv ({len(allrows)} storms) and cso_volume_by_year.csv")


if __name__ == "__main__":
    main()
