"""
compare_volumes.py — this project's yearly overflow volumes next to DEP's own.

Two estimates of the same thing, made differently:
  DEP's annual report  a full sewer model of every pipe and regulator, run with weather
                       radar, so it sees the rain that fell on each drainage area
  this project         one formula per waterbody, fed by one rain gauge that can be
                       several miles from the outfalls
Neither is a measurement. Close agreement means the short formula stands in well for the
full model. A gap can come from the formula, the gauge, or rain that fell on one and
not the other.

Three versions of this project's number, in million gallons:
  project_as_read_mg   DEP's formula at the time, with its gauge readings as they are
  project_mg           the same without the false rain (see rain_check.py), plus the
                       estimate for gauge outages DEP didn't flag (see ../missed/)
  project_today_mg     today's formula, without the false rain; outages not filled

Usage:  python analysis/outfalls/compare_volumes.py
        (after cso_volume_history.py and extract_reports.py)
Writes: analysis/outfalls/dep_vs_project.csv        each waterbody and year
        analysis/outfalls/dep_vs_project_total.csv  each waterbody, all years together
"""
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from rain_check import SITES, miles                      # noqa: E402
from reconstruct_all import load_old_rules               # noqa: E402

YEARS = (2020, 2021, 2022, 2024, 2025)
GROUPS = {"East River": "East River (all stretches)",
          "Western Long": "East River (all stretches)",
          "Gowanus": "Gowanus Canal (both parts)",
          "Newtown": "Newtown Creek (both parts)",
          "Hudson": "Hudson River (both parts)"}
CUT_OFF_2020 = ["Harlem River", "East River (all stretches)", "Hudson River (both parts)"]


def group(waterbody):
    return next((g for start, g in GROUPS.items() if waterbody.startswith(start)),
                waterbody)


def main():
    out = pd.read_csv(HERE / "outfalls.csv").dropna(subset=["waterbody_group"])
    dep = out.groupby("waterbody_group")[[f"mg_{y}" for y in YEARS]].sum()
    gauge = load_old_rules().set_index("waterbody").sensor_id

    vol = pd.read_csv(HERE.parent / "cso_volume_by_year.csv")
    vol["waterbody_group"] = vol.waterbody.map(group)
    vol["gauge"] = vol.waterbody.map(gauge)
    missed = pd.read_csv(HERE.parent / "missed" / "missed_overflow.csv",
                         parse_dates=["start"])
    missed = missed.groupby([missed.waterbody.map(group),
                             missed.start.dt.year]).volume_then_mg.sum()

    # How far the overflow is from the gauge that is used to estimate it.
    average = out[[f"mg_{y}" for y in YEARS[1:]]].mean(axis=1)
    gauges = vol.groupby("waterbody_group").gauge.unique()
    far = {}
    for name, rows in out.groupby("waterbody_group"):
        if name in gauges.index:
            d = [min(miles((r.lat, r.lon), SITES[g]) for g in gauges[name])
                 for r in rows.itertuples()]
            w = average[rows.index]
            far[name] = round((pd.Series(d, rows.index) * w).sum() / w.sum(), 1)

    rows = []
    for (name, year), v in vol[vol.year.isin(YEARS)].groupby(["waterbody_group", "year"]):
        if name not in dep.index:
            continue
        cut = year == 2020 and name in CUT_OFF_2020
        gap = missed.get((name, year), 0.0)
        rows.append(dict(
            waterbody=name, year=year, gauges=" ".join(sorted(gauges[name])),
            miles_to_gauge=far[name],
            dep_report_mg=None if cut else round(dep.loc[name, f"mg_{year}"], 1),
            project_as_read_mg=round(v.volume_then_mg.sum(), 1),
            project_mg=round(v.volume_then_no_false_rain_mg.sum() + gap, 1),
            of_which_unflagged_outages_mg=round(gap, 1),
            project_today_mg=round(v.volume_no_false_rain_mg.sum(), 1),
            gauge_pct=int(v.gauge_then_pct.min())))
    t = pd.DataFrame(rows)
    t.to_csv(HERE / "dep_vs_project.csv", index=False)

    both = t.dropna(subset=["dep_report_mg"])
    total = both.groupby(["waterbody", "gauges", "miles_to_gauge"], as_index=False)[
        ["dep_report_mg", "project_mg", "project_today_mg"]].sum()
    total.insert(3, "years", both.groupby("waterbody").year.nunique().to_numpy())
    tidy = ["dep_report_mg", "project_mg", "project_today_mg"]
    total[tidy] = total[tidy].round(0)
    total["project_vs_dep"] = (total.project_mg / total.dep_report_mg).round(2)
    total["today_vs_dep"] = (total.project_today_mg / total.dep_report_mg).round(2)
    total = total.sort_values("dep_report_mg", ascending=False)
    total.to_csv(HERE / "dep_vs_project_total.csv", index=False)
    print(total.to_string(index=False))
    print(both.groupby("year")[["dep_report_mg", "project_as_read_mg", "project_mg",
                                "project_today_mg"]].sum().round().to_string())


if __name__ == "__main__":
    main()
