"""
estimate_cso_volume.py — DEP's combined sewer overflow (CSO) volume formula,
decoded Dec 27, 2026, and a check of it against every volume DEP has served.

    volume = a + b*D + c*T + d*D^2 + e*T^2 + f*D*T

  D  storm depth so far, inches, at the waterbody's ONE assigned DEP gauge,
     rounded to a hundredth of an inch
  T  storm duration so far, hours: first rainy hour through last, inclusive
  a..f  the six coefficients DEP publishes for each waterbody, in that order

  Storm: rainy hours no more than 4 hours apart (DEP's rainEventGap for CSO).
  Listed when: depth >= 0.1 in, wettest hour >= 0.05 in, volume > 0, and it
  rained in the last 6 hours. "Duration" is just 6 minus hours since rain.
  DEP also publishes a 0.5 volume threshold, but does not appear to apply it.
  DEP doesn't state the volume's unit in this feed.

How it was found: waterbodies sharing a gauge give several equations in the
same two unknowns. Solving them backwards showed one pair of values explains
every waterbody on a gauge, which rules out airport gauges or a mix of gauges.
Earlier versions of this script assumed the second input was peak intensity
and read the coefficients in the order D, D^2, peak, peak^2 (R2 about 0.85).

Why the rounding: a gauge counts rain in 0.01 in steps, and DEP's feed often
splits one step across two hours (0.122775 + 0.137225 = 0.26). Now and then a
storm keeps one part of a step without the other, leaving a stray 0.002775 in
the total. DEP drops it. With rounding, every volume logged since July 2026
matches to four decimals; without it, 52 of 2,240 were slightly off.

Usage:  python analysis/estimate_cso_volume.py
Writes: analysis/cso_estimator_log.csv — one row APPENDED per run, so a change
in DEP's formula would show up as a falling match rate.
"""
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from reconstruct_all import load_panel

ROOT = Path(__file__).resolve().parent.parent
GAP_HR = 4             # storm gap for the CSO advisory type
ACTIVE_HR = 6          # listed for this long after the last rainy hour
MIN_DEPTH, MIN_PEAK = 0.1, 0.05
TOL = 1e-4             # DEP serves 32-bit floats: 0.05 can arrive as 0.0499999
LOG = ROOT / "analysis" / "cso_estimator_log.csv"
LOG_COLS = ["run_time_utc", "n_observations", "n_waterbodies", "r2",
            "matched_pct", "listing_matched_pct"]


def load_rules():
    """Gauge and six CSO coefficients for each waterbody that has them."""
    rows = []
    for wb in json.loads((ROOT / "data/model_config/latest.json").read_text()):
        cso = next(a for a in wb["advisoryTypes"] if a["shortName"] == "CSO")
        if any(cso["coefficients"]):
            rows.append((wb["name"], wb["gauge"], *cso["coefficients"]))
    return pd.DataFrame(rows, columns=["waterbody", "gauge", *"abcdef"])


def storm_so_far(gauge, at):
    """Depth, duration, wettest hour and hours since rain, as of `at`."""
    recent = gauge.loc[at - pd.Timedelta(days=20):at]
    rain = recent[recent > 0]
    if rain.empty:
        return 0.0, 0.0, 0.0, 999.0
    new = rain.index.to_series().diff() > pd.Timedelta(hours=GAP_HR)
    storm = rain[new.cumsum() == new.sum()]
    hour = pd.Timedelta(hours=1)
    return (round(storm.sum(), 2), (storm.index[-1] - storm.index[0]) / hour + 1,
            storm.max(), (at - storm.index[-1]) / hour)


def volume(o):
    """Works on one row or a whole table with columns a..f, depth, hours."""
    D, T = o["depth"], o["hours"]
    return (o["a"] + o["b"] * D + o["c"] * T
            + o["d"] * D**2 + o["e"] * T**2 + o["f"] * D * T)


def load_observations(panel):
    logs = sorted((ROOT / "data").glob("advisory_log_*.csv"))
    adv = pd.concat(pd.read_csv(f) for f in logs)
    cso = adv[adv.advisory_type == "CSO"].copy()
    cso["at"] = pd.to_datetime(cso.occurred_on)
    cso = cso.drop_duplicates(subset=["waterbody", "at"])
    # Polls can run ahead of the once-a-day rain record. Scoring those would
    # compare a real volume with a storm that still looks dry.
    ahead = cso["at"] > panel.index.max()
    print(f"Skipping {ahead.sum()} rows newer than the rain record "
          f"(ends {panel.index.max()})")
    obs = cso[~ahead].merge(load_rules(), on="waterbody")
    keys = list(zip(obs.gauge, obs["at"]))
    storms = {k: storm_so_far(panel[k[0]], k[1]) for k in set(keys)}
    obs[["depth", "hours", "peak", "since"]] = [storms[k] for k in keys]
    return obs


def main():
    panel = load_panel()
    obs = load_observations(panel)
    obs["model"] = volume(obs)

    listed = ((obs.depth >= MIN_DEPTH - TOL) & (obs.peak >= MIN_PEAK - TOL)
              & (obs.model > 0) & (obs.since < ACTIVE_HR))
    listing_pct = 100 * (listed == (obs.volume > 0)).mean()

    real = obs[obs.volume > 0]
    err = (real.model - real.volume).abs()
    r2 = 1 - (err**2).sum() / ((real.volume - real.volume.mean())**2).sum()
    matched = 100 * (err < 0.001).mean()
    print(f"{len(real)} volumes at {real.waterbody.nunique()} waterbodies: "
          f"R2 = {r2:.5f}, {matched:.1f}% match DEP to within 0.001, "
          f"largest miss {err.max():.2f}")
    print(f"{len(obs)} rows: {listing_pct:.2f}% agree on whether DEP lists a volume")
    if matched < 98:
        print("::warning::Match rate has dropped; DEP may have changed the formula.")

    new = not LOG.exists()
    with LOG.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(LOG_COLS)
        w.writerow([datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    len(real), real.waterbody.nunique(), round(r2, 5),
                    round(matched, 1), round(listing_pct, 2)])


if __name__ == "__main__":
    main()
