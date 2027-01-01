"""
reconstruct_all.py — Reconstruct WQ advisory histories for ALL waterbodies
from DEP gauge records + DEP model parameters. Generalizes the Newtown
Creek method:

  Rain. Two versions are used here, one for each history below:
    - DEP's rules at the time run on the rain AS DEP USED IT (load_as_dep_used): the
      raw readings, plus only the changes DEP made itself. Those are listed in
      data/model_config/dep_rain_decisions.csv. Bad readings DEP used stay in.
    - Today's rules run on a lightly screened version (load_clean), described next.
  This project's own best estimate of the rain is separate: see clean_rain.py.

  Screening for today's rules (per gauge, checked against the other 13):
    - impossible hours: above 3.2 in while no other gauge reads even 0.2 in
      -> replaced with the others' median, as are readings above 0.5 in within
      three days of one while every other gauge is dry
    - dead windows: 30-day sum ~0 while others catch > 2 in -> masked

  Stand-in gauges: when DEP judged a gauge faulty it used another one. Both versions
  do the same. In other dead windows DEP read the gauge as zero and posted nothing.
  Percentages leave those weeks out instead of counting them as dry.

  DEP's rules, replayed hour by hour with only the rain known at that hour:
    - Rain: DEP looks back 7 days (168 hours) and no further.
    - Storm: rainy hours no more than 6 hours apart.
    - Trigger: the storm's total, rounded to 0.01 in, has reached the
      waterbody's threshold AND its wettest hour is above 0.05 in.
    - End: last rainy hour + ceil(a * depth^b) hours. More rain moves it.
  The older rules (May 2019 to June 2026) differ in four ways:
    - every waterbody triggers at 0.05 in, if a * depth^b is at least half an hour
    - fractions of an hour are dropped, not rounded up
    - before September 2020 there was no wettest-hour requirement
    - a and b, and some gauges, are different
  So an advisory starts when the storm crosses the threshold, as on DEP's
  dashboard, not at the storm's first raindrop.

  These rules match every remaining-hours value DEP has served since July
  2026. Each run repeats that check and prints the result (see check_live).

  Times: DEP labels an hour by its start, but knows its rain only when the
  hour ends, so starts and ends here are one hour after DEP's labels.
  TOL absorbs 32-bit float noise (0.04 can arrive as 0.0400000028).
  Percentages use each gauge's reliable hours only.

Two histories are written:
  - today's rules applied to every year since 2018, for comparing years
  - DEP's rules at the time: the older rules recovered from its notices (see
    recover_2019_rules.py), then today's from RULES_CHANGED on. The older trigger,
    rounding and gauges were still in use on June 26, 2026, but a and b had
    changed by then, some time after the last public notice (Sep 10, 2025).

Usage:  python analysis/reconstruct_all.py
Writes: analysis/waterbody_summary.csv, analysis/all_waterbody_episodes.csv
        and the same two files ending in _at_the_time.csv
"""
import json

import numpy as np
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAIN_DIR = ROOT / "data" / "rain_history"
GAP = 6               # hours
LOOKBACK = 168        # hours
# What DEP changed in its own readings: gauges it swapped and readings it threw out, as
# far as its notices show. Everything else, good or bad, it used as recorded.
DECISIONS = pd.read_csv(ROOT / "data/model_config/dep_rain_decisions.csv",
                        dtype={"gauge": str, "dep_used": str})
# (gauge, the one DEP used instead, from, to)
STAND_IN = [(d.gauge, d.dep_used, d.start, d.end) for d in DECISIONS.itertuples()
            if d.dep_used != "nothing"]
DROPPED = [(d.gauge, d.start) for d in DECISIONS.itertuples() if d.dep_used == "nothing"]
GUESSED = {"NR"}      # North River's replacement was never named
PEAK_FROM = pd.Timestamp("2020-09-01")       # wettest-hour requirement begins
RULES_FROM = pd.Timestamp("2019-05-03")      # first notice under the 2019 rules
RULES_CHANGED = pd.Timestamp("2026-06-26")   # DEP's new system goes live
MIN_PEAK = 0.05       # inches; the wettest hour must be above this
TOL = 1e-4
EPOCH = pd.Timestamp("2018-01-01")
HOUR = pd.Timedelta(hours=1)


def load_params():
    """DEP's current WQ rule for each waterbody, kept current by scrape.py."""
    rows = []
    for w in json.loads((ROOT / "data/model_config/latest.json").read_text()):
        wq = next(a for a in w["advisoryTypes"] if a["shortName"] == "WQ")
        a, b = wq["coefficients"][:2]
        rows.append(dict(waterbody=w["name"], sensor_id=w["gauge"],
                         wq_threshold_in=wq["rainfallThreshold"],
                         wq_coeff_a=a, wq_coeff_b=b))
    return pd.DataFrame(rows).dropna()


def load_panel():
    series = {}
    for f in sorted(RAIN_DIR.glob("*.csv")):
        s = pd.read_csv(f, parse_dates=["occurred_on"]).set_index(
            "occurred_on")["precip_in"].sort_index()
        series[f.stem] = s[~s.index.duplicated()]
    return pd.DataFrame(series)


def qc(panel):
    # Every gauge is compared with the others' ORIGINAL readings. Comparing
    # against already-cleaned neighbours would make the result depend on which
    # file happened to be read first (fixed Dec 2026).
    raw = panel.copy()
    for g in panel.columns:
        rest = raw.drop(columns=g)
        others = rest.median(axis=1)
        bad = (raw[g] > 3.2) & (rest.max(axis=1) < 0.2)
        # Smaller false readings come within days of the impossible ones.
        near = bad.rolling(72, center=True, min_periods=1).max().astype(bool)
        bad |= near & (raw[g] > 0.5) & (rest.max(axis=1) < 0.02)
        panel.loc[bad, g] = others[bad]
        own30 = panel[g].rolling("30D").sum()
        oth30 = others.rolling("30D").sum()
        dead = (own30 < 0.1) & (oth30 > 2.0)
        dead = dead[::-1].rolling("30D", min_periods=1).max()[::-1].astype(bool)
        panel.loc[dead, g] = np.nan
    return panel


def substitute(panel):
    """Swap in the gauges DEP used while others were faulty (see STAND_IN).
    Returns the readings and a table marking which hours were swapped."""
    filled = pd.DataFrame(False, index=panel.index, columns=panel.columns)
    out = panel.copy()
    for gauge, other, start, end in STAND_IN:
        filled.loc[start:end, gauge] = panel.loc[start:end, other].notna()
        out.loc[start:end, gauge] = panel.loc[start:end, other]
    return out, filled


def load_clean():
    """Quality-checked readings with DEP's stand-in gauges, plus which hours
    were filled. Everything that reports history should start from this."""
    return substitute(qc(load_panel()))


def load_as_dep_used():
    """The rain DEP's advisories were based on: raw readings plus DEP's own changes.
    Also returns which hours came from another gauge, and which hours a gauge was
    dead without DEP noticing (read as zero, as DEP did)."""
    raw = load_panel()
    for gauge, hour in DROPPED:
        raw.loc[hour, gauge] = 0.0
    rain, filled = substitute(raw)
    dead = substitute(qc(raw.copy()))[0].isna()
    return rain, filled, dead


def to_hours(times):
    return ((times - EPOCH) / HOUR).astype(int)


def usable_rain(s):
    """Rainy hours of one gauge as (hour numbers, inches), leaving out storms
    within GAP hours of a masked period, whose totals can't be trusted."""
    rain = s[s > 0]
    t, inches = np.asarray(to_hours(rain.index)), rain.to_numpy()
    masked = np.asarray(to_hours(s.index[s.isna()]))
    if len(masked) and len(t):
        storm = np.r_[0, np.cumsum(np.diff(t) > GAP)]
        keep = np.ones(len(t), bool)
        for k in range(storm[-1] + 1):
            hours = t[storm == k]
            lo = np.searchsorted(masked, hours[0] - GAP)
            hi = np.searchsorted(masked, hours[-1] + GAP, "right")
            if hi > lo:
                keep[storm == k] = False
        t, inches = t[keep], inches[keep]
    return t, inches


def replay(t, inches, rules, old=False):
    """DEP's answer at every hour its 7-day window changes.

    Returns (points, until): from hour points[i] up to points[i + 1], DEP shows
    waterbody w under advisory until hour until[i, w] (-1 for no advisory).
    With old=True, uses the older logic. An advisory lasts at least one hour there:
    DEP listed those under an hour too, with an end time equal to the current hour.
    """
    peak_from = (PEAK_FROM - EPOCH) // HOUR
    a, b = rules.wq_coeff_a.to_numpy(), rules.wq_coeff_b.to_numpy()
    threshold = rules.wq_threshold_in.to_numpy()
    points = np.unique(np.r_[t, t + LOOKBACK])
    until = np.full((len(points), len(rules)), -1)
    first = np.searchsorted(t, points - LOOKBACK, "right")
    last = np.searchsorted(t, points, "right")
    for i, (lo, hi) in enumerate(zip(first, last)):
        if lo == hi:
            continue
        hours, rain = t[lo:hi], inches[lo:hi]
        begins = np.r_[0, np.flatnonzero(np.diff(hours) > GAP) + 1]
        ends = hours[np.r_[begins[1:] - 1, len(hours) - 1]]
        depth = np.round(np.add.reduceat(rain, begins), 2)
        wet_enough = np.maximum.reduceat(rain, begins) > MIN_PEAK + TOL
        for depth_k, end_k, ok in zip(depth, ends, wet_enough):
            if old and (ok or points[i] < peak_from):
                length = a * depth_k ** b
                on = (depth_k >= threshold - TOL) & (length >= 0.5)
                expires = end_k + np.maximum(np.floor(length + 1e-9), 1).astype(int)
                until[i] = np.where(on, np.maximum(until[i], expires), until[i])
            elif ok and not old:
                on = depth_k >= threshold - TOL
                expires = end_k + np.ceil(a * depth_k ** b).astype(int)
                until[i] = np.where(on, np.maximum(until[i], expires), until[i])
    return points, until


def episodes_from(points, until_w):
    """Unbroken stretches under advisory, as [start, end) in hour numbers."""
    runs = []
    nexts = np.r_[points[1:], np.iinfo(np.int64).max]
    for start, nxt, end in zip(points, nexts, until_w):
        if end <= start:
            continue
        stop = min(end, nxt)
        if runs and runs[-1][1] == start:
            runs[-1][1] = stop
        else:
            runs.append([start, stop])
    return np.array(runs, dtype=np.int64).reshape(-1, 2)


def check_live(replays, panel):
    """Compare the replay with every complete list DEP has served."""
    logs = sorted((ROOT / "data").glob("advisory_log_*.csv"))
    adv = pd.concat(pd.read_csv(f) for f in logs)
    adv = adv[adv.advisory_type == "WQ"]
    rows = adv.groupby("poll_time_utc").waterbody.transform("size")
    adv = adv[rows == len(replays)].copy()
    adv["at"] = pd.to_datetime(adv.occurred_on)
    adv = adv[adv["at"] <= panel.index.max()]       # polls can outrun the rain record
    match = total = 0
    for name, dep in adv.groupby("waterbody"):
        gauge, points, until_w = replays[name]
        dep = dep[panel[gauge].reindex(dep["at"]).notna().to_numpy()]
        at = np.asarray(to_hours(pd.DatetimeIndex(dep["at"])))
        i = np.searchsorted(points, at, "right") - 1
        ours = np.maximum(0, until_w[i] - at)
        match += (ours == dep.duration_hr.to_numpy()).sum()
        total += len(dep)
    print(f"Check against DEP's live advisories: {match} of {total} match "
          f"({100 * match / max(total, 1):.2f}%)")
    if match < 0.99 * total:
        print("::warning::The reconstruction no longer matches DEP's live "
              "advisories; DEP may have changed its rules.")


def load_old_rules():
    """The 2019 to 2025 rules, for the waterbodies where they could be recovered.
    trigger_in is the smallest storm that brings an advisory of half an hour."""
    r = pd.read_csv(ROOT / "data/model_config/rules_2019_2025.csv", dtype={"gauge": str})
    return r.rename(columns=dict(threshold_in="wq_threshold_in", coeff_a="wq_coeff_a",
                                 coeff_b="wq_coeff_b", gauge="sensor_id"))


def at_the_time(wb, current, data_end):
    """History under the rules and rain DEP was using at the time, since RULES_FROM."""
    panel, _, dead = load_as_dep_used()
    begin, change = ((t - EPOCH) // HOUR for t in (RULES_FROM, RULES_CHANGED))
    old = load_old_rules()
    now = wb.set_index("waterbody").sensor_id
    rows, episodes = [], []
    for gauge, rules in old.groupby("sensor_id"):
        known = rules.dropna(subset=["wq_coeff_a"])
        points, until = replay(*usable_rain(panel[gauge]), known, old=True)
        good_before = (~dead[gauge][RULES_FROM:RULES_CHANGED - HOUR]).sum()
        for w in rules.itertuples():
            row = dict(waterbody=w.waterbody, gauge_then=gauge, gauge_now=now[w.waterbody],
                       threshold_then_in=w.trigger_in, listed=w.listed,
                       checkable=w.checkable)
            after = current[w.waterbody]
            after = after[after[:, 1] > change]
            after[:, 0] = after[:, 0].clip(change)
            before = np.empty((0, 2), np.int64)
            if w.waterbody in set(known.waterbody):
                k = list(known.waterbody).index(w.waterbody)
                before = episodes_from(points, until[:, k]) + 1
                before = before[(before[:, 1] > begin) & (before[:, 0] < change)]
                before = before.clip(begin, change)
                if len(before) and len(after) and before[-1, 1] == after[0, 0]:
                    after[0, 0], before = before[-1, 0], before[:-1]
                ep = np.r_[before, after]
                hours = good_before + (~dead[now[w.waterbody]][RULES_CHANGED:]).sum()
                passed = (ep[:, 1].clip(max=data_end) - ep[:, 0]).clip(0).sum()
                row.update(episodes_per_yr=round(len(ep) / hours * 8766, 1),
                           pct_time=round(100 * passed / hours, 1),
                           median_dur_hr=round(np.median(ep[:, 1] - ep[:, 0])))
            rows.append(row)
            for ep, name in ((before, "2019"), (after, "2026")):
                episodes.append(pd.DataFrame(dict(
                    waterbody=w.waterbody, start=EPOCH + ep[:, 0] * HOUR,
                    until=EPOCH + ep[:, 1] * HOUR,
                    dur_hr=(ep[:, 1] - ep[:, 0]).astype(float), rules=name)))
    return (pd.DataFrame(rows).sort_values(["pct_time", "waterbody"],
                                           ascending=[False, True]),
            pd.concat(episodes).sort_values(["waterbody", "start"]))


def main():
    wb = load_params()
    panel, _ = load_clean()
    data_end = to_hours(panel.index[-1:])[0] + 1

    rows, episodes, replays, current = [], [], {}, {}
    for gauge, rules in wb.groupby("sensor_id"):
        points, until = replay(*usable_rain(panel[gauge]), rules)
        reliable = panel[gauge].notna().sum()
        yrs = reliable / 8766
        for k, w in enumerate(rules.itertuples()):
            replays[w.waterbody] = (gauge, points, until[:, k])
            # +1: from DEP's hour labels to clock time.
            ep = episodes_from(points, until[:, k]) + 1
            ep = ep[ep[:, 0] <= data_end]
            current[w.waterbody] = ep.copy()
            dur = ep[:, 1] - ep[:, 0]
            # The latest advisory may run past the data; count only what has passed.
            passed = (np.minimum(ep[:, 1], data_end) - ep[:, 0]).clip(0).sum()
            episodes.append(pd.DataFrame(dict(
                waterbody=w.waterbody, start=EPOCH + ep[:, 0] * HOUR,
                until=EPOCH + ep[:, 1] * HOUR, dur_hr=dur.astype(float))))
            rows.append(dict(
                waterbody=w.waterbody, gauge=gauge, threshold_in=w.wq_threshold_in,
                episodes_per_yr=round(len(ep) / yrs, 1),
                adv_hours_per_yr=round(passed / yrs),
                pct_time=round(100 * passed / reliable, 1),
                median_dur_hr=round(np.median(dur)) if len(ep) else 0))

    out = ROOT / "analysis"
    pd.DataFrame(rows).sort_values(
        ["pct_time", "waterbody"], ascending=[False, True]).to_csv(
        out / "waterbody_summary.csv", index=False)
    pd.concat(episodes).sort_values(["waterbody", "start"]).to_csv(
        out / "all_waterbody_episodes.csv", index=False)
    summary, eps = at_the_time(wb, current, data_end)
    summary.to_csv(out / "waterbody_summary_at_the_time.csv", index=False)
    eps.to_csv(out / "all_waterbody_episodes_at_the_time.csv", index=False)
    print("Wrote both histories")
    check_live(replays, panel)


if __name__ == "__main__":
    main()
