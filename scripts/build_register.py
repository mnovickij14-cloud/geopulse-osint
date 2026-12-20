"""Offline build: python scripts/build_register.py order.pdf ukr_admin_boundaries.geojson.zip"""
import json
import re
import sys
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import pymupdf
from shapely.geometry import shape
from shapely import to_geojson

EDITION = "2026-10-24"
DATES = ["2014-12-31", "2021-12-31", "2022-04-01", "2022-12-31",
         "2023-12-31", "2024-12-31", "2025-12-31", "2026-06-30", EDITION]
PATTERN = re.compile(r"(UA\d{17}) Тимчасово окупована Російською Федерацією територія України "
                     r"(\d\d\.\d\d\.\d{4})(?: (\d\d\.\d\d\.\d{4}))?")


def iso(day):
    return datetime.strptime(day, "%d.%m.%Y").date().isoformat()


def build(text, boundaries):
    records = PATTERN.findall(text)
    if not records or len(records) != text.count("Тимчасово окупована") or "№ 2291 від 24.10.2026" not in text:
        raise ValueError("Check edition and extraction before publishing.")
    intervals = defaultdict(list)
    for code, start, end in records:
        intervals[code[:9]].append((code, iso(start), iso(end) if end else "9999-12-31"))
    features = []
    matched = set()
    for f in boundaries:
        props = f["properties"]
        key = props["adm3_srcid"]
        if key not in intervals or key.endswith("00000"):
            continue
        if key in matched:
            raise ValueError(key)
        matched.add(key)
        counts = [len({code for code, a, b in intervals[key] if a <= day <= b}) for day in DATES]
        geometry = shape(f["geometry"]).simplify(.004, preserve_topology=True)
        features.append(dict(type="Feature", geometry=json.loads(to_geojson(geometry)),
                             properties=dict(name=props["adm3_name1"], code=key,
                                             area=props["area_sqkm"], counts=counts)))
    missing = sum(len(v) for k,v in intervals.items() if k not in matched)
    print(len(features), "communities,", missing, "unmatched records of", len(records), set(intervals)-matched)
    return dict(edition=EDITION, dates=DATES, unmatched=missing, features=features)


if __name__ == "__main__":
    with pymupdf.open(sys.argv[1]) as pdf:
        text = " ".join(" ".join(page.get_text().split()) for page in pdf)
    with zipfile.ZipFile(sys.argv[2]) as archive:
        data = build(text, json.loads(archive.read("ukr_admin3.geojson"))["features"])
    Path("frontend/register.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
