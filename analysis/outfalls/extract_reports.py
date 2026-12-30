"""
extract_reports.py — builds outfalls.csv: every sewer overflow outfall in New York City,
where it is, and how often and how much DEP says it overflowed each year.

Source: DEP's annual CSO reports to the state (DEC), for 2021, 2022 and 2025. Each
covers its own year and the one before. No 2023 report was found, and the
2017 to 2019 tables are scans too poor to read reliably.

These are MODELED numbers. DEP runs its InfoWorks sewer model with that year's rain
(from weather radar since 2020) to work out each outfall's overflows. It doesn't
meter the outfalls.

Where each year comes from:
  2021, 2022, 2024, 2025  the outfall forms (one table row per outfall)
  2020                    the summary table in the 2021 report. It stops
                          at Wards Island outfall 43, so 2020 is blank after that.
Bowery Bay outfall 6 is listed as an upper and a lower part in that table and as one
outfall in the forms; the parts are added. The 2021 form left out the lower part,
so 2021 also uses the table, and so 2022.

waterbody_group is this project's own assignment, from DEP's waterbody code where the
table gives one, otherwise from the receiving water and location. DEP doesn't publish
where one stretch of the East River ends and the next begins, so its stretches are
kept together, as are the two parts of Newtown Creek, Gowanus Canal and Hudson River.

Usage:  pip install pdfplumber pypdf; needs pdftotext (poppler)
        python analysis/outfalls/extract_reports.py FOLDER
        FOLDER holds the PDFs; any that are missing are downloaded from DEC.
Writes: analysis/outfalls/outfalls.csv
Run by hand when DEP files a new report (each May).
"""
import io
import logging
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
import pdfplumber
from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
DEC = "https://extapps.dec.ny.gov/data/IF/SPDES/NY0026131/Report.IndSPDES.NY0026131."
REPORTS = {2021: "2022-05-02.CSOAnnual2021_x.pdf",
           2022: "2023-05-01.CSOAnnual2022_x.pdf",
           2025: "2026-05-01.CSOAnnual2025_x.pdf"}
FORM_PAGES_2022 = slice(255, 385)     # the outfall forms
TABLE_PAGES = {2021: (539, 546), 2022: (210, 217)}   # the summary table

PLANTS = {"26": "26th Ward", "BB": "Bowery Bay", "CI": "Coney Island",
          "HP": "Hunts Point", "JA": "Jamaica", "NC": "Newtown Creek",
          "NR": "North River", "OH": "Owls Head", "PR": "Port Richmond",
          "RH": "Red Hook", "TI": "Tallman Island", "WI": "Wards Island"}
SPELLINGS = {"26W": "26", "JAM": "JA", "NCB": "NC", "NCM": "NC", "NCQ": "NC",
             "WIB": "WI", "WIM": "WI", "0H": "OH"}
CODES = {"AC": "Alley Creek", "FC": "Flushing Creek", "FB": "Flushing Bay",
         "WC": "Westchester Creek", "HR": "Hutchinson River, Lower",
         "GC": "Gowanus Canal (both parts)", "NC": "Newtown Creek (both parts)",
         "BR": "Bronx River, Lower", "TB": "Thurston Basin"}
WATERS = {"FLUSHING CREEK": "Flushing Creek", "BERGEN BASIN": "Bergen Basin",
          "THURSTON BASIN": "Thurston Basin", "BOWERY BAY": "Bowery Bay",
          "BRONX RIVER": "Bronx River, Lower", "HARLEM RIVER": "Harlem River",
          "SPUYTEN DUYVIL CREEK": "Harlem River", "PAERDEGAT BASIN": "Paerdegat Basin",
          "HUDSON RIVER": "Hudson River (both parts)", "GRAVESEND BAY": "Gravesend Bay",
          "CONEY ISLAND CREEK": "Coney Island Creek", "KILL VAN KULL": "Kill Van Kull",
          "UPPER NEW YORK BAY": "Upper New York Bay",
          "EASTCHESTER BAY": "Eastchester Bay", "LAGOON": "Eastchester Bay",
          "GOWANUS CANAL": "Gowanus Canal (both parts)",
          "GOWANUS BAY": "Gowanus Canal (both parts)",
          "PUGSLEY'S CREEK": "Westchester Creek",
          **{w: "Newtown Creek (both parts)" for w in
             ("NEWTOWN CREEK", "DUTCH KILLS", "ENGLISH KILLS", "MASPETH CREEK",
              "WHALE CREEK")},
          **{w: "" for w in ("LITTLE NECK BAY", "GRASSY BAY", "ROCKAWAY INLET")}}
BY_NAME = {"26-003": "Fresh Creek", "26-004": "Hendrix Creek",
           "26-001": "Hendrix Creek", "26-005": "Spring Creek",
           "BB-041": "East River (all stretches)"}      # Luyster Creek


def number(text):
    return pd.to_numeric(re.sub(r"[,<\s]", "", str(text or "")), errors="coerce")


def tidy(name):
    """One spelling per outfall: 'NCB-014' -> 'NC-014', 'JAM03A' -> 'JA-003A'."""
    name = re.sub(r"[\s_]", "", str(name).upper())
    m = re.match(r"(26W?|0H|[A-Z]+)-?(\d{2,3})([A-Z]*)$", name)
    if not m:
        return name
    return f"{SPELLINGS.get(m[1], m[1])}-{int(m[2]):03d}{m[3]}"


def fetch(folder, year):
    path = folder / REPORTS[year]
    if not path.exists():
        print("Downloading", DEC + REPORTS[year])
        urllib.request.urlretrieve(DEC + REPORTS[year], path)
    return path


def forms(pages, before, year):
    """Outfall rows from the state form: 15 columns, one row per outfall."""
    rows = []
    for page in pages:
        for table in page.extract_tables():
            for r in table:
                r = [re.sub(r"\s+", " ", str(c or "")).strip() for c in r]
                if len(r) < 14 or not re.match(r"[A-Z0-9]{2,4}[- ]?\d", r[0]):
                    continue
                rows.append({"outfall": tidy(r[0]), "lat": number(r[1]),
                             "lon": number(r[2]), "water": r[3].upper(),
                             f"overflows_{before}": number(r[9]),
                             f"overflows_{year}": number(r[10]),
                             f"mg_{before}": number(r[12]), f"mg_{year}": number(r[13])})
    return pd.DataFrame(rows).drop_duplicates("outfall").set_index("outfall")


def table(path, first, last, before, year):
    """The report's summary table, read from the position of each number."""
    text = subprocess.run(["pdftotext", "-layout", "-f", str(first), "-l", str(last),
                           str(path), "-"], capture_output=True, text=True).stdout
    names = "|".join(PLANTS.values())
    rows = []
    for page in text.replace("\u2010", "-").split("\f"):
        found = []
        for line in page.split("\n"):
            m = re.match(rf"\s*({names})\s+(?:([A-Z]{{2}})\s+)?([A-Z0-9]{{2,3}}-\d{{3}}"
                         rf"\s?[A-Z]?|Tank Bypass|Tank Overflow)(?=\s{{2,}}|$)(.*)", line)
            if m:
                # Leave out the plant's yearly flow, printed on some rows.
                cells = [(x[0], m.start(4) + (x.start() + x.end()) / 2)
                         for x in re.finditer(r"NA|[\d,.]+", m[4])
                         if x[0] == "NA" or float(x[0].replace(",", "")) < 9000]
                found.append((m[2], m[3].strip(), cells))
        full = [[x for _, x in c] for _, _, c in found if len(c) == 6]
        if not full:
            continue
        columns = np.median(np.array(full), axis=0)
        for code, name, cells in found:
            got = [np.nan] * 6
            for i, (value, x) in enumerate(cells):
                at = i if len(cells) == 6 else int(np.argmin(abs(columns - x)))
                got[at] = number(value)
            rows.append(dict(outfall=name if "Tank" in name else tidy(name), code=code,
                             **{f"overflows_{before}": got[2], f"mg_{before}": got[3],
                                f"overflows_{year}": got[4], f"mg_{year}": got[5]}))
    return pd.DataFrame(rows).set_index("outfall")


def group(r):
    if r.name in BY_NAME:
        return BY_NAME[r.name]
    if r.water in ("FLUSHING CREEK", "BERGEN BASIN"):
        return WATERS[r.water]
    if r.code in CODES and r.water != "LITTLE NECK BAY":
        return CODES[r.code]
    if "KILL VAN KULL" in r.water:
        return "Kill Van Kull"
    return WATERS.get(r.water, "East River (all stretches)")


def main():
    logging.disable(logging.CRITICAL)
    folder = Path(sys.argv[1])
    paths = {y: fetch(folder, y) for y in REPORTS}
    # The 2025 report is a PDF with the plants' forms attached inside it.
    attached = PdfReader(paths[2025]).attachments
    late = []
    for name in sorted(attached):
        if "nForm" in name:
            with pdfplumber.open(io.BytesIO(attached[name][0])) as pdf:
                late.append(forms(pdf.pages, 2024, 2025))
    late = pd.concat(late)
    with pdfplumber.open(paths[2022]) as pdf:
        early = forms(pdf.pages[FORM_PAGES_2022], 2021, 2022)
    first = table(paths[2021], *TABLE_PAGES[2021], 2020, 2021)
    second = table(paths[2022], *TABLE_PAGES[2022], 2021, 2022)

    place = ["lat", "lon", "water"]
    out = late.combine_first(early)
    out[place] = late[place].combine_first(early[place])
    out["code"] = first.code.dropna().groupby(level=0).first()
    for q in ("overflows", "mg"):
        out[f"{q}_2020"] = first[f"{q}_2020"]
        parts = [t.loc[["BB-006L", "BB-006U"], f"{q}_{y}"] for t, y in
                 ((first, 2020), (first, 2021), (second, 2022))]
        for y, p in zip((2020, 2021, 2022), parts):
            out.loc["BB-006", f"{q}_{y}"] = p.sum() if q == "mg" else p.max()
    out["note"] = ""
    openings = [f"CI-008{x}" for x in "ABCD"]
    out.loc[openings, "overflows_2020"] = first.loc["Tank Overflow", "overflows_2020"]
    out.loc[openings, "mg_2020"] = first.loc["Tank Overflow", "mg_2020"] / 4
    out.loc[openings, "note"] = "One of four openings of the Paerdegat tank"
    out.loc["CI-004", ["overflows_2020", "mg_2020"]] = first.loc[
        "Tank Bypass", ["overflows_2020", "mg_2020"]].to_list()
    out.loc["CI-004", "note"] = "2020 is the tank's whole bypass (CI-004 to CI-006)"
    out["waterbody_group"] = out.apply(group, axis=1)
    out["plant"] = [PLANTS[k[:2]] for k in out.index]
    out["receiving_water"] = (out.water.str.replace(r"^(KILL VAN KULL)+$", "KILL VAN KULL",
                                                    regex=True)
                              .str.title().str.replace("'S", "'s"))
    years = (2020, 2021, 2022, 2024, 2025)
    columns = ["plant", "waterbody_group", "receiving_water", "lat", "lon",
               *[f"overflows_{y}" for y in years], *[f"mg_{y}" for y in years], "note"]
    out = out.sort_index()
    out[columns].to_csv(HERE / "outfalls.csv", index_label="outfall")
    print(f"Wrote outfalls.csv: {len(out)} outfalls")
    print(out[[f"mg_{y}" for y in years]].sum().round().to_string())


if __name__ == "__main__":
    main()
