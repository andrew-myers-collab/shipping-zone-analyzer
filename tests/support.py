"""Shared test data: rates, centroids and a clean shipment row."""
import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shipping_zone_analyzer import core  # noqa: E402

SAMPLES = ROOT / "samples"
RATES = json.loads("""{"bands_miles":[150,300,600,1000,1400,1800,2400],"first_zone":2,
 "dim_divisor":139,"fuel_pct":0.12,"residential_usd":4.50,"das_usd":3.25,
 "addl_handling_usd":18.00,"addl_weight_lb":50,"addl_longest_in":48,
 "das_dest":["D05","D08"],
 "ground_days":{"2":1,"3":2,"4":3,"5":4,"6":5,"7":5,"8":6,"9":7},
 "service_days":{"EXPRESS2":2,"OVERNIGHT":1}}""", parse_float=Decimal)
CENTS = {"H00": (40.0, -90.0), "D02": (39.0, -90.0), "D04": (34.0, -90.0),
         "D05": (30.0, -90.0), "D09": (0.0, -90.0)}

CLEAN = {
    "tracking": "T0000001", "ship_date": "2026-10-05", "service": "GROUND",
    "origin": "H00", "dest": "D04", "weight_lb": "12.4", "length_in": "14",
    "width_in": "10", "height_in": "8", "residential": "N",
    "billed_weight_lb": "13", "billed_zone": "4", "base_usd": "11.80",
    "fuel_usd": "1.42", "residential_usd": "0.00", "das_usd": "0.00",
    "addl_handling_usd": "0.00", "other_usd": "0.00", "total_usd": "13.22",
    "transit_days": "3",
}


def raw(**over):
    return {**CLEAN, **over}


def ship(**over):
    return core.parse_row(raw(**over), 1)


def rule_ids(**over):
    return [f.rule for f in core.check_row(ship(**over), RATES, CENTS)]


def write_shipments(path, rows):
    import csv
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=core.COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
