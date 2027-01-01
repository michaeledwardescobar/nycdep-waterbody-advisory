# Guide: what is measured, what is calculated, what is unknown

## The short version

**Only the rain is measured.** Advisories and overflow volumes are both calculated from rain. Nothing here is a flow meter reading or a water sample.

```
14 DEP rain gauges ──► advisory formula ──► advisory start and end times
 (one per plant)   └─► overflow formula ──► gallons per storm

weather radar ───────► DEP's sewer model ─► gallons and overflows per outfall, per year
```

DEP runs both rows. The top row is quick and runs live on its website. The bottom row is a full hydraulic model (InfoWorks) of the sewers, run once a year for its report to the state. They use different rain and different math, so comparing them is a real cross-check.

## Two rain datasets, and DEP's choices between them

Everything starts from rain, and DEP's gauge readings are often wrong. So there are two versions of the rain, kept apart:

| | What it is | Use it to |
|---|---|---|
| **Raw**<br>`data/rain_history/` | Exactly what DEP's website serves, never edited | See what DEP's gauges said |
| **Cleaned**<br>`data/rain_cleaned/` | Our best estimate of what fell, with every change listed in `corrections.csv` | Estimate what really happened |

Recreating DEP needs a third ingredient, which is a short list and not a dataset: **the changes DEP made itself** (`data/model_config/dep_rain_decisions.csv`). Raw rain plus that list is what DEP's advisories were based on, mistakes included.

### What DEP fixed and what it let stand

DEP doesn't say when it overrides a gauge, but its posted end times give it away. An extra inch of false rain moves the end time, so each doubtful reading can be tried both ways to see which fits.

- **It swapped gauges 16 times,** using a neighbor in place of a faulty one.
- **It threw out 6 readings,** including every impossible one that can be tested: 10.9 and 8.9 inches in an hour at Red Hook in May 2019, and 13.3 at Newtown Creek in May 2022.
- **It used most of the rest.** Doubtful readings come in 116 groups, and 29 can be tested. DEP used 24 of those and threw out 5. Nearly all the ones it used were totals counted twice.
- **It didn't notice long outages.** At Coney Island from April 2021 to March 2022, the gauge read about zero and DEP posted nothing.
- **It is still using Port Richmond,** which reads double (see below).

So DEP seems to catch the absurd and miss the merely wrong. `analysis/suspect_rain_vs_dep.csv` has the verdict on each group.

### How good is the cleaned rain?

![Yearly rain at each gauge against radar, raw and cleaned](analysis/figures/rain_vs_radar.png)

DEP's annual reports give radar rain for 12 plant areas. That is an outside check: it fills no gaps, and was only used to set how strict one rule should be, the one for erratic gauges. Raw yearly totals run from 7% to 175% of radar. Cleaned ones run from 81% to 109%, and average 92%. Rain gauges normally catch a bit less than radar shows, so that small gap is left alone.

Only 1.1% of hours were changed. There are three kinds of correction:

1. **False rain is set to zero.** The tests are described below.
2. **A steady error is divided out.** Port Richmond since May 2024 is divided by 1.95. This keeps the gauge's own storms.
3. **A broken gauge is filled from its nearest working neighbors.** The storm's depth is an average of the four nearest, with closer ones counting more. Its hour-by-hour timing comes from the nearest one.

Filling was tested by hiding working gauges. A filled storm is typically off by about a quarter, no worse than the natural difference between gauges a few miles apart. Long-run totals, advisory hours and overflow volumes came out within about 5% on average.

## What DEP reports, and what this project has confirmed

| | Where DEP gives it | Does this project reproduce it? |
|---|---|---|
| **Hourly rain** | Live website, back to 2018 | It is the starting point. Some of it is wrong |
| **Advisories today** | Live website | **Yes, exactly.** Every value since July 2026 |
| **Advisories, Sept 2020 to 2025** | Notify NYC messages | **Yes, nearly.** 98 of 100 end times match to the hour |
| **Advisories, May 2019 to Aug 2020** | Notify NYC messages | **Mostly.** 81 of 100 match |
| **Overflow per storm today** | Live website | **Yes, exactly.** All 2,240 values from July to December 2026 |
| **Overflow per year, 2020 to 2025** | Annual reports to the state | **Partly.** With cleaned rain, citywide totals are within 9% using today's formula. One waterbody is rougher |
| **Overflow per storm before July 2026** | Not published | Can't be checked |
| **Overflow in 2023** | No report found | Can't be checked |
| **Actual gallons spilled, or bacteria in the water** | Not measured at most outfalls | Unknown to everyone |

"Reproduces" means this project gets DEP's answer. It doesn't mean DEP's answer is what happened in the water.

## Rain really does differ across the city

Two gauges that disagree aren't a problem in themselves. This is how much the 13 consistent gauges normally differ in a storm of half an inch or more:

| Distance apart | Typical gap, October to May | Typical gap, June to September | Summer storms where one got at least double |
|---|---|---|---|
| Under 3 miles | 14% | 22% | 1 in 8 |
| 3 to 6 miles | 17% | 31% | 1 in 5 |
| 6 to 10 miles | 20% | 38% | 1 in 3 |
| Over 10 miles | 24% | 47% | 1 in 2 |

Winter storms are broad. Summer cloudbursts are small and move fast. On July 18, 2022, Hunts Point caught 2.19 inches and Bowery Bay, 1.4 miles away, caught 0.35. Two other gauges to the west caught 1.31 and 2.40, so the cloudburst was real.

This matters for overflow too. The outfalls on a waterbody are typically 1 to 5 miles from the gauge that represents them, so the gauge can miss a storm that hit the drainage area, or catch one that didn't.

## Telling a cloudburst from a bad reading

A gauge is never judged against the citywide average. `analysis/rain_check.py` uses three physical tests instead.

### 1. Was the same rain counted twice?

![Newtown Creek logs 4.08 inches at 2 AM, after the storm ended](analysis/figures/recount.png)

Each gauge keeps a running total. Now and then the total itself is logged again as one hour of new rain, usually at 1 or 2 AM. It is either the whole total or exactly 72.25% of it. In the picture, 4.08 is 72.25% of the 5.65 inches already counted.

Weather can't produce an exact fraction like that, so no comparison with other gauges is needed. This is the most common fault: 196 of the 216 false hours. The likely cause is a counter reset being read as rain, but only DEP could confirm that.

### 2. Could a storm have done this?

A storm cell moves at 10 to 30 mph, so one that drops an inch on a gauge should leave a trace nearby. A burst is called false only if all of these are true:

- at least 0.8 inches in a single hour
- almost nothing at the same gauge in the hours before and after
- no rain at any of its four nearest gauges in those three hours

If any of the four caught rain, the reading stays. Twenty hours fail this test. On April 21 and 23, 2022, Coney Island logged 2.51, 2.46 and 2.45 inches in three separate hours, with nothing in between and nothing at its neighbors. On May 12, 2020, a dry day, Port Richmond logged 1.63 inches at 9 AM, Oakwood Beach 2.12 at noon and Coney Island 1.50 at 2 PM. That looks like someone testing gauges.

### 3. Does the gauge agree with its neighbors in the long run?

![Double-mass curves for three gauges](analysis/figures/double_mass.png)

This is a double-mass curve, the standard hydrology check. It plots a gauge's accumulated rain against its three nearest gauges. Local storms make the line wobble. Only a change at the gauge changes its slope.

- **Port Richmond** has read about twice its neighbors since May 2024, in 9 of 10 storms. From 2020 to mid-2024 it read between 0.8 and 1.1 times them, so its location isn't the reason. DEP's radar settles it: 34 inches fell there in 2025, and the gauge recorded 60.
- **Rockaway** has read about 1.6 times its neighbors since November 2025.

Port Richmond's gauge sets the live advisories for Kill Van Kull, Newark Bay and both parts of Fresh Kills. With its rain divided by 1.9, Kill Van Kull would have been under advisory about 13% of the time from June 26 to December 29, 2026, instead of 25%. Rockaway's gauge is used only for Gerritsen Creek.

**DEP knows its gauges have problems.** Its 2021 report says it switched the yearly model to radar partly because the plant gauges "frequently suffer from outages and other reporting issues."

## How overflow volumes compare

![This project's volumes against DEP's](analysis/figures/dep_vs_project.png)

Million gallons a year:

| Year | DEP's annual report | Recreating DEP: its formula and rain at the time | Older formula, cleaned rain | Today's formula, cleaned rain |
|---|---|---|---|---|
| 2020 (part of the city) | 9,026 | 9,672 | 10,466 | 9,430 |
| 2021 | 25,359 | 23,134 | 28,941 | 26,874 |
| 2022 | 15,488 | 15,110 | 15,125 | 14,147 |
| 2024 | 20,039 | 25,484 | 21,902 | 20,124 |
| 2025 | 12,289 | 12,701 | 13,073 | 12,005 |

- **Bad rain hides in the totals.** The third column looks close in 2021 only because dead gauges cancelled out a formula that runs high. In 2024 false rain pushed it 27% over.
- **Today's formula with cleaned rain comes closest,** within 9% every year.
- **Treat one waterbody in one year as a rough figure.** With the older formula it is typically off by about a third. In about 1 case in 7 it is more than double DEP's figure or less than half.
- **Some waterbodies are always off in the same direction,** which points to the formula, not the weather. With the older formula (the one pictured), Bronx River is 2.7 times DEP's figure and Harlem River 1.6 times. Hudson River, Thurston Basin and Kill Van Kull are 0.5 to 0.6. Spring Creek gives zero, though DEP reports 700 MG over the five years. Eastchester Bay is far too high, but tiny.
- **Distance to the gauge doesn't explain which ones are off.** Bronx River is only 1.7 miles from its gauge, and Hutchinson River is 6.7 miles from the same one and agrees well.

`analysis/outfalls/dep_vs_project.csv` has every waterbody and year.

## Where and how often it overflows

![Map of outfalls by volume and frequency](analysis/figures/outfall_map.png)

`analysis/outfalls/outfalls.csv` lists all 415 outfalls with location, receiving water, and DEP's modeled overflows and gallons for each year. About 340 overflowed in 2025, typically 16 times each.

How often and how much are different questions. Paerdegat Basin overflows about 8 times a year but spills about 450 MG, because its storage tank holds small storms and lets go only in big ones. Advisories are different again, since they depend on how long bacteria linger. In 2025 Fresh Creek had 60 advisories and 11 overflows.

## Which number to use

| Question | Use |
|---|---|
| What did DEP post? | `all_waterbody_episodes_at_the_time.csv`. It keeps the false rain, because DEP's advisories used it |
| How do years compare under one rule? | `all_waterbody_episodes.csv` |
| How much overflowed in a year? | DEP's report, in `outfalls.csv`. It covers each outfall and uses better rain |
| How much overflowed in 2018, 2019, 2023 or 2026? | `cso_volume_by_year.csv`, the `cleaned_rain` columns |
| How much rain fell? | `data/rain_cleaned/` |

## What is still unknown

- **When DEP changed its advisory formula.** Some time between September 10, 2025 and June 26, 2026.
- **What DEP did with the other 87 groups of doubtful readings.** No notice was sent at the right time to tell, or another gauge was already in use.
- **Whether the older per-storm volumes match DEP's.** Only yearly totals can be compared.
- **Short outages.** In 41 storms since 2018 a gauge recorded nothing while its three nearest gauges each caught half an inch or more. Most are probably outages. They are listed in `analysis/silent_storms.csv`, and filled in only in the cleaned rain.
- **What DEP's own model gets wrong.** It is calibrated to flow monitoring at selected places, not metered at every outfall.
