"""Reproduce a verified NASA Earthdata catalog example without an account."""

import json
from decimal import Decimal
from hashlib import sha256
from statistics import mean, median
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


CMR = "https://cmr.earthdata.nasa.gov/search"
TESVIS = "https://modis.ornl.gov/rst/api/v1/MOD16A2GF/subset"
COLLECTION = "C2565791021-LPCLOUD"
GRANULE = "G2599187444-LPCLOUD"
COMPOSITE, TILE, PROCESSING_STAMP = "A2020185", "h10v04", "2021022111338"
NATIVE_ID = f"MOD16A2GF.{COMPOSITE}.{TILE}.061.{PROCESSING_STAMP}"
LATITUDE, LONGITUDE = 40.448, -104.637
QUERY = {
    "latitude": LATITUDE, "longitude": LONGITUDE, "startDate": COMPOSITE,
    "endDate": COMPOSITE, "kmAboveBelow": 1, "kmLeftRight": 1,
}
GEOMETRY = ("xllcorner", "yllcorner", "cellsize", "nrows", "ncols", "latitude", "longitude")
RESPONSE_LIMIT = 256 * 1024


def fetch_json(base, params, *, cmr=False):
    url = f"{base}?{urlencode(params)}"
    headers = {"Accept": "application/json", "User-Agent": "STEM2Connect NASA example"}
    if cmr:
        headers["Client-Id"] = "stem2connect-local-dataset-check"
    with urlopen(Request(url, headers=headers), timeout=25) as response:
        raw = response.read(RESPONSE_LIMIT + 1)
    if len(raw) > RESPONSE_LIMIT:
        raise ValueError(f"Response exceeds 256 KiB from {base}")
    return json.loads(raw), {"url": url, "sha256": sha256(raw).hexdigest()}


def catalog_record(kind, concept_id):
    value, receipt = fetch_json(f"{CMR}/{kind}.umm_json", {"concept_id": concept_id}, cmr=True)
    [record] = value["items"]
    if record["meta"]["concept-id"] != concept_id:
        raise ValueError(f"Unexpected CMR {kind} record")
    return record, receipt


def evapotranspiration(raw_et, raw_qa, scale):
    values = []
    invalid = poor_quality = 0
    for raw, qa in zip(raw_et, raw_qa, strict=True):
        if type(raw) is not int or not -32767 <= raw <= 32700:
            invalid += 1
            continue
        # Bit 0 set is poor MODLAND quality. Bits 5–7 equal 0 for best SCF quality.
        if type(qa) is not int or not 0 <= qa <= 254 or qa & 1 or qa >> 5:
            poor_quality += 1
            continue
        values.append(Decimal(raw) * scale)
    if not values:
        raise ValueError("No ET cells passed the validity and quality filters")
    return values, invalid, poor_quality


def analyze():
    collection, collection_receipt = catalog_record("collections", COLLECTION)
    granule, granule_receipt = catalog_record("granules", GRANULE)
    product = collection["umm"]
    if (product["ShortName"], product["Version"]) != ("MOD16A2GF", "061"):
        raise ValueError("Unexpected NASA product or version")
    if granule["meta"]["native-id"] != NATIVE_ID:
        raise ValueError("Unexpected NASA granule date, tile, or processing stamp")
    data_url = next(link["URL"] for link in granule["umm"]["RelatedUrls"] if link["Type"] == "GET DATA")
    if f"/MOD16A2GF.061/{NATIVE_ID}/" not in urlsplit(data_url).path:
        raise ValueError("The CMR data link does not match the selected granule")

    et, et_receipt = fetch_json(TESVIS, {**QUERY, "band": "ET_500m"})
    qa, qa_receipt = fetch_json(TESVIS, {**QUERY, "band": "ET_QC_500m"})
    if any(et[key] != qa[key] for key in GEOMETRY):
        raise ValueError("ET and QA raster geometries differ")
    if (et["latitude"], et["longitude"], et["nrows"], et["ncols"]) != (LATITUDE, LONGITUDE, 5, 5):
        raise ValueError("Unexpected subset location or dimensions")
    scale = Decimal(str(et["scale"]))
    if (et["band"], qa["band"], et["units"], scale) != ("ET_500m", "ET_QC_500m", "kg/m^2/8day", Decimal("0.1")):
        raise ValueError("Unexpected band names, units, or scale")
    [et_band], [qa_band] = et["subset"], qa["subset"]
    for band in (et_band, qa_band):
        if (band["modis_date"], band["calendar_date"], band["tile"], band["proc_date"]) != (
            COMPOSITE, "2020-07-03", TILE, PROCESSING_STAMP,
        ) or len(band["data"]) != 25:
            raise ValueError("The ORNL band does not match the selected granule")

    values, invalid, poor_quality = evapotranspiration(et_band["data"], qa_band["data"], scale)
    return {
        "collection": COLLECTION, "granule": GRANULE, "doi": "10.5067/MODIS/MOD16A2GF.061",
        "title": product["EntryTitle"], "native_granule": NATIVE_ID,
        "composite_period": granule["umm"]["TemporalExtent"]["RangeDateTime"],
        "scope": "25 adjacent satellite-model pixels near Greeley, Colorado, with no crop mask",
        "units": "kg/m² per eight-day composite (equivalent to mm of water)",
        "valid_cells": len(values), "invalid_cells": invalid, "quality_exclusions": poor_quality,
        "mean": str(mean(values)), "median": str(median(values)), "range": [str(min(values)), str(max(values))],
        "inputs": {"collection": collection_receipt, "granule": granule_receipt,
                   "evapotranspiration": et_receipt, "quality": qa_receipt},
    }


if __name__ == "__main__":
    print(json.dumps(analyze(), indent=2, ensure_ascii=True))
