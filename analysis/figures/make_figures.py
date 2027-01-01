"""
make_figures.py — draws the pictures used in GUIDE.md.

Usage:  pip install matplotlib; python analysis/figures/make_figures.py
        (after clean_rain.py, cso_volume_history.py and outfalls/compare_volumes.py)
Writes: outfall_map.png, dep_vs_project.png, double_mass.png, recount.png,
        rain_vs_radar.png
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import BoundaryNorm, ListedColormap

HERE = Path(__file__).resolve().parent
ANALYSIS = HERE.parent
sys.path.insert(0, str(ANALYSIS))
from rain_check import false_rain, nearest, storm_totals   # noqa: E402
from reconstruct_all import load_panel, qc                 # noqa: E402

PAPER, INK, SOFT, LINE = "#fcfcfb", "#1c1c1a", "#5a5a55", "#d9d9d4"
BLUE, ORANGE, GRAY = "#257de0", "#f47230", "#9a9a94"
plt.rcParams.update({"figure.facecolor": PAPER, "axes.facecolor": PAPER,
                     "font.size": 11, "text.color": INK, "axes.labelcolor": SOFT,
                     "xtick.color": SOFT, "ytick.color": SOFT, "axes.edgecolor": LINE,
                     "axes.spines.top": False, "axes.spines.right": False})
NAMES = dict(PR="Port Richmond", RK="Rockaway", OH="Owls Head")
SHOWN = ("mg_2021", "mg_2022", "mg_2024", "mg_2025")


def heading(fig, title, subtitle, top=0.965, gap=0.035):
    fig.text(.05, top, title, fontsize=15.5, fontweight="bold", va="top")
    fig.text(.05, top - gap, subtitle, fontsize=10.5, color=SOFT, va="top",
             linespacing=1.4)


def outfall_map():
    o = pd.read_csv(ANALYSIS / "outfalls" / "outfalls.csv").set_index("outfall")
    o["mg"] = o[list(SHOWN)].mean(axis=1)
    o["times"] = o[[c.replace("mg", "overflows") for c in SHOWN]].mean(axis=1)
    o.loc["CI-008A", "mg"] *= 4           # the tank's four openings, drawn as one
    o = o.drop([f"CI-008{x}" for x in "BCD"])
    d = o[o.times > 0].sort_values("mg", ascending=False)
    fig, ax = plt.subplots(figsize=(8, 8.7), dpi=170)
    for b in json.loads((ANALYSIS / "boroughs.json").read_text())["boroughs"]:
        for ring in b["polys"]:
            ax.fill(*np.array(ring).T, fc="#e9e9e6", ec="#ffffff", lw=.8, zorder=1)
    colors = ListedColormap(["#b6d5f8", "#6aabf1", "#257de0", "#0e3d7e"])
    area = lambda mg: 10 + np.asarray(mg) * .75
    ax.scatter(d.lon, d.lat, s=area(d.mg), c=d.times, cmap=colors,
               norm=BoundaryNorm([0, 12, 30, 50, 100], 4), ec=PAPER, lw=.7, alpha=.92,
               zorder=3)
    for k, name, xy, ha in (
            ("OH-015", "Gravesend Bay", (-12, -38), "center"),
            ("BB-008", "Flushing Bay", (18, -39), "center"),
            ("TI-010", "Flushing Creek", (26, -14), "left"),
            ("WI-056", "Harlem River", (-34, 16), "right"),
            ("NC-014", "Wallabout Channel", (36, -30), "center"),
            ("JA-003", "Bergen Basin", (4, 30), "center"),
            ("NC-077", "Maspeth Creek", (20, -27), "left"),
            ("CI-008A", "Paerdegat Basin", (14, -24), "left")):
        r = d.loc[k]
        ax.annotate(f"{name}\n{r.mg:,.0f} MG, {r.times:.0f} times", (r.lon, r.lat),
                    xytext=xy, textcoords="offset points", ha=ha, va="center",
                    fontsize=9, zorder=5, arrowprops=dict(arrowstyle="-", color=GRAY,
                                                          lw=.6))
    ax.set(xlim=(-74.27, -73.69), ylim=(40.495, 40.92))
    ax.set_aspect(1 / np.cos(np.radians(40.7)))
    ax.axis("off")
    dots = [plt.scatter([], [], s=70, c=c, ec="none") for c in colors.colors]
    ax.add_artist(ax.legend(dots, ["Under 12", "12 to 29", "30 to 49", "50 or more"],
                            title="Overflows per year", loc="upper left",
                            bbox_to_anchor=(0, .99), frameon=False, alignment="left"))
    rings = [plt.scatter([], [], s=area(v), fc="none", ec="#6b6b66")
             for v in (10, 200, 1000)]
    ax.legend(rings, ["10", "200", "1,000"], title="Million gallons per year",
              loc="upper left", bbox_to_anchor=(0, .80), frameon=False,
              alignment="left", labelspacing=1.5, handletextpad=1.3, borderpad=.6)
    heading(fig, "Where and how often NYC sewers overflow",
            "Average of 2021, 2022, 2024 and 2025, as modeled by DEP (not measured)",
            .985, .03)
    fig.text(.05, .02, "Source: DEP annual CSO reports to the state, 2022 and 2025. "
             "Paerdegat's four tank openings are shown as one.", fontsize=8.5, color=SOFT)
    fig.subplots_adjust(.03, .04, .98, .93)
    fig.savefig(HERE / "outfall_map.png")


def dep_vs_project():
    t = pd.read_csv(ANALYSIS / "outfalls" / "dep_vs_project_total.csv")
    t = t[t.project_mg > 0]
    x, y = t.dep_report_mg / t.years, t.project_mg / t.years
    fig, ax = plt.subplots(figsize=(8, 8.4), dpi=170)
    ends = np.array([6, 11000])
    ax.fill_between(ends, ends / 1.5, ends * 1.5, color="#e9e9e6", lw=0, zorder=1)
    ax.plot(ends, ends, color=GRAY, lw=1.2, zorder=2)
    out = (y / x > 1.5) | (y / x < 1 / 1.5)
    ax.scatter(x[~out], y[~out], s=64, c=BLUE, ec=PAPER, lw=1, zorder=4,
               label="Within a factor of 1.5")
    ax.scatter(x[out], y[out], s=64, c=ORANGE, marker="D", ec=PAPER, lw=1, zorder=4,
               label="Further off")
    side = {"Upper New York Bay": (9, 2, "left"), "Gravesend Bay": (9, 1, "left"),
            "Flushing Creek": (8, -11, "left"), "Flushing Bay": (-9, 5, "right"),
            "East River (all stretches)": (9, -9, "left"),
            "Bronx River, Lower": (-9, 0, "right"),
            "Fresh Creek": (-9, -4, "right"), "Hendrix Creek": (-9, 4, "right"),
            "Newtown Creek (both parts)": (9, -4, "left"),
            "Bowery Bay": (-8, 6, "right"), "Westchester Creek": (-8, 4, "right"),
            "Bergen Basin": (9, -5, "left"), "Paerdegat Basin": (9, -9, "left"),
            "Alley Creek": (-9, 4, "right"), "Kill Van Kull": (9, -3, "left"),
            "Gowanus Canal (both parts)": (-2, -24, "center"),
            "Hutchinson River, Lower": (-8, 5, "right")}
    for r, a, b in zip(t.itertuples(), x, y):
        dx, dy, ha = side.get(r.waterbody, (8, 5, "left"))
        name = r.waterbody.split(" (")[0].replace(", Lower", "")
        ax.annotate(name, (a, b), xytext=(dx, dy), textcoords="offset points", ha=ha,
                    fontsize=9, zorder=5)
    ax.set(xscale="log", yscale="log", xlim=(6, 11000), ylim=(20, 7000),
           xlabel="DEP's annual reports, million gallons per year",
           ylabel="This project, million gallons per year")
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    ax.grid(color=LINE, lw=.6, zorder=0)
    ax.text(3600, 4300, "equal", color=SOFT, fontsize=9, rotation=36, ha="center")
    ax.legend(loc="upper left", frameon=False)
    heading(fig, "Two ways of estimating the same overflow",
            "Average yearly volume, 2020 to 2025 except 2023. Shaded: within a factor "
            "of 1.5.\nDEP runs a full sewer model with radar rain; this project uses "
            "one formula and one gauge.")
    fig.subplots_adjust(.11, .08, .97, .87)
    fig.savefig(HERE / "dep_vs_project.png")


def double_mass():
    panel = load_panel()
    for r in false_rain(panel).itertuples():
        panel.loc[r.hour, r.gauge] = 0.0
    storms = storm_totals(qc(panel))
    fig, axes = plt.subplots(3, 1, figsize=(8, 11.6), dpi=170, sharex=True, sharey=True)
    for ax, g in zip(axes, ("OH", "PR", "RK")):
        near = nearest(g, 3, leave_out=("PR",))
        s = pd.DataFrame(dict(own=storms[g], near=storms[near].mean(axis=1, skipna=False)))
        s = s.dropna().cumsum()
        top = s.near.max()
        ax.plot([0, top], [0, top], color=GRAY, lw=1.2)
        ax.plot(s.near, s.own, color=BLUE if g == "OH" else ORANGE, lw=2.2)
        for y in range(2019, 2027):
            p = s[s.index < f"{y}-01-01"].iloc[-1]
            ax.plot(p.near, p.own, "o", ms=5, color=INK, zorder=5)
            ax.annotate(str(y), (p.near, p.own), xytext=(5, -13),
                        textcoords="offset points", fontsize=8.5, color=SOFT)
        ax.set_title({"OH": "Owls Head: steady, so differences are weather",
                      "PR": "Port Richmond: bends to twice the slope in May 2024",
                      "RK": "Rockaway: bends upward in late 2025"}[g],
                     loc="left", fontsize=12, fontweight="bold")
        ax.set_ylabel(f"{NAMES[g]}, inches")
        ax.grid(color=LINE, lw=.6)
        ax.text(top * .5, top * .5 + 22, "gray line: same rain as its neighbors",
                fontsize=8.5, color=SOFT, ha="right")
    axes[-1].set_xlabel("Average of its three nearest working gauges, inches")
    heading(fig, "A faulty gauge bends the line; local storms only make it wobble",
            "Rain added up storm by storm since 2018. Dots mark the start of each year.",
            .98, .024)
    fig.subplots_adjust(.1, .05, .97, .905, hspace=.2)
    fig.savefig(HERE / "double_mass.png")


def recount():
    panel = load_panel()["2024-03-23":"2024-03-24 08:00"]
    near = nearest("NC", 2)
    names = {"RH": "Red Hook, 3.1 miles away", "BB": "Bowery Bay, 4.0 miles away"}
    fig, axes = plt.subplots(3, 1, figsize=(8, 7.6), dpi=170, sharex=True, sharey=True)
    x = np.arange(len(panel))
    again = list(panel.index).index(pd.Timestamp("2024-03-24 02:00"))
    for ax, g in zip(axes, ["NC", *near]):
        v = panel[g].to_numpy()
        ax.bar(x, v, width=.8, color=[ORANGE if g == "NC" and i == again else BLUE
                                      for i in x])
        ax.set_title("Newtown Creek" if g == "NC" else names[g], loc="left", fontsize=11.5,
                     fontweight="bold")
        ax.grid(axis="y", color=LINE, lw=.6)
        ax.set_axisbelow(True)
        ax.set_ylabel("in/hour")
    day = panel.NC[:"2024-03-23"].sum()
    axes[0].annotate(f"{panel.NC.iloc[again]:.2f} in at 2 AM =\n72.25% of the "
                     f"{day:.2f} in\nalready counted", (again - .5, 3.3),
                     xytext=(-10, 0), textcoords="offset points", ha="right", va="center",
                     fontsize=10)
    axes[-1].set_xticks([0, 6, 12, 18, 24, 30],
                        ["Mar 23\nmidnight", "6 AM", "noon", "6 PM",
                         "Mar 24\nmidnight", "6 AM"])
    heading(fig, "Rain that was counted twice", "Hourly rain, March 23 and 24, 2024. "
            "The storm ended by 7 PM at all three gauges.", .97, .045)
    fig.subplots_adjust(.09, .08, .97, .85, hspace=.32)
    fig.savefig(HERE / "recount.png")


def rain_vs_radar():
    t = pd.read_csv(ANALYSIS / "rain_vs_radar.csv")
    t = t[t.month == "all"]
    fig, ax = plt.subplots(figsize=(8, 7.2), dpi=170)
    ends = np.array([0, 66])
    ax.fill_between(ends, ends * .8, ends * 1.1, color="#e9e9e6", lw=0, zorder=1)
    ax.plot(ends, ends, color=GRAY, lw=1.2, zorder=2)
    moved = (t.raw_in - t.cleaned_in).abs() > 4
    for r in t[moved].itertuples():
        ax.plot([r.radar_in] * 2, [r.raw_in, r.cleaned_in], color=LINE, lw=1.4, zorder=2)
    ax.scatter(t.radar_in, t.raw_in, s=58, c=ORANGE, marker="D", ec=PAPER, lw=1, zorder=3,
               label="Raw gauge")
    ax.scatter(t.radar_in, t.cleaned_in, s=58, c=BLUE, ec=PAPER, lw=1, zorder=4,
               label="Cleaned")
    for g, y, name, xy, ha in (("PR", 2025, "Port Richmond 2025", (9, -2), "left"),
                               ("NC", 2022, "Newtown Creek 2022", (9, -2), "left"),
                               ("CI", 2021, "Coney Island 2021", (-9, 0), "right"),
                               ("NR", 2021, "North River 2021", (-9, -4), "right"),
                               ("NC", 2021, "Newtown Creek 2021", (-9, 0), "right")):
        r = t[(t.gauge == g) & (t.year == y)].iloc[0]
        ax.annotate(name, (r.radar_in, r.raw_in), xytext=xy, textcoords="offset points",
                    ha=ha, va="center", fontsize=9)
    ax.set(xlim=(30, 60), ylim=(0, 66), xlabel="DEP's radar rain, inches per year",
           ylabel="Gauge record, inches per year")
    ax.grid(color=LINE, lw=.6, zorder=0)
    ax.text(58.2, 60.5, "equal", color=SOFT, fontsize=9)
    ax.legend(loc="lower right", frameon=False)
    heading(fig, "Cleaning brings every gauge in line with radar",
            "Each point is one gauge in one year: 2020, 2021, 2022 or 2025. Shaded: 80 to "
            "110% of radar.\nRadar checks the corrections; it isn't what fills the gaps.")
    fig.subplots_adjust(.1, .09, .97, .85)
    fig.savefig(HERE / "rain_vs_radar.png")


if __name__ == "__main__":
    outfall_map()
    dep_vs_project()
    double_mass()
    recount()
    rain_vs_radar()
    print("Wrote five pictures to", HERE)
