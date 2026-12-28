# NYC Waterbody Advisory History

When it rains, sewage can overflow into New York City's creeks, rivers and bays, and the Department of Environmental Protection (DEP) issues advisories against touching the water. This project shows how often that has happened at each of the city's 45 waterbodies since 2018.

- **[Advisory page](https://michaeledwardescobar.github.io/nycdep-waterbody-advisory/)**: status at the last check, history and citywide rank for each waterbody
- **[Rainfall map](https://michaeledwardescobar.github.io/nycdep-waterbody-advisory/rainfall.html)**: rain at DEP's 14 gauges over any period

## What it shows

Share of time under advisory, as of December 2026:

| | DEP's rules at the time, since May 2019 | Today's rules, since 2018 |
|---|---|---|
| Upper Newtown Creek | 33% | 28% |
| Lower Bronx River | 32% | 33% |
| Lower Newtown Creek | 32% | 18% |
| Coney Island Creek | 30% | 38% |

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

| Period | Rules | Source |
|---|---|---|
| Before May 2019 | 12-hour blocks for about 16 waterbodies | Seen in old notices, not rebuilt here |
| May 2019 to September 2025 | Same formula, different numbers. Many waterbodies needed less rain | Worked out from 446 public notices, for 36 waterbodies |
| By June 26, 2026 | Today's *a* and *b*, in DEP's old system | DEP's old system on its last day |
| Since June 26, 2026 | Today's rules | DEP's live system |

The exact date of the change isn't known, because the public notices end on September 10, 2025. This project switches rules the next day. The older rules are in `data/model_config/rules_2019_2025.csv`. The other 9 waterbodies appear in too few notices to work out their older rules.

### Sewer overflow volumes

DEP also estimates overflow volume, in million gallons, for 32 waterbodies:

*volume = a + b·D + c·T + d·D² + e·T² + f·D·T*

*D* is the storm's rainfall in inches, *T* is its duration in hours, and *a* to *f* are DEP's coefficients for each waterbody. Here, rain no more than 4 hours apart is one storm. The advisory page shows the estimated volume for each year.

## How we know it's right

- **Today's rules, against DEP's live system:** both formulas have been checked against everything DEP has served since July 7, 2026. All advisory values (more than 49,000) and all 2,240 overflow volumes match. The advisory check repeats daily.
- **Older rules, against DEP's notices (May 2019 to September 2025):** they agree on whether a waterbody was listed 95% of the time. End times match exactly 71% of the time, and within an hour 86%.
- **Rules at the time, against state records:** DEP reports citywide sewer overflows to New York State. From January 2021 to November 2026, 581 of 590 reporting days (98%) had a modeled advisory. Today's rules give 576. Of the other 9, two were pipe breaks and seven had 0.2 inches of rain or less.

## Limits

- **Older overflow volumes are unchecked.** They use the coefficients in DEP's old settings table, but DEP never published volumes to compare them with.
- **Predictions, not measurements.** Neither the advisories nor the overflow volumes are measured.
- **Broken gauges.** A dead gauge looks like dry weather, so each is checked against the other 13. When Newtown Creek's and Tallman Island's gauges failed, DEP used Bowery Bay's, and so does this project. For North River in 2020, DEP said it used the next closest gauge without naming it; this project assumes Wards Island. Other long outages are left blank, because DEP's notices showed those gauges reading zero. The longest were at North River (2021) and Coney Island (April 2021 to March 2022), so overflow totals for those years are undercounts. Outages of a few days aren't corrected.
- Advisories only cover rain. Pipe breaks and other dry-weather spills don't appear.

## What's here

| Path | Contents |
|---|---|
| `analysis/all_waterbody_episodes_at_the_time.csv` | Every advisory since May 2019 under DEP's rules at the time: start, end, hours |
| `analysis/all_waterbody_episodes.csv` | The same since 2018 under today's rules |
| `analysis/waterbody_summary_at_the_time.csv`, `waterbody_summary.csv` | One line per waterbody, for each history |
| `analysis/cso_storms.csv` | Estimated overflow for every storm since 2018, in million gallons |
| `analysis/cso_volume_by_year.csv` | Yearly overflow, with the share of the year that has rain data |
| `data/rain_history/` | Hourly rain at DEP's 14 gauges since 2018 |
| `data/advisory_log_*.csv` | DEP's live advisories, logged since July 2026 |
| `data/model_config/` | DEP's thresholds, coefficients and gauge for each waterbody, today and for 2019 to 2025 |
| `data/notify_nyc/` | DEP's public notices since May 2019, one row per waterbody listed |
| `sprtk/` | State sewage discharge reports, cleaned |

GitHub runs everything automatically: it logs DEP's live advisories several times a day, and updates the rain, history and site daily. The scripts are `scraper/`, `analysis/reconstruct_all.py`, `analysis/recover_2019_rules.py`, `analysis/cso_volume_history.py`, `analysis/estimate_cso_volume.py` and `sprtk/`, each with notes at the top.

## References

**The advisory system**
- [DEP: Waterbody Advisories](https://www.nyc.gov/site/dep/water/waterbody-advisories.page). DEP's own overview: based on 10 years of hourly modeled bacteria data and rainfall from its 14 gauges. Questions go to ltcp@dep.nyc.gov.
- [DEP: live advisory dashboard](https://nycwaterbodyadvisory.azurewebsites.net/). The source of the live advisories, thresholds, coefficients and gauge readings used here.
- [NYC Open Data: Notify NYC messages](https://data.cityofnewyork.us/Public-Safety/NYCEM-Emergency-Notifications/8vv7-7wx3). Advisory notices as they were sent, 2012 to September 2025. Some name the gauge and rainfall behind each advisory. The source of the older rules.

**DEP reports**
- [2021 CSO Best Management Practices annual report](https://www.nyc.gov/assets/dep/downloads/pdf/water/stormwater/spdes-bmp-cso-annual-report-2021.pdf) (PDF). Introduces the updated advisory system. Rainfall data and the 4-hour storm gap are on pages 96 to 98, and how DEP models overflow volumes on pages 99 to 107.
- [InfoWorks Citywide Recalibration Report, 2012](https://www.nyc.gov/assets/dep/downloads/pdf/water/nyc-waterways/citywide-ltcp/infoworks-citywide-recalibration-report.pdf) (PDF). The sewer models behind DEP's overflow estimates.
- [Flushing Creek plan: public response summary, 2017](https://www.nyc.gov/assets/dep/downloads/pdf/water/nyc-waterways/flushing-creek/flushing-creek-ltcp-public-response.pdf) (PDF). Why DEP plans around JFK Airport's 2008 rainfall (pages 3 and 4).

**State records**
- [DEC: Sewage Pollution Right to Know](https://dec.ny.gov/environmental-protection/water/water-quality/sewage-pollution-right-to-know). Statewide discharge reports, including the spreadsheet cleaned in `sprtk/`.
- DEC overflow fact sheets, with yearly volumes for comparison: [Newtown Creek](https://dec.ny.gov/sites/default/files/2026-05/newtoncreek_cso_factsheet.pdf), [Flushing Creek](https://dec.ny.gov/sites/default/files/2025-10/flushingcreek_cso_fs.pdf), [Bronx River](https://dec.ny.gov/sites/default/files/2025-10/bronxriver_cso_fs.pdf) (PDFs).

DEP's previous advisory system (2019 to 2026) is described in [`analysis/README.md`](analysis/README.md).

This is an independent, personal project built from public data. It isn't affiliated with DEP or the state. Corrections are welcome.
