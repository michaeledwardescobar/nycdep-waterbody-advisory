# NYC Waterbody Advisory History

When it rains, sewage can overflow into New York City's creeks, rivers and bays, and the Department of Environmental Protection (DEP) issues advisories against touching the water. This project shows how often that has happened at each of the city's 45 waterbodies since 2018.

- **[Advisory page](https://michaeledwardescobar.github.io/nycdep-waterbody-advisory/)**: status at the last check, history and citywide rank for each waterbody
- **[Rainfall map](https://michaeledwardescobar.github.io/nycdep-waterbody-advisory/rainfall.html)**: rain at DEP's 14 gauges over any period

## What it shows

As of December 2026:

| | Time under advisory since 2018 |
|---|---|
| Coney Island Creek (highest) | 38% |
| Upper Newtown Creek | 28% |
| Western Long Island Sound (lowest) | 0.2% |

Upper Newtown Creek has about 41 advisories a year, typically lasting about two days. All 45 are ranked on the advisory page and in `analysis/waterbody_summary.csv`.

## Why it exists

DEP's [dashboard](https://nycwaterbodyadvisory.azurewebsites.net/) shows only current advisories. Past notices survive as free-text messages in the city's [Notify NYC archive](https://data.cityofnewyork.us/Public-Safety/NYCEM-Emergency-Notifications/8vv7-7wx3), which are hard to compare or count. This project rebuilds the history as data.

## How it works

DEP doesn't test the water before issuing an advisory. It uses rainfall and a formula, and this project applies the same rules to DEP's own hourly gauge records.

1. **Storm:** rain readings no more than 6 hours apart count as one storm.
2. **Start:** an advisory begins when the storm's total reaches the waterbody's threshold (0.05 to 2 inches), with more than 0.05 inches in its wettest hour.
3. **End:** the advisory runs *a × depth^b* hours past the last rain, rounded up. Each waterbody has its own *a* and *b*. At Upper Newtown Creek, 1 inch of rain means about 50 hours.

DEP rounds storm totals to a hundredth of an inch and looks back 7 days.

### Sewer overflow volumes

DEP also estimates overflow volume, in million gallons, for 32 waterbodies:

*volume = a + b·D + c·T + d·D² + e·T² + f·D·T*

*D* is the storm's rainfall in inches, *T* is its duration in hours, and *a* to *f* are DEP's coefficients for each waterbody. Here, rain no more than 4 hours apart is one storm. The advisory page shows the estimated volume for each year.

## How we know it's right

- **Against DEP's live system:** both formulas have been checked against everything DEP has served since July 7, 2026. All advisory values (more than 49,000) and all 2,240 overflow volumes match. The advisory check repeats daily.
- **Against state records:** DEP reports citywide sewer overflows to New York State. From January 2021 to November 2025, 486 of 500 reporting days (97%) had a modeled advisory. Of the other 14, two were pipe breaks and 12 had only light rain, partly because DEP's older rules were triggered by less rain at some waterbodies.

## Limits

- **Current rules throughout.** DEP changed its thresholds and formulas on June 26, 2026. This history applies today's rules to every year, so it differs from what DEP posted before then. Nothing before July 2026 has been checked against DEP's live output.
- **Predictions, not measurements.** Neither the advisories nor the overflow volumes are measured.
- **Broken gauges.** A dead gauge looks like dry weather, so each is checked against the other 13. When Newtown Creek's and Tallman Island's gauges failed, DEP used Bowery Bay's, and so does this project. Other outages are left blank. The longest were at North River (2020 to 2021) and Coney Island (April 2021 to March 2022), so overflow totals for those years are undercounts.
- Advisories only cover rain. Pipe breaks and other dry-weather spills don't appear.

## What's here

| Path | Contents |
|---|---|
| `analysis/all_waterbody_episodes.csv` | Every advisory since 2018: start, end, hours |
| `analysis/waterbody_summary.csv` | One line per waterbody |
| `analysis/cso_storms.csv` | Estimated overflow for every storm since 2018, in million gallons |
| `analysis/cso_volume_by_year.csv` | Yearly overflow, with the share of the year that has rain data |
| `data/rain_history/` | Hourly rain at DEP's 14 gauges since 2018 |
| `data/advisory_log_*.csv` | DEP's live advisories, logged since July 2026 |
| `data/model_config/` | DEP's thresholds, coefficients and gauge for each waterbody |
| `sprtk/` | State sewage discharge reports, cleaned |

GitHub runs everything automatically: it logs DEP's live advisories several times a day, and updates the rain, history and site daily. The scripts are `scraper/`, `analysis/reconstruct_all.py`, `analysis/cso_volume_history.py`, `analysis/estimate_cso_volume.py` and `sprtk/`, each with notes at the top.

## References

**The advisory system**
- [DEP: Waterbody Advisories](https://www.nyc.gov/site/dep/water/waterbody-advisories.page). DEP's own overview: based on 10 years of hourly modeled bacteria data and rainfall from its 14 gauges. Questions go to ltcp@dep.nyc.gov.
- [DEP: live advisory dashboard](https://nycwaterbodyadvisory.azurewebsites.net/). The source of the live advisories, thresholds, coefficients and gauge readings used here.
- [NYC Open Data: Notify NYC messages](https://data.cityofnewyork.us/Public-Safety/NYCEM-Emergency-Notifications/8vv7-7wx3). Advisory notices as they were sent, 2012 to September 2025. Some name the gauge and rainfall behind each advisory.

**DEP reports**
- [2021 CSO Best Management Practices annual report](https://www.nyc.gov/assets/dep/downloads/pdf/water/stormwater/spdes-bmp-cso-annual-report-2021.pdf) (PDF). Introduces the updated advisory system. Rainfall data and the 4-hour storm gap are on pages 96 to 98, and how DEP models overflow volumes on pages 99 to 107.
- [InfoWorks Citywide Recalibration Report, 2012](https://www.nyc.gov/assets/dep/downloads/pdf/water/nyc-waterways/citywide-ltcp/infoworks-citywide-recalibration-report.pdf) (PDF). The sewer models behind DEP's overflow estimates.
- [Flushing Creek plan: public response summary, 2017](https://www.nyc.gov/assets/dep/downloads/pdf/water/nyc-waterways/flushing-creek/flushing-creek-ltcp-public-response.pdf) (PDF). Why DEP plans around JFK Airport's 2008 rainfall (pages 3 and 4).

**State records**
- [DEC: Sewage Pollution Right to Know](https://dec.ny.gov/environmental-protection/water/water-quality/sewage-pollution-right-to-know). Statewide discharge reports, including the spreadsheet cleaned in `sprtk/`.
- DEC overflow fact sheets, with yearly volumes for comparison: [Newtown Creek](https://dec.ny.gov/sites/default/files/2026-05/newtoncreek_cso_factsheet.pdf), [Flushing Creek](https://dec.ny.gov/sites/default/files/2025-10/flushingcreek_cso_fs.pdf), [Bronx River](https://dec.ny.gov/sites/default/files/2025-10/bronxriver_cso_fs.pdf) (PDFs).

DEP's previous advisory system (2019 to 2026) is described in [`analysis/README.md`](analysis/README.md).

This is an independent, personal project built from public data. It isn't affiliated with DEP or the state. Corrections are welcome.
