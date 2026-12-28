"""
recover_2019_rules.py — work out the advisory rules DEP used from May 2019 to
September 2025, from the notices it sent at the time.

DEP never published those rules, but its Notify NYC messages list each
waterbody under advisory and when the advisory would end. DEP's own gauge
records give the rain behind each one. Fitting one to the other recovers them:

    hours after the last rain = a * inches^b, with the fraction dropped

  - Storm: rainy hours no more than 6 hours apart, as today.
  - Trigger: 0.05 in for every waterbody, if the formula gives at least half an
    hour. From September 2020 the wettest hour must also be above 0.05 in.
  - Gauges: `Prim_RainG` in DEP's old settings table (see analysis/README.md),
    except while a gauge was faulty (STAND_IN in reconstruct_all.py).
  - a, b: the pair that explains the most notices. Two kinds of evidence count:
    a listed waterbody pins the formula to one hour; an unlisted one shows the
    formula had already run out, or never reached half an hour.

Reading the notices
  - Many from October 2020 on state the storm's total and duration. Those are
    used directly, and count double.
  - Lists are alphabetical and can be cut off, so a waterbody only counts as
    unlisted if a later name appears or the list is complete. Messages with
    exactly 10 names are treated as cut off.
  - Clock: through 2019, and from May 1 to Aug 23, 2022, DEP's times run one hour
    ahead of its archive. From January to August 2020 its 7 AM list already
    includes the next hour's rain. (CLOCK below)

Limits
  - Five waterbodies are never listed, so only a minimum trigger is known for them
    (over_in). Those with fewer than FEW listings are approximate.
  - The public archive stops on Sep 10, 2025. By June 26, 2026 DEP was already
    using today's a and b, so the change came somewhere in between.
  - Before May 2019 DEP used a simpler scheme in 12-hour blocks. It isn't
    recovered here.

Usage:  python analysis/recover_2019_rules.py            (needs internet, 3 min)
Writes: data/notify_nyc/advisory_notices.csv   one row per waterbody listed
        data/model_config/rules_2019_2025.csv  the recovered rules
        analysis/rules_2019_2025_check.csv     every listing next to the formula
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
TRIGGER = 0.05
FEW = 7
# (from, to, extra hours of rain already known, hours DEP's clock ran ahead)
CLOCK = [("2019-01-01", "2020-01-01", 0, 1), ("2020-01-01", "2020-09-01", 1, 0),
         ("2022-05-01", "2022-08-24", 0, 1)]
NAMES = {"26": "26th Ward", "BB": "Bowery Bay", "CI": "Coney Island", "HP": "Hunts Point",
         "JA": "Jamaica", "NC": "Newtown Creek", "NR": "North River", "OB": "Oakwood Beach",
         "OH": "Owls Head", "PR": "Port Richmond", "RH": "Red Hook", "RK": "Rockaway",
         "TI": "Tallman Island", "WI": "Wards Island"}
CODES = {g: c for c, g in NAMES.items()}
WHEN = re.compile(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\s*(?:at|by|@|,|-)?\s*"
                  r"(\d{1,2})(?::(\d{2}))?(?::\d{2})?\s*([AaPp])\.?\s*[Mm]")
AS_OF = re.compile(r"as of (\d{1,2}[/-]\d{1,2}[/-]\d{2,4}),? (?:at )?"
                   r"(\d{1,2}:\d{2})\s*([AP]M)", re.I)
EVENT = re.compile(r"\s*(\d{1,3})\s+(\d+(?:\.\d+)?)\s+(\d*\.\d+)")
order = lambda name: re.sub("[(),]", "", name.lower())


def old_gauges():
    table = json.loads((ROOT / "analysis/arcgis_cso_advisory_layer_20260719.json").read_text())
    return {f["attributes"]["Waterbod_1"].strip(): CODES[f["attributes"]["Prim_RainG"]]
            for f in table["features"]}


def download():
    where = (f"date_and_time>='{FIRST}' and (upper(notification_title) like '%CSO%' or "
             "upper(notification_title) like '%WATERBOD%' or "
             "upper(email_body) like '%WATERBODY ADVISOR%')")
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
    parts = {}
    for text, sent in sorted({(re.sub(r"\s+", " ", m.get("email_body") or ""),
                               m["date_and_time"]) for m in messages}):
        sent = pd.Timestamp(sent)
        m = AS_OF.search(text)
        as_of = pd.to_datetime(" ".join(m.groups()), errors="coerce") if m else pd.NaT
        if pd.isna(as_of) or abs(as_of - sent) > pd.Timedelta(hours=20):
            as_of = sent.normalize() + pd.Timedelta(hours=7)
        # Gauges marked * in the rainfall table are the ones DEP judged faulty.
        faulty = " ".join(c for c in NAMES if re.search(
            rf"\({c}\)\s*(\d*\.?\d+\s*(inches|in)?\s*)?\*", text))
        hits = sorted((x.start(), x.end(), n) for n, f in finders.items()
                      for x in f.finditer(text))
        found = {}
        for i, (_, end, name) in enumerate(hits):
            part = text[end:hits[i + 1][0] if i + 1 < len(hits) else end + 140]
            m = WHEN.search(part)
            until = to_time(m, sent) if m else None
            if until is None or not -8 <= (until - as_of) / ra.HOUR <= 384:
                continue
            after = part[m.end():]
            g = (re.match(r"\s*\((\w\w)\)", part)
                 or re.match(r"\W*(26|[A-Z]{2})\b", after))
            g = g.group(1) if g and g.group(1) in NAMES else ""
            began, event = WHEN.search(after), None
            if g and began:
                start, event = to_time(began, sent), EVENT.match(after[began.end():])
            stated = (np.nan, pd.NaT)
            if event and start is not None and float(event[2]) < 15:
                stated = (float(event[2]), start + int(event[1]) * ra.HOUR)
            found[name] = (until, g, *stated)
        complete = (("has been issued" in text or "Current" in text.split("List of Adv")[-1])
                    and len(found) != 10)
        through = "zzz" if complete else max(map(order, found), default="")
        parts.setdefault(sent, []).append((as_of, found, faulty, through))
    # A long list can go out as two messages in the same minute. Join them.
    rows = []
    for sent, messages in sorted(parts.items()):
        found = {n: f for m in reversed(messages) for n, f in m[1].items()}
        faulty = " ".join(sorted({c for m in messages for c in m[2].split()}))
        through = max(m[3] for m in messages)
        rows += [(sent, messages[0][0], n, *found[n], faulty, through)
                 for n in sorted(found)]
    return pd.DataFrame(rows, columns=["sent", "as_of", "waterbody", "until", "gauge",
                                       "stated_rain_in", "stated_rain_end", "faulty",
                                       "through"])


def hours(t):
    return (t - ra.EPOCH) / ra.HOUR


def storms(rain, now, extra, ahead, need_peak):
    """(inches, clock hour the rain ended) for each storm DEP could see at `now`."""
    t, r = rain
    lo = np.searchsorted(t, now + extra - ra.LOOKBACK, "right")
    hi = np.searchsorted(t, now + extra, "right")
    if lo == hi:
        return []
    h, r = t[lo:hi], r[lo:hi]
    k = np.r_[0, np.cumsum(np.diff(h) > ra.GAP)]
    return [(round(r[k == j].sum(), 2), h[k == j][-1] + 1 + ahead) for j in range(k[-1] + 1)
            if r[k == j].sum() >= TRIGGER - ra.TOL
            and (not need_peak or r[k == j].max() > ra.MIN_PEAK + ra.TOL)]


def observations(notices, name, home, rain):
    """What every notice that can speak for `name` says about it."""
    out = []
    for sent, n in notices.groupby("sent"):
        if order(name) > n.through.iloc[0]:
            continue
        mine = n[n.waterbody == name]
        gauge = mine.gauge.iloc[0] if len(mine) and mine.gauge.iloc[0] else home
        known = any(g == home and a <= str(sent)[:10] <= b for g, _, a, b in ra.STAND_IN)
        if gauge == home and home in n.faulty.iloc[0].split() and not known:
            continue                    # faulty, and no sign of what DEP used
        extra, ahead = next(((x, c) for a, b, x, c in CLOCK if a <= str(sent) < b), (0, 0))
        now = hours(n.as_of.iloc[0].floor("h"))
        seen = storms(rain[gauge], now - 1, extra, ahead, sent >= ra.PEAK_FROM)
        stated = None
        if len(mine) and pd.notna(mine.stated_rain_in.iloc[0]):
            stated = (mine.stated_rain_in.iloc[0], hours(mine.stated_rain_end.iloc[0]) + ahead)
        out.append(dict(sent=sent, now=now, gauge=gauge, storms=seen, stated=stated,
                        posted=hours(mine.until.iloc[0]) if len(mine) else None))
    return out


def fit(seen):
    """The (a, b) that satisfies the most evidence. Each piece allows a to lie in
    (lo, hi] for a given b, so the best a is where most of those ranges overlap."""
    pins, caps = [], []
    for o in seen:
        w = 1.0 if o["sent"] >= ra.PEAK_FROM else 0.35      # earlier clocks are less certain
        if o["posted"] is None:
            caps += [(d, max(o["now"] - end, 0.5), 0.7) for d, end in o["storms"]]
        for d, end in ([o["stated"]] if o["stated"] else o["storms"]) if o["posted"] else []:
            x = round(o["posted"] - end)
            if x >= 0:
                pins.append((d, x or 0.5, x + 1, w * (2 if o["stated"] else 1)))
    pins, caps = np.array(pins, float), np.array(caps, float).reshape(-1, 3)

    def search(grid):
        best = []
        for b in grid:
            lo, hi = pins[:, 1] / pins[:, 0] ** b, pins[:, 2] / pins[:, 0] ** b
            cap = caps[:, 1] / caps[:, 0] ** b
            x = np.r_[lo, hi, cap]
            votes = np.r_[pins[:, 3], -pins[:, 3], -caps[:, 2]]
            at = np.argsort(x, kind="stable")
            total = np.cumsum(votes[at])[:-1]
            i = total.argmax()
            best.append((total[i], b, x[at][i], x[at][i + 1]))
        top = max(v[0] for v in best) - 1e-6
        best = [v for v in best if v[0] >= top]
        _, b, lo, hi = best[len(best) // 2]
        return round((lo + hi) / 2, 3), round(b, 3)
    _, b = search(np.arange(0, 4.5, 0.01))
    return search(np.arange(max(0, b - 0.06), b + 0.06, 0.001))


def expected(o, a, b):
    """(posted end, is it listed) by the formula."""
    ends = [(end + np.floor(a * d ** b + 1e-9), a * d ** b > o["now"] - end)
            for d, end in o["storms"] if a * d ** b >= 0.5]
    return max((e for e, _ in ends), default=None), any(on for _, on in ends)


def compare(name, seen, a, b):
    rows = []
    for o in seen:
        end, on = expected(o, a, b)
        rows.append(dict(sent=o["sent"], waterbody=name, gauge=o["gauge"],
                         listed=o["posted"] is not None, formula_listed=on,
                         posted_end=o["posted"], formula_end=end, stated=bool(o["stated"])))
    return pd.DataFrame(rows)


def score(c):
    gap = (c.posted_end - c.formula_end).abs()[c.listed]
    return dict(exact_pct=round(100 * (gap < 0.5).mean(), 1),
                within_1h_pct=round(100 * (gap < 1.5).mean(), 1),
                listed_agrees_pct=round(100 * (c.listed == c.formula_listed).mean(), 1))


def main():
    home = old_gauges()
    notices = parse(download(), home)
    out = ROOT / "data" / "notify_nyc"
    out.mkdir(exist_ok=True)
    notices.to_csv(out / "advisory_notices.csv", index=False)

    panel, _ = ra.load_clean()
    # A dead gauge outside those dates was read by DEP as zero.
    rain = {}
    for g in panel:
        r = panel[g][panel[g] > 0]
        rain[g] = (np.asarray(ra.to_hours(r.index)), r.to_numpy())

    rules, checks, held_out = [], [], []
    for name in sorted(home):
        seen = observations(notices, name, home[name], rain)
        listed = sum(o["posted"] is not None for o in seen)
        row = dict(waterbody=name, gauge=home[name], listed=listed, checkable=len(seen))
        if listed:
            a, b = fit(seen)
            check = compare(name, seen, a, b)
            checks.append(check)
            trigger = max(TRIGGER, (0.5 / a) ** (1 / b))
            row.update(threshold_in=TRIGGER, coeff_a=a, coeff_b=b,
                       trigger_in=round(trigger, 2), **score(check),
                       note="approximate: few listings" if listed < FEW else "")
            before = [o for o in seen if o["sent"].year < 2023]
            if sum(o["posted"] is not None for o in before) >= FEW:
                held_out.append(compare(
                    name, [o for o in seen if o["sent"].year >= 2023], *fit(before)))
        else:
            raining = [d for o in seen for d, end in o["storms"] if end >= o["now"]]
            row.update(over_in=max(raining), note="never listed")
        rules.append(row)
    rules = pd.DataFrame(rules)[[
        "waterbody", "gauge", "threshold_in", "coeff_a", "coeff_b", "trigger_in", "over_in",
        "listed", "checkable", "exact_pct", "within_1h_pct", "listed_agrees_pct", "note"]]
    rules.to_csv(ROOT / "data/model_config/rules_2019_2025.csv", index=False)
    checks, held_out = pd.concat(checks), pd.concat(held_out)
    table = checks[checks.listed | checks.formula_listed].copy()
    for c in ("posted_end", "formula_end"):
        table[c] = ra.EPOCH + pd.to_timedelta(table[c], unit="h")
    table.to_csv(ROOT / "analysis/rules_2019_2025_check.csv", index=False)

    print(rules.to_string())
    print(f"{notices.sent.nunique()} notices, {len(notices)} listings, "
          f"{notices.sent.min():%b %d, %Y} to {notices.sent.max():%b %d, %Y}")
    late = checks.sent >= ra.PEAK_FROM
    for label, c in [("All", checks), ("Since September 2020", checks[late]),
                     ("Before September 2020", checks[~late]),
                     ("Where DEP stated its rain total", checks[checks.stated]),
                     ("Fitted to 2022, tested on 2023-25", held_out)]:
        print(f"{label}: {int(c.listed.sum())} listings of {len(c)}, {score(c)}")


if __name__ == "__main__":
    main()
