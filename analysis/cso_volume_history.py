"""
cso_volume_history.py — estimated sewer overflow (CSO) volume for every storm
since 2018, at the 32 waterbodies DEP publishes a volume formula for.

Applies DEP's current formula (see estimate_cso_volume.py) to each finished
storm: its total rain, its length in hours, at the waterbody's DEP gauge.

Read these as "what DEP's current formula gives", not as measured overflow.
The formula has been checked against DEP's own output from July 2026 onward.
DEP used different coefficients before June 26, 2026.

Broken gauges: Bowery Bay's rain stands in at Newtown Creek and Tallman Island,
as DEP did. Elsewhere outages are left out, so those years are undercounts:
see gauge_pct.

Usage:  python analysis/cso_volume_history.py      (after reconstruct_all.py)
Writes: analysis/cso_storms.csv          one row per storm with a volume
        analysis/cso_volume_by_year.csv  volume_mg = million gallons,
                                         gauge_pct = share of the year with rain data
"""
from pathlib import Path

import numpy as np
import pandas as pd

import estimate_cso_volume as cso
from reconstruct_all import EPOCH, HOUR, load_clean, to_hours

OUT = Path(__file__).resolve().parent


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


def main():
    panel, filled = load_clean()
    by_gauge = {g: storms(panel[g], filled[g]) for g in panel.columns}
    good = panel.notna()
    share = (100 * good.groupby(good.index.year).mean()).round()
    rows, years = [], []
    for r in cso.load_rules().itertuples():
        s = by_gauge[r.gauge].assign(waterbody=r.waterbody, gauge=r.gauge,
                                     **{k: getattr(r, k) for k in "abcdef"})
        s["volume_mg"] = cso.volume(s).round(1)
        s = s[s.volume_mg > 0]
        # +1: from DEP's hour labels (the hour's start) to clock time.
        s["start"] = EPOCH + s["first"] * HOUR
        s["end"] = EPOCH + (s["last"] + 1) * HOUR
        rows.append(s)
        year = s.start.dt.year
        for y in share.index:
            years.append(dict(waterbody=r.waterbody, year=y,
                              volume_mg=round(s.volume_mg[year == y].sum(), 1),
                              storms=int((year == y).sum()),
                              gauge_pct=int(share.loc[y, r.gauge])))
    allrows = pd.concat(rows)
    allrows["gauge"] = np.where(allrows.stand_in, "BB", allrows.gauge)
    allrows[["waterbody", "gauge", "start", "end", "depth", "hours", "volume_mg"]].rename(
        columns=dict(depth="rain_in")).sort_values(["waterbody", "start"]).to_csv(
        OUT / "cso_storms.csv", index=False)
    pd.DataFrame(years).to_csv(OUT / "cso_volume_by_year.csv", index=False)
    print(f"Wrote cso_storms.csv ({len(allrows)} storms) and cso_volume_by_year.csv")


if __name__ == "__main__":
    main()
