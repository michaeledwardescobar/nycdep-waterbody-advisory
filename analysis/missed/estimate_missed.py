"""
estimate_missed.py — estimate the advisories and overflow that a dead rain gauge
hid from DEP. Kept apart from the main history, which leaves these periods blank.

Several times since 2021 a gauge read almost nothing for weeks while the other
gauges caught inches of rain. When DEP flagged a gauge as faulty it used another
one, and the main history follows it. These are the periods it did not flag: its
notices kept showing about 0 inches, and the waterbodies on that gauge dropped off
its lists.

The estimate gives each waterbody a working gauge for the outage, then applies the
rules DEP was using then (see recover_2019_rules.py and cso_volume_history.py).

  Stand-ins: the gauge DEP itself used for that waterbody at other times, or
  else the closest one to it (see STAND_IN and BACKUP below).

  How far off could it be? The same swap is tried on every stretch of the same
  length when the real gauge was working. The low and high figures correct the
  estimate by the 10th and 90th percentile of that error.

  Check: on mornings DEP sent a notice, how often would each waterbody have been
  listed, and how often was it?

Waterbodies DEP never listed under the older rules get an overflow volume, if DEP
has a formula for them, but no advisories. Overflow volumes use the older
coefficients (volume_then_mg), which can only be checked against DEP's yearly reports (see ../outfalls/);
today's coefficients (volume_today_mg) are given beside them.

Usage:  python analysis/missed/estimate_missed.py     (run by hand; past dates only)
Writes: analysis/missed/missed_summary.csv      one row per waterbody and gauge
        analysis/missed/missed_advisories.csv   each estimated advisory
        analysis/missed/missed_overflow.csv     each storm with an estimated volume
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import cso_volume_history as volume_history          # noqa: E402
import estimate_cso_volume as cso                    # noqa: E402
import reconstruct_all as ra                         # noqa: E402
import recover_2019_rules as rules                   # noqa: E402

# (gauge, first and last hour it was out). Found by qc() in reconstruct_all.py.
OUTAGES = [("CI", "2021-04-10 09:00", "2022-03-29 10:00"),
           ("NR", "2021-01-08 17:00", "2021-04-25 12:00"),
           ("NR", "2021-05-10 00:00", "2022-01-16 22:00"),
           ("OH", "2021-08-23 09:00", "2021-10-01 22:00"),
           ("PR", "2022-02-22 01:00", "2022-05-03 09:00"),
           ("NC", "2022-10-28 17:00", "2022-11-30 11:00"),
           ("RK", "2023-02-08 21:00", "2023-04-01 08:00"),
           ("OB", "2023-02-22 17:00", "2023-04-06 03:00")]
# Waterbody: stand-in gauge. True where DEP itself used it at another time.
STAND_IN = {
    "Coney Island Creek": ("OH", True), "Paerdegat Basin": ("26", True),
    "Gravesend Bay": ("OH", False), "Mill Basin": ("26", False),
    "Sheepshead Bay": ("26", False),
    "Hudson River (Manhattan)": ("WI", False), "Hudson River (Bronx)": ("WI", False),
    "Upper New York Bay": ("RH", False),
    "Arthur Kill, Lower": ("OB", False), "Arthur Kill, Upper": ("OB", False),
    "Fresh Kills, Lower": ("OB", False), "Fresh Kills, Upper": ("OB", False),
    "Kill Van Kull": ("OH", False), "Newark Bay": ("OH", False),
    "Gerritsen Creek": ("CI", False), "Lower New York Bay": ("OB", False)}
BOWERY = ("BB", True)       # everything on Newtown Creek's gauge
# Owls Head was itself out from Aug 23 to Oct 1, 2021, which includes Hurricane Ida.
# 26th Ward covers for it: its rain is about as close a match for Coney Island's.
BACKUP = {"OH": "26"}


def under_advisory(series, rule):
    """[start, end) clock hours of every advisory at one gauge, older rules."""
    points, until = ra.replay(*ra.usable_rain(series), rule, old=True)
    return ra.episodes_from(points, until[:, 0]) + 1


def overlap(ep, a, b):
    return int((np.minimum(ep[:, 1], b) - np.maximum(ep[:, 0], a)).clip(0).sum())


def storm_volumes(series, coefficients):
    empty = pd.Series(False, index=series.index)
    s = volume_history.storms(series, empty)
    return volume_history.volumes({"g": s}, "g", coefficients)


def error_range(own, other, measure, length):
    """10th and 90th percentile of (stand-in / real gauge) over stretches of the same
    length, stepping 30 days, when both gauges worked nearly all the time."""
    both = own.notna() & other.notna()
    ratios, start = [], ra.RULES_FROM
    a_own, a_other = measure(own.where(both)), measure(other.where(both))
    while start + length <= own.index.max():
        if both[start:start + length].mean() > 0.95:
            x, y = a_own(start, start + length), a_other(start, start + length)
            if x > 0:
                ratios.append(y / x)
        start += pd.Timedelta(days=30)
    if len(ratios) < 8:
        return np.nan, np.nan, np.nan, len(ratios)
    return (*np.percentile(ratios, [10, 50, 90]), len(ratios))


def bound(value, ratio, digits=0):
    return round(value / ratio, digits) if pd.notna(ratio) and ratio > 0 else None


def main():
    panel, _ = ra.load_clean()
    raw = ra.load_panel()
    # For the accuracy test: each gauge's own readings only, no stand-ins.
    working = ra.qc(ra.load_panel())
    for g, _, x, y in ra.STAND_IN:
        working.loc[x:y, g] = np.nan
    old = ra.load_old_rules().set_index("waterbody", drop=False)
    then = pd.read_csv(HERE.parent / "cso_params_2019_vs_2026.csv").set_index("waterbody")
    today = cso.load_rules().set_index("waterbody")
    notices = rules_notices()
    hour = lambda t: int((pd.Timestamp(t) - ra.EPOCH) // ra.HOUR)

    summary, advisories, storms = [], [], []
    for gauge, first, last in OUTAGES:
        first, last = pd.Timestamp(first), pd.Timestamp(last)
        length, a, b = last - first, hour(first), hour(last) + 1
        for name in old.index[old.sensor_id == gauge]:
            other, dep_used = STAND_IN.get(name, BOWERY)
            if other == gauge:
                continue
            filled = panel[gauge].copy()
            rain = panel.loc[first:last, other]
            if other in BACKUP:
                rain = rain.fillna(panel.loc[first:last, BACKUP[other]])
            assert rain.notna().all(), f"{other} has gaps while {gauge} was out"
            filled[first:last] = rain
            row = dict(waterbody=name, gauge_out=gauge, first=first, last=last,
                       stand_in=other, dep_used_it=dep_used,
                       rain_shown_in=round(raw.loc[first:last, gauge].sum(), 2),
                       rain_stand_in_in=round(rain.sum(), 1))
            rule = old.loc[[name]]
            if pd.notna(rule.wq_coeff_a.iloc[0]):
                ep = under_advisory(filled, rule)
                shown = under_advisory(raw[gauge].where(raw.index >= first, panel[gauge])
                                       .loc[:last], rule)
                ep = ep[(ep[:, 1] > a) & (ep[:, 0] < b)]
                hours = overlap(ep, a, b)
                measure = lambda s: (lambda e: lambda x, y: overlap(e, hour(x), hour(y)))(
                    under_advisory(s, rule))
                lo, mid, hi, n = error_range(working[gauge], working[other],
                                              measure, length)
                days = {d for s, e in ep for d in range(max(s, a) // 24, (min(e, b) - 1) // 24 + 1)}
                row.update(advisories=len(ep), hours=hours - overlap(shown, a, b),
                           hours_low=bound(hours, hi), hours_high=bound(hours, lo),
                           days=len(days), pct_time=round(100 * hours / (b - a), 1),
                           test_periods=n, test_median_ratio=round(mid, 2))
                row.update(compare_notices(notices, name, gauge, filled, raw[gauge], rule,
                                           first, last))
                advisories.append(pd.DataFrame(dict(
                    waterbody=name, gauge_out=gauge, stand_in=other,
                    start=ra.EPOCH + ep[:, 0] * ra.HOUR, until=ra.EPOCH + ep[:, 1] * ra.HOUR,
                    dur_hr=ep[:, 1] - ep[:, 0])))
            if name in today.index:
                for label, coefficients in (
                        ("then", [then.loc[name, f"{k}_2019"] for k in "ABCDEF"]),
                        ("today", list(today.loc[name, list("abcdef")]))):
                    s = storm_volumes(filled, coefficients)
                    s = s[(s.start >= first) & (s.start <= last)]
                    row[f"volume_{label}_mg"] = round(s.volume_mg.sum(), 1)
                    if label == "then":
                        measure = lambda q: (lambda v: lambda x, y: v[
                            (v.start >= x) & (v.start <= y)].volume_mg.sum())(
                            storm_volumes(q, coefficients))
                        lo, _, hi, _ = error_range(working[gauge], working[other],
                                              measure, length)
                        row.update(volume_then_low=bound(s.volume_mg.sum(), hi, 1),
                                   volume_then_high=bound(s.volume_mg.sum(), lo, 1))
                        storms.append(s.assign(waterbody=name, gauge_out=gauge, stand_in=other)[
                            ["waterbody", "gauge_out", "stand_in", "start", "end", "depth",
                             "hours", "volume_mg"]].rename(
                            columns=dict(depth="rain_in", volume_mg="volume_then_mg")))
            summary.append(row)
    summary = pd.DataFrame(summary)
    summary.to_csv(HERE / "missed_summary.csv", index=False)
    pd.concat(advisories).to_csv(HERE / "missed_advisories.csv", index=False)
    pd.concat(storms).to_csv(HERE / "missed_overflow.csv", index=False)
    pd.set_option("display.width", 250, "display.max_columns", 40)
    print(summary.drop(columns=["first", "last"]).to_string())


def rules_notices():
    return pd.read_csv(ra.ROOT / "data/notify_nyc/advisory_notices.csv",
                       parse_dates=["sent", "as_of", "until", "stated_rain_end"],
                       dtype={"gauge": str}).fillna({"gauge": "", "faulty": "", "through": ""})


def compare_notices(notices, name, gauge, filled, dead, rule, first, last):
    """Mornings the waterbody should have been listed, and how many it was."""
    n = notices[(notices.sent >= first + pd.Timedelta(days=2)) & (notices.sent <= last)]
    rain = {}
    for g, s in ((gauge, filled),):
        r = s[s > 0]
        rain[g] = (np.asarray(ra.to_hours(r.index)), r.to_numpy())
    seen = rules.observations(n.assign(gauge=""), name, gauge, rain) if len(n) else []
    a, b = rule.wq_coeff_a.iloc[0], rule.wq_coeff_b.iloc[0]
    due = [o for o in seen if rules.expected(o, a, b)[1]]
    return dict(notices_checked=len(seen), should_be_listed=len(due),
                were_listed=sum(o["posted"] is not None for o in due))


if __name__ == "__main__":
    main()
