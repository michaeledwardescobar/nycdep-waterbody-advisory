"""
cso_volume_history.py — estimated sewer overflow (CSO) volume for every storm
since 2018, at the 32 waterbodies DEP publishes a volume formula for.

Applies DEP's formula (see estimate_cso_volume.py) to each finished storm: its
total rain, its length in hours, at the waterbody's DEP gauge. Two versions:

  volume_mg       today's coefficients for every year. The formula has been
                  checked against DEP's own output from July 2026 onward.
  volume_then_mg  the coefficients and gauges in DEP's old settings table, dated
                  April 2019 and in use until June 26, 2026; today's after that. DEP never published volumes from the old system,
                  so using the same equation is an assumption. Blank before
                  May 3, 2019.

Read both as what DEP's formula gives, not as measured overflow.

Broken gauges: see STAND_IN in reconstruct_all.py for the ones another gauge
fills. Other outages are left out, so those years are undercounts: see
gauge_pct (today's gauge) and gauge_then_pct.

Usage:  python analysis/cso_volume_history.py      (after reconstruct_all.py)
Writes: analysis/cso_storms.csv          one row per storm with a volume (today's formula)
        analysis/cso_volume_by_year.csv  volume_mg = million gallons,
                                         gauge_pct = share of the year with rain data
"""
from pathlib import Path

import numpy as np
import pandas as pd

import estimate_cso_volume as cso
from reconstruct_all import (EPOCH, HOUR, RULES_FROM, STAND_IN, load_clean,
                             load_old_rules, to_hours)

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


def main():
    panel, filled = load_clean()
    by_gauge = {g: storms(panel[g], filled[g]) for g in panel.columns}
    good = panel.notna()
    share = (100 * good.groupby(good.index.year).mean()).round()
    since = good[RULES_FROM:]
    share_then = (100 * since.groupby(since.index.year).mean()).round()
    old = pd.read_csv(OUT / "cso_params_2019_vs_2026.csv").set_index("waterbody")
    old_gauge = load_old_rules().set_index("waterbody").sensor_id
    rows, years = [], []
    for r in cso.load_rules().itertuples():
        s = volumes(by_gauge, r.gauge, r[3:9]).assign(waterbody=r.waterbody)
        rows.append(s)
        year = s.start.dt.year
        g_then = old_gauge[r.waterbody]
        then = volumes(by_gauge, g_then,
                       [old.loc[r.waterbody, f"{k}_2019"] for k in "ABCDEF"])
        then = pd.concat([then[(then.start >= RULES_FROM) & (then.start < NEW_SYSTEM)],
                          s[s.start >= NEW_SYSTEM]])
        by_then = then.groupby(then.start.dt.year).volume_mg.sum()
        for y in share.index:
            years.append(dict(waterbody=r.waterbody, year=y,
                              volume_mg=round(s.volume_mg[year == y].sum(), 1),
                              storms=int((year == y).sum()),
                              gauge_pct=int(share.loc[y, r.gauge]),
                              volume_then_mg=(round(by_then.get(y, 0.0), 1)
                                              if y in share_then.index else None),
                              gauge_then_pct=(share_then.loc[y, g_then]
                                              if y in share_then.index else None)))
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
