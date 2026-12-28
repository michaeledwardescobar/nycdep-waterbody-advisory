#!/usr/bin/env python3
"""
compare_filings.py — check the reconstructed advisories against the citywide
sewer overflow filings NYC DEP makes to New York State (SPRTK).

Two questions:
  1. On days DEP filed, was at least one waterbody under a modeled advisory?
     Asked of both histories: DEP's rules at the time, and today's rules.
  2. When a storm put 10 or more waterbodies under advisory, did DEP file that
     day or the next?

Most filings carry only a date, so everything is compared by calendar day.

Usage:  python sprtk/compare_filings.py     (after clean_sprtk.py)
Writes: analysis/cso_filings_vs_model.csv, one row per filing
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DAY = pd.Timedelta(days=1)
BIG = 10        # waterbodies starting an advisory on the same day


def main():
    source = sorted((ROOT / "sprtk").glob("sprtk_nyc_*.csv"))[-1]
    filings = pd.read_csv(source, parse_dates=["start_dt"])
    filings = filings[filings.facility.str.contains("City Wide CSO", na=False)].copy()
    filings["day"] = filings.start_dt.dt.normalize()
    eps, today = (pd.read_csv(ROOT / "analysis" / f, parse_dates=["start", "until"])
                  for f in ("all_waterbody_episodes_at_the_time.csv",
                            "all_waterbody_episodes.csv"))
    rain = pd.DataFrame({
        f.stem: pd.read_csv(f, parse_dates=["occurred_on"])
        .drop_duplicates("occurred_on").set_index("occurred_on").precip_in
        for f in sorted((ROOT / "data/rain_history").glob("*.csv"))})
    # A gauge reading over 3.2 in/hr is a glitch far more often than a storm.
    daily = rain.where(rain <= 3.2).resample("D").sum()

    def active(day, eps=eps):
        return eps[(eps.start < day + DAY) & (eps["until"] > day)].waterbody.nunique()

    days = {d: active(d) for d in filings.day.unique()}
    filings["waterbodies_under_advisory"] = filings.day.map(days)
    filings["max_gauge_rain_in"] = [
        round(daily.loc[d - DAY:d].sum().max(), 2) for d in filings.day]
    filings[["start_dt", "reason", "duration", "waterbodies_under_advisory",
             "max_gauge_rain_in"]].to_csv(
        ROOT / "analysis/cso_filings_vs_model.csv", index=False)

    hit = sum(n > 0 for n in days.values())
    print(f"{len(filings)} filings on {len(days)} days, {filings.day.min():%b %Y} "
          f"to {filings.day.max():%b %Y}")
    hit_today = sum(active(d, today) > 0 for d in days)
    print(f"   With today's rules: {hit_today} of {len(days)}")
    print(f"1. {hit} of {len(days)} filing days ({100 * hit / len(days):.0f}%) had a "
          "modeled advisory")
    print(filings[filings.waterbodies_under_advisory == 0][
        ["day", "reason", "max_gauge_rain_in"]].to_string(index=False))

    span = pd.date_range(filings.day.min(), filings.day.max())
    starts = eps.groupby(eps.start.dt.normalize()).waterbody.nunique()
    big = [d for d in span if starts.get(d, 0) >= BIG]
    filed = [d for d in big if d in days or d + DAY in days]
    print(f"2. {len(filed)} of {len(big)} big storm days "
          f"({100 * len(filed) / len(big):.0f}%) had a filing that day or the next")
    by_year = pd.DataFrame({"year": [d.year for d in big],
                            "filed": [d in filed for d in big]})
    print(by_year.groupby("year").filed.agg(["size", "sum"]).to_string())


if __name__ == "__main__":
    main()
