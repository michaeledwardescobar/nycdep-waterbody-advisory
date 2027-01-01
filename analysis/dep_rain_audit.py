"""
dep_rain_audit.py — for each doubtful rain reading, did DEP use it or throw it out?

DEP never says. But its public notices give an end time for each waterbody, and a false
inch of rain moves that time. So each reading is tried both ways: if the posted times
only fit WITH it, DEP used it; if they only fit WITHOUT it, DEP threw it out. Since
July 2026 DEP's live site, which was logged, is used the same way.

Readings DEP threw out belong in data/model_config/dep_rain_decisions.csv, which is what
the recreation of DEP reads. This script is how that list was made and can be checked.

Usage:  python analysis/dep_rain_audit.py      (about a minute; by hand)
Writes: analysis/suspect_rain_vs_dep.csv
"""
import numpy as np
import pandas as pd

import recover_2019_rules as rules
import reconstruct_all as ra
from rain_check import false_rain

NEAR = pd.Timedelta(days=4)       # readings this close are judged together


def suspects(raw):
    """False rain, plus the impossible hours that the screening step replaces."""
    found = {(r.hour, r.gauge): r.kind for r in false_rain(raw).itertuples()}
    screened = ra.qc(raw.copy())
    for g in raw:
        for t in raw.index[(raw[g] != screened[g]) & screened[g].notna()]:
            found.setdefault((t, g), "impossible")
    s = pd.DataFrame([(g, t, raw.loc[t, g], kind) for (t, g), kind in found.items()],
                     columns=["gauge", "hour", "inches", "kind"]).sort_values(["gauge", "hour"])
    new = (s.gauge != s.gauge.shift()) | (s.hour - s.hour.shift() > NEAR)
    return s.assign(event=new.cumsum())


def from_notices(rain, notices, old, start, end):
    """Every notice from `start` to 16 days after `end`, next to the formula."""
    near = notices[(notices.sent >= start) & (notices.sent <= end + pd.Timedelta(days=16))]
    if near.empty:
        return None
    wet = {}
    for g in rain:
        r = rain[g][rain[g] > 0]
        wet[g] = (np.asarray(ra.to_hours(r.index)), r.to_numpy())
    out = []
    for w in old.dropna(subset=["wq_coeff_a"]).itertuples():
        seen = rules.observations(near, w.waterbody, w.sensor_id, wet)
        if seen:
            c = rules.compare(w.waterbody, seen, w.wq_coeff_a, w.wq_coeff_b)
            gap = (c.posted_end - c.formula_end).abs()
            c["fits"] = np.where(c.listed, gap < 0.5, ~c.formula_listed)
            out.append(c[["sent", "waterbody", "fits"]])
    return pd.concat(out).set_index(["sent", "waterbody"]).fits if out else None


def from_live_site(rain, live, now, start, end):
    """Every logged live value from `start` to 16 days after `end`."""
    near = live[(live["at"] >= start) & (live["at"] <= end + pd.Timedelta(days=16))]
    out = []
    for g, group in now.groupby("sensor_id"):
        points, until = ra.replay(*ra.usable_rain(rain[g]), group)
        for k, name in enumerate(group.waterbody):
            d = near[near.waterbody == name]
            at = np.asarray(ra.to_hours(pd.DatetimeIndex(d["at"])))
            left = until[np.searchsorted(points, at, "right") - 1, k] - at
            out.append(pd.Series(left.clip(0) == d.duration_hr.to_numpy(),
                                 index=pd.MultiIndex.from_arrays([d["at"], d.waterbody])))
    return pd.concat(out) if len(near) else None


def main():
    raw = ra.load_panel()
    notices = pd.read_csv(ra.ROOT / "data/notify_nyc/advisory_notices.csv",
                          parse_dates=["sent", "as_of", "until", "stated_rain_end"],
                          dtype={"gauge": str, "faulty": str})
    notices[["gauge", "faulty"]] = notices[["gauge", "faulty"]].fillna("")
    old, now = ra.load_old_rules(), ra.load_params()
    live = pd.concat(pd.read_csv(f) for f in
                     sorted((ra.ROOT / "data").glob("advisory_log_*.csv")))
    live = live[live.advisory_type == "WQ"]
    live = live.assign(at=pd.to_datetime(live.occurred_on))
    live = live[(live["at"] <= raw.index.max())].drop_duplicates(["at", "waterbody"])
    s = suspects(raw)
    # Impossible hours DEP threw out would hide everything near them, so they stay
    # out while other readings are tested.
    thrown = [(g, pd.Timestamp(h)) for g, h in ra.DROPPED]
    rows = []
    for _, e in s.groupby("event"):
        g, first, last = e.gauge.iloc[0], e.hour.min(), e.hour.max()
        is_live = first >= live["at"].min()
        fits = []
        for keep in (True, False):
            p = raw.copy()
            for a, t in thrown:
                if a != g or t not in set(e.hour):
                    p.loc[t, a] = 0.0
            if not keep:
                p.loc[e.hour, g] = 0.0
            p = ra.substitute(p)[0]
            fits.append(from_live_site(p, live, now, first, last) if is_live else
                        from_notices(p, notices, old, first, last))
        used = thrown_out = 0
        if fits[0] is not None:
            used = int((fits[0] & ~fits[1]).sum())
            thrown_out = int((fits[1] & ~fits[0]).sum())
        swapped = any(g == a and pd.Timestamp(x) <= first <= pd.Timestamp(y) + pd.Timedelta(days=1)
                      for a, _, x, y in ra.STAND_IN)
        verdict = ("used" if used > thrown_out else "thrown out" if thrown_out > used else
                   "not needed: another gauge was in use" if swapped else "can't tell")
        rows.append(dict(gauge=g, first=first, last=last, hours=len(e),
                         inches=round(e.inches.sum(), 2),
                         kind=" + ".join(sorted(set(e.kind))), dep=verdict,
                         fits_only_with_it=used, fits_only_without_it=thrown_out))
    t = pd.DataFrame(rows).sort_values(["first", "gauge"])
    t.to_csv(ra.ROOT / "analysis/suspect_rain_vs_dep.csv", index=False)
    print(t.groupby("dep").agg(events=("hours", "size"), hours=("hours", "sum"),
                               inches=("inches", "sum")).round(0).to_string())
    print(t[t.dep.isin(["thrown out"])].to_string())


if __name__ == "__main__":
    main()
