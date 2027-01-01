# NYC Waterbody Advisory History

When it rains, sewage can overflow into New York City's creeks, rivers and bays, and the Department of Environmental Protection (DEP) issues advisories against touching the water. This project shows how often that has happened at each of the city's 45 waterbodies since 2018.

- **[Advisory page](https://michaeledwardescobar.github.io/nycdep-waterbody-advisory/)**: status at the last check, history and citywide rank for each waterbody
- **[Rainfall map](https://michaeledwardescobar.github.io/nycdep-waterbody-advisory/rainfall.html)**: rain at DEP's 14 gauges over any period
- **[Guide](GUIDE.md)**: what DEP measures, what it calculates, what has been confirmed and what nobody knows, with a map of every sewer outfall

## What it shows

Share of time under advisory, as of December 2026:

| | DEP's rules at the time, since May 2019 | Today's rules, since 2018 |
|---|---|---|
| Upper Newtown Creek | 34% | 27% |
| Lower Bronx River | 33% | 33% |
| Lower Newtown Creek | 34% | 18% |
| Coney Island Creek | 30% | 39% |

DEP has changed its rules, so there are two histories. **Rules at the time** is closest to what DEP posted. **Today's rules** applies one yardstick to every year, so years can be compared. The advisory page switches between them and ranks every waterbody.

## Why it exists

DEP's [dashboard](https://nycwaterbodyadvisory.azurewebsites.net/) shows only current advisories. Past notices survive as free-text messages in the city's [Notify NYC archive](https://data.cityofnewyork.us/Public-Safety/NYCEM-Emergency-Notifications/8vv7-7wx3), which are hard to compare or count. This project rebuilds the history as data.

## How it works

DEP doesn't test the water before issuing an advisory. It uses rainfall and a formula, and this project applies the same rules to DEP's own hourly gauge records. These are today's rules:

1. **Storm:** rain readings no more than 6 hours apart count as one storm.
2. **Start:** an advisory begins when the storm's total reaches the waterbody's threshold (0.05 to 2 inches), with more than 0.05 inches in its wettest hour.
3. **End:** the advisory runs *a × depth^b* hours past the last rain, rounded up. Each waterbody has its own *a* and *b*. At Upper Newtown Creek, 1 inch of rain means about 50 hours.

DEP rounds storm totals to a hundredth of an inch and looks back 7 days.

### DEP's rules over time

| | May 2019 to June 25, 2026 | Since June 26, 2026 |
|---|---|---|
| Trigger | 0.05 inches everywhere, if the formula gives at least half an hour | 0.05 to 2 inches, set for each waterbody |
| Wettest hour | Above 0.05 inches, from September 2020 on | Above 0.05 inches |
| Length | *a × depth^b*, fraction dropped | *a × depth^b*, rounded up |
| *a*, *b* and gauges | `data/model_config/rules_2019_2025.csv` | `data/model_config/latest.json` |

DEP never published the older rules. `analysis/recover_2019_rules.py` works them out from 448 public notices, and gives the same answer every time it runs.

- **Five waterbodies** never appear in those notices: Lower Arthur Kill, Gerritsen Creek, Hudson River (Bronx), Lower New York Bay and Western Long Island Sound. For these, only a minimum trigger is known (1.3 to 2.8 inches). Four more appear five times or fewer, so their rules are approximate: Hudson River (Manhattan), Little Neck Bay, Sheepshead Bay and Upper New York Bay.
- **One date is unknown.** The notices end on September 10, 2025. By June 26, 2026 DEP was already using today's *a* and *b*. This project keeps the older ones until then, which moves any waterbody's overall share by less than 2 points.
- **Before May 2019**, DEP used 12-hour blocks for about 16 waterbodies. Those aren't rebuilt here.

### Sewer overflow volumes

DEP also estimates overflow volume, in million gallons, for 32 waterbodies:

*volume = a + b·D + c·T + d·D² + e·T² + f·D·T*

*D* is the storm's rainfall in inches, *T* is its duration in hours, and *a* to *f* are DEP's coefficients for each waterbody. Here, rain no more than 4 hours apart is one storm. The advisory page shows the estimated volume for each year.

## Two rain datasets

DEP's gauges are the weak point, so the rain is kept in two versions:

- **Raw** is exactly what DEP serves. Recreating DEP's advisories uses this, plus the few changes DEP made itself. Bad readings that DEP used stay in.
- **Cleaned** is this project's best estimate of the rain that fell. Yearly totals are 81 to 109% of the radar rain in DEP's own reports, where raw ones range from 7 to 175%.

The advisory history recreates DEP. The cleaned rain isn't used for advisories yet. The [guide](GUIDE.md) explains how bad readings are told apart from local cloudbursts.

## How we know it's right

- **Today's rules, against DEP's live system:** both formulas have been checked against everything DEP has served since July 7, 2026. All advisory values (more than 49,000) and all 2,240 overflow volumes match. The advisory check repeats daily.
- **Overflow volumes, against DEP's annual reports:** DEP separately models each year with weather radar and reports the volume at every outfall. For 2020 to 2022, 2024 and 2025, today's formula with the cleaned rain is within 9% of DEP's citywide total every year. Single waterbodies are rougher. The [guide](GUIDE.md) has the comparison.
- **Older rules, against DEP's notices:** since September 2020, the end time matches to the hour for 97.8% of 2,761 listings. Where DEP stated its own rain total, 736 of 737 match. Before September 2020 it is 81%, because DEP's clock and gauge readings that day often differed from its archive. Fitted only to notices through 2022, the rules still predict 94% of 2023 to 2025 exactly. `analysis/rules_2019_2025_check.csv` shows every listing next to the formula.
- **Rules at the time, against state records:** DEP reports citywide sewer overflows to New York State. From January 2021 to November 2026, 580 of 590 reporting days (98%) had a modeled advisory. The other 10:
  - Two were pipe breaks.
  - Two, on September 21 and 23, 2025, came while the Rockaway gauge was reporting impossible rain and the other 13 were almost dry.
  - One was rain that began at 10 PM and triggered advisories the next day.
  - Five had only gentle rain, 0.05 to 0.2 inches, too little to trigger an advisory. DEP sent no public notice around those days, but it doesn't send one for every advisory.

## What the unflagged outages hid

This is a separate estimate. It isn't part of the history, the yearly totals or the website.

Several times since 2021 a gauge read almost nothing for weeks while the others caught inches of rain, and DEP's notices kept showing about zero. `analysis/missed/estimate_missed.py` gives each affected waterbody a working gauge for those weeks and applies the rules DEP was using then.

| Waterbody | Gauge out | Estimated advisories | Hours (likely range) |
|---|---|---|---|
| Coney Island Creek | Coney Island, Apr 2021 to Mar 2022 | 47 | 2,334 (2,199 to 2,629) |
| Paerdegat Basin | Coney Island, Apr 2021 to Mar 2022 | 57 | 1,446 (1,386 to 1,562) |
| Hudson River (Manhattan) | North River, May 2021 to Jan 2022 | 9 | 159 (54 to 271) |

`missed_summary.csv` has every waterbody and outage, with overflow volumes.

- **Stand-in gauges:** the one DEP used for that waterbody at other times, or else the closest.
- **Range:** the same swap was tried on every stretch of equal length when the real gauge worked. The range covers the middle 80% of the errors.
- **Check:** DEP sent a notice on 52 mornings when Coney Island Creek should have been listed. It was listed on none of them.
- **Volumes** use DEP's older coefficients. Rare storms such as Ida make up much of the total.
- **Second check:** DEP's annual report uses radar rain, so the broken gauge didn't affect it. For 2021 it gives 2,799 MG at the three waterbodies on the Coney Island gauge that have a formula. This estimate gives 2,396. For the Hudson River it is much too low: 473 MG against DEP's 1,263.

## Limits

- **Older overflow volumes are checked by year, not by storm.** DEP never published storm-by-storm volumes before July 2026.
- **DEP's gauges are often wrong.** They go dead, count rain twice, or read high for months. *Rules at the time* keeps those errors, because DEP's advisories did. *Today's rules* leaves out impossible readings and dead gauges, but keeps smaller errors.
- **Predictions, not measurements.** Neither the advisories nor the overflow volumes are measured.
- **Broken gauges.** When DEP judged a gauge faulty it used another one, and so does this project. The dates are in `data/model_config/dep_rain_decisions.csv`. The longest is September 2020 to May 2022, when Bowery Bay stood in for both Newtown Creek and Tallman Island. For North River in 2020 DEP didn't name the replacement; this project assumes Wards Island.
- **Outages DEP didn't flag** are left blank, because its notices showed those gauges reading zero. The longest were at North River (2021) and Coney Island (April 2021 to March 2022), so overflow totals for those years are undercounts.
- Advisories only cover rain. Pipe breaks and other dry-weather spills don't appear.

## What's here

| Path | Contents |
|---|---|
| `analysis/all_waterbody_episodes_at_the_time.csv` | Every advisory since May 2019 under DEP's rules at the time: start, end, hours |
| `analysis/all_waterbody_episodes.csv` | The same since 2018 under today's rules |
| `analysis/waterbody_summary_at_the_time.csv`, `waterbody_summary.csv` | One line per waterbody, for each history |
| `analysis/cso_storms.csv` | Estimated overflow for every storm since 2018, in million gallons |
| `analysis/cso_volume_by_year.csv` | Yearly overflow, with DEP's rain and with the cleaned rain |
| `analysis/outfalls/outfalls.csv` | All 415 sewer outfalls: location, and DEP's modeled overflows and gallons by year |
| `analysis/outfalls/dep_vs_project.csv` | This project's yearly overflow next to DEP's annual reports |
| `analysis/false_rain.csv` | Each false rain reading, why it was rejected and what the nearest gauges caught |
| `analysis/gauge_vs_neighbors.csv`, `silent_storms.csv` | Each gauge compared with its nearest neighbors, and storms a gauge missed |
| `analysis/rules_2019_2025_check.csv` | Every notice listing next to what the older rules give |
| `analysis/missed/` | Separate estimates for the gauge outages DEP didn't flag |
| `data/rain_history/` | **Raw rain:** hourly readings at DEP's 14 gauges since 2018, as DEP serves them |
| `data/rain_cleaned/` | **Cleaned rain:** the same hours, corrected, with every change in `corrections.csv` |
| `data/model_config/dep_rain_decisions.csv` | The gauges DEP swapped and the readings it threw out |
| `analysis/suspect_rain_vs_dep.csv` | Each doubtful reading, and whether DEP used it |
| `analysis/rain_vs_radar.csv`, `data/radar_rain/` | Both rain datasets next to the radar rain in DEP's reports |
| `data/advisory_log_*.csv` | DEP's live advisories, logged since July 2026 |
| `data/model_config/` | DEP's thresholds, coefficients and gauge for each waterbody, today and for 2019 to 2025 |
| `data/notify_nyc/` | DEP's public notices since May 2019, one row per waterbody listed |
| `sprtk/` | State sewage discharge reports, cleaned |

GitHub runs everything automatically: it logs DEP's live advisories several times a day, and updates the rain, history and site daily. The scripts are `scraper/`, `analysis/reconstruct_all.py`, `analysis/recover_2019_rules.py`, `analysis/rain_check.py`, `analysis/clean_rain.py`, `analysis/cso_volume_history.py`, `analysis/estimate_cso_volume.py` and `sprtk/`, each with notes at the top. The outfall tables and pictures (`analysis/outfalls/`, `analysis/figures/`) are run by hand when DEP files a new report.

## References

**The advisory system**
- [DEP: Waterbody Advisories](https://www.nyc.gov/site/dep/water/waterbody-advisories.page). DEP's own overview: based on 10 years of hourly modeled bacteria data and rainfall from its 14 gauges. Questions go to ltcp@dep.nyc.gov.
- [DEP: live advisory dashboard](https://nycwaterbodyadvisory.azurewebsites.net/). The source of the live advisories, thresholds, coefficients and gauge readings used here.
- [NYC Open Data: Notify NYC messages](https://data.cityofnewyork.us/Public-Safety/NYCEM-Emergency-Notifications/8vv7-7wx3). Advisory notices as they were sent, 2012 to September 2025. Some name the gauge and rainfall behind each advisory. The source of the older rules.

**DEP reports**
- [2021 CSO Best Management Practices annual report](https://www.nyc.gov/assets/dep/downloads/pdf/water/stormwater/spdes-bmp-cso-annual-report-2021.pdf) (PDF). Introduces the updated advisory system. Rainfall data and the 4-hour storm gap are on pages 96 to 98, and how DEP models overflow volumes on pages 99 to 107.
- Annual CSO reports as filed with the state, with the outfall tables used here: [2021](https://extapps.dec.ny.gov/data/IF/SPDES/NY0026131/Report.IndSPDES.NY0026131.2022-05-02.CSOAnnual2021_x.pdf), [2022](https://extapps.dec.ny.gov/data/IF/SPDES/NY0026131/Report.IndSPDES.NY0026131.2023-05-01.CSOAnnual2022_x.pdf), [2025](https://extapps.dec.ny.gov/data/IF/SPDES/NY0026131/Report.IndSPDES.NY0026131.2026-05-01.CSOAnnual2025_x.pdf) (large PDFs). Each also covers the year before. No 2023 report was found. PDF page 416 of the 2021 report explains the switch from gauges to radar rain.
- [InfoWorks Citywide Recalibration Report, 2012](https://www.nyc.gov/assets/dep/downloads/pdf/water/nyc-waterways/citywide-ltcp/infoworks-citywide-recalibration-report.pdf) (PDF). The sewer models behind DEP's overflow estimates.
- [Flushing Creek plan: public response summary, 2017](https://www.nyc.gov/assets/dep/downloads/pdf/water/nyc-waterways/flushing-creek/flushing-creek-ltcp-public-response.pdf) (PDF). Why DEP plans around JFK Airport's 2008 rainfall (pages 3 and 4).

**State records**
- [DEC: Sewage Pollution Right to Know](https://dec.ny.gov/environmental-protection/water/water-quality/sewage-pollution-right-to-know). Statewide discharge reports, including the spreadsheet cleaned in `sprtk/`.
- DEC overflow fact sheets, with yearly volumes for comparison: [Newtown Creek](https://dec.ny.gov/sites/default/files/2026-05/newtoncreek_cso_factsheet.pdf), [Flushing Creek](https://dec.ny.gov/sites/default/files/2025-10/flushingcreek_cso_fs.pdf), [Bronx River](https://dec.ny.gov/sites/default/files/2025-10/bronxriver_cso_fs.pdf) (PDFs).

DEP's previous advisory system (2019 to 2026) is described in [`analysis/README.md`](analysis/README.md).

This is an independent, personal project built from public data. It isn't affiliated with DEP or the state. Corrections are welcome.
