"""
recover_2019_rules.py — work out the advisory rules DEP used from May 2019 to
September 2025, from the notices it sent at the time.

DEP never published those rules, but its Notify NYC messages list each
waterbody under advisory and when the advisory would end. DEP's own gauge
records give the rain behind each one. Fitting one to the other recovers, for
each waterbody:

    hours after the last rain = ceil(a * inches^b)     once a threshold is met

  - Storms: rainy hours no more than 6 hours apart, as today. All 393 storms
    described in the notices match the gauge records exactly on this basis.
  - Gauges: `Prim_RainG` in DEP's old settings table (see analysis/README.md).
    Every notice that names a gauge agrees with it, unless DEP had flagged
    that gauge as faulty.
  - a, b: the pair that matches the most listed end times to the hour.
  - threshold: the value that best separates listed from unlisted waterbodies.
    Lists are alphabetical and long messages are cut off, so a waterbody only
    counts as unlisted if a later name appears or the list is complete.

Limits
  - End times posted May 24 to Dec 3, 2019 and May 1 to Aug 23, 2022 run one
    hour later than at other times, for every waterbody. That hour is removed.
  - Waterbodies with fewer than MIN_LISTED listings are left blank.
  - The public archive stops on Sep 10, 2025. By June 26, 2026 DEP was already
    using today's a and b, so the change came somewhere in between.
  - Before May 2019 DEP used a simpler scheme in 12-hour blocks for about 16
    waterbodies. It isn't recovered here.

Usage:  python analysis/recover_2019_rules.py            (needs internet, 1 min)
Writes: data/notify_nyc/advisory_notices.csv   one row per waterbody listed
        data/model_config/rules_2019_2025.csv  the recovered rules
"""
import json
import re
import urllib.parse
import urllib.request

import numpy as np
import pandas as pd

import reconstruct_all as ra

ROOT = ra.ROOT
API = "https://data.cityofnewyork.us/resource/8vv7-7wx3.json"
FIRST = "2019-05-03"
MIN_LISTED = 7
LATE_HOUR = [("2019-05-24", "2019-12-04"), ("2022-05-01", "2022-08-24")]
CODES = {g: c for c, g in {
    "26": "26th Ward", "BB": "Bowery Bay", "CI": "Coney Island", "HP": "Hunts Point",
    "JA": "Jamaica", "NC": "Newtown Creek", "NR": "North River", "OB": "Oakwood Beach",
    "OH": "Owls Head", "PR": "Port Richmond", "RH": "Red Hook", "RK": "Rockaway",
    "TI": "Tallman Island", "WI": "Wards Island"}.items()}
WHEN = re.compile(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\s*(?:at|by|@|,|-)?\s*"
                  r"(\d{1,2})(?::(\d{2}))?(?::\d{2})?\s*([AaPp])\.?\s*[Mm]")
AS_OF = re.compile(r"as of (\d{1,2}[/-]\d{1,2}[/-]\d{2,4}),? (?:at )?"
                   r"(\d{1,2}:\d{2})\s*([AP]M)", re.I)
order = lambda name: re.sub("[(),]", "", name.lower())


def old_gauges():
    table = json.loads((ROOT / "analysis/arcgis_cso_advisory_layer_20260719.json").read_text())
    return {f["attributes"]["Waterbod_1"].strip(): CODES[f["attributes"]["Prim_RainG"]]
            for f in table["features"]}


def download():
    where = (f"date_and_time>='{FIRST}' and (upper(notification_title) like '%CSO%' "
             "or upper(notification_title) like '%WATERBOD%')")
    query = urllib.parse.urlencode({"$where": where, "$order": "date_and_time",
                                    "$limit": 5000})
    with urllib.request.urlopen(f"{API}?{query}", timeout=120) as r:
        return json.load(r)


def to_time(m, sent):
    mo, d, y, h, mi, ap = m.groups()
    y = int(y) if y else sent.year
    y += 2000 if y < 100 else 0
    try:
        t = pd.Timestamp(y, int(mo), int(d), int(h) % 12 + 12 * (ap.lower() == "p"),
                         int(mi or 0))
    except ValueError:
        return None
    return t.replace(year=y + 1) if not m.group(3) and (sent - t).days > 180 else t


def parse(messages, names):
    """One row per waterbody listed; `through` is how far the list can be trusted."""
    finders = {n: re.compile(r"(?<![A-Za-z])" + r"[\s,()]*".join(
        re.findall(r"[A-Za-z]+", n)) + r"(?![A-Za-z])\)?", re.I) for n in names}
    rows = []
    for text, sent in sorted({(re.sub(r"\s+", " ", m.get("email_body") or ""),
                               m["date_and_time"]) for m in messages}, key=lambda x: x[1]):
        sent = pd.Timestamp(sent)
        m = AS_OF.search(text)
        as_of = pd.to_datetime(" ".join(m.groups()), errors="coerce") if m else pd.NaT
        if pd.isna(as_of) or abs(as_of - sent) > pd.Timedelta(hours=20):
            as_of = sent.normalize() + pd.Timedelta(hours=7)
        hits = sorted((x.start(), x.end(), n) for n, f in finders.items()
                      for x in f.finditer(text))
        found = {}
        for i, (_, end, name) in enumerate(hits):
            part = text[end:hits[i + 1][0] if i + 1 < len(hits) else end + 140]
            m = WHEN.search(part)
            until = to_time(m, sent) if m else None
            if until is None or not -8 <= (until - as_of) / ra.HOUR <= 384:
                continue
            g = (re.match(r"\s*\((\w\w)\)", part)
                 or re.match(r"\W*(26|[A-Z]{2})\b", part[m.end():]))
            g = g.group(1) if g and g.group(1) in CODES.values() else ""
            found[name] = (until, g)
        complete = "has been issued" in text or "Current" in text.split("List of Adv")[-1]
        through = "zzz" if complete else max(map(order, found), default="")
        rows += [(sent, as_of, n, u, g, through) for n, (u, g) in found.items()]
    return pd.DataFrame(rows, columns=["sent", "as_of", "waterbody", "until", "gauge",
                                       "through"])


def storms(t, inches, now):
    """(inches, last rainy hour) of each storm in DEP's 7-day window at `now`."""
    lo, hi = np.searchsorted(t, now - ra.LOOKBACK, "right"), np.searchsorted(t, now, "right")
    if lo == hi:
        return []
    h, r = t[lo:hi], inches[lo:hi]
    k = np.r_[0, np.cumsum(np.diff(h) > ra.GAP)]
    return [(round(r[k == j].sum(), 2), h[k == j][-1]) for j in range(k[-1] + 1)
            if r[k == j].max() > ra.MIN_PEAK + ra.TOL]


def observations(notices, name, home, rain):
    """(now, posted end or None, storms) for every notice that can speak for `name`."""
    out = []
    for sent, n in notices.groupby("sent"):
        if order(name) > n.through.iloc[0]:
            continue
        mine = n[n.waterbody == name]
        gauge = mine.gauge.iloc[0] if len(mine) and mine.gauge.iloc[0] else home
        now = (n.as_of.iloc[0].floor("h") - ra.EPOCH) / ra.HOUR - 1
        posted = None
        if len(mine):
            late = any(a <= str(sent) < b for a, b in LATE_HOUR)
            posted = (mine.until.iloc[0] - ra.EPOCH) / ra.HOUR - late
        out.append((now, posted, storms(*rain[gauge], now)))
    return out


def expected(found, a, b, threshold):
    ends = [last + 1 + np.ceil(a * d ** b - 1e-9) for d, last in found
            if d >= threshold - ra.TOL]
    return max(ends) if ends else -1


def fit(seen):
    listed = [(p, s) for _, p, s in seen if p is not None]
    best = (0,)
    for b in np.arange(0, 2.6, 0.01):
        # Each listing is explained by any a in (lo, hi]. Take the most popular a.
        x = np.array([((p - last - 2) / d ** b, (p - last - 1) / d ** b)
                      for p, s in listed for d, last in s
                      if d >= 0.05 and p - last - 1 > 0])
        lo, hi = np.sort(x[:, 0]), np.sort(x[:, 1])
        at = lo + 1e-7
        votes = np.searchsorted(lo, at) - np.searchsorted(hi, at)
        i = votes.argmax()
        if votes[i] > best[0]:
            top = hi[np.searchsorted(hi, at[i])]
            best = (votes[i], (at[i] + top) / 2, b)
    a, b = round(best[1], 2), round(best[2], 2)

    def score(threshold):
        end = np.array([expected(s, a, b, threshold) for _, _, s in seen])
        now = np.array([n for n, _, _ in seen])
        posted = np.array([np.nan if p is None else p for _, p, _ in seen])
        on, was = end > now + 1, ~np.isnan(posted)
        gap = np.abs(end - posted)
        return dict(listed=int(was.sum()), checkable=len(seen),
                    exact_pct=round(100 * np.mean(gap[was] < 0.5)),
                    within_1h_pct=round(100 * np.mean(gap[was] < 1.5)),
                    # An advisory in its last hours is still listed.
                    listed_agrees_pct=round(100 * np.mean(
                        np.where(was, end >= now - 7, ~on)), 1))
    tries = {t: score(t) for t in np.round(np.arange(0.05, 2.5, 0.01), 2)}
    value = {t: s["listed_agrees_pct"] + s["exact_pct"] / 20 for t, s in tries.items()}
    good = [t for t in value if value[t] > max(value.values()) - 1e-9]
    threshold = 0.05 if 0.05 in good else round(float(np.median(good)), 2)
    return dict(threshold_in=threshold, coeff_a=a, coeff_b=b, **score(threshold))


def main():
    home = old_gauges()
    notices = parse(download(), home)
    out = ROOT / "data" / "notify_nyc"
    out.mkdir(exist_ok=True)
    notices.to_csv(out / "advisory_notices.csv", index=False)

    panel, _ = ra.load_clean()
    rain = {}
    for g in panel:
        r = panel[g][panel[g] > 0]
        rain[g] = (np.asarray(ra.to_hours(r.index)), r.to_numpy())
    rows = []
    for name in sorted(home):
        seen = observations(notices, name, home[name], rain)
        listed = sum(p is not None for _, p, _ in seen)
        row = dict(waterbody=name, gauge=home[name], listed=listed, checkable=len(seen))
        if listed >= MIN_LISTED:
            row.update(fit(seen))
        rows.append(row)
    rules = pd.DataFrame(rows)[["waterbody", "gauge", "threshold_in", "coeff_a", "coeff_b",
                                "listed", "checkable", "exact_pct", "within_1h_pct",
                                "listed_agrees_pct"]]
    rules.to_csv(ROOT / "data/model_config/rules_2019_2025.csv", index=False)
    r = rules.dropna()
    mean = lambda c, w: (r[c] * r[w]).sum() / r[w].sum()
    print(rules.to_string())
    print(f"{notices.sent.nunique()} notices, {len(notices)} listings, "
          f"{notices.sent.min():%b %d, %Y} to {notices.sent.max():%b %d, %Y}")
    print(f"Rules recovered for {len(r)} waterbodies: listed or not agrees "
          f"{mean('listed_agrees_pct', 'checkable'):.1f}% of the time; end times match "
          f"exactly {mean('exact_pct', 'listed'):.0f}%, within an hour "
          f"{mean('within_1h_pct', 'listed'):.0f}%")


if __name__ == "__main__":
    main()
