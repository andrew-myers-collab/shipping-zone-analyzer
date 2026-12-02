"""Zone, weight, surcharge and rule logic. All money uses Decimal."""
import csv
import json
import math
from collections import namedtuple
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from fractions import Fraction

CENT = Decimal("0.01")
EARTH_RADIUS_MI = 3958.8
SERVICES = ("GROUND", "EXPRESS2", "OVERNIGHT")
RULES = ("ZONE001", "WT001", "WT002", "SUR001", "SUR002", "SUR003",
         "SUR004", "DUP001", "SVC001", "SVC002")
COLUMNS = ("tracking,ship_date,service,origin,dest,weight_lb,length_in,"
           "width_in,height_in,residential,billed_weight_lb,billed_zone,"
           "base_usd,fuel_usd,residential_usd,das_usd,addl_handling_usd,"
           "other_usd,total_usd,transit_days").split(",")
RATE_KEYS = ("bands_miles first_zone dim_divisor fuel_pct residential_usd "
             "das_usd addl_handling_usd addl_weight_lb addl_longest_in "
             "das_dest ground_days service_days").split()

Finding = namedtuple("Finding", "tracking rule message impact")


class SchemaError(ValueError):
    """A schema problem. The text starts with the SCHEMA code."""

    def __init__(self, code, text):
        super().__init__(f"{code} {text}")
        self.code = code


@dataclass
class Shipment:
    tracking: str
    ship_date: date
    service: str
    origin: str
    dest: str
    weight: Decimal
    length: Decimal
    width: Decimal
    height: Decimal
    residential: bool
    billed_weight: Decimal
    billed_zone: int
    base: Decimal
    fuel: Decimal
    res: Decimal
    das: Decimal
    addl: Decimal
    other: Decimal
    total: Decimal
    transit_days: int


# ---------- money ----------

def money(x):
    """Round to 2 places, half up."""
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def fuel_for(rates, base, res, das, addl):
    return money(rates["fuel_pct"] * (base + res + das + addl))


# ---------- zone ----------

def miles_between(a, b):
    """Great-circle miles between two (lat, lon) pairs (haversine)."""
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def zone_for_miles(miles, rates):
    for i, edge in enumerate(rates["bands_miles"]):
        if miles <= edge:
            return rates["first_zone"] + i
    return rates["first_zone"] + len(rates["bands_miles"])


def zone_for(origin, dest, rates, cents):
    """Return (miles, zone). Raise KeyError for an unknown code."""
    miles = miles_between(cents[origin], cents[dest])
    return miles, zone_for_miles(miles, rates)


def zone_list(rates):
    first = rates["first_zone"]
    return list(range(first, first + len(rates["bands_miles"]) + 1))


# ---------- weight and surcharge triggers ----------

def actual_ceil(weight):
    """Round up to whole pounds, using integer tenths."""
    tenths = int((weight * 10).to_integral_value(ROUND_HALF_UP))
    return -(-tenths // 10)


def dim_ceil(length, width, height, divisor):
    """Round up the dimensional weight exactly."""
    return math.ceil(Fraction(length) * Fraction(width) * Fraction(height)
                     / divisor)


def billed_weight_for(weight, length, width, height, rates):
    return max(actual_ceil(weight),
               dim_ceil(length, width, height, rates["dim_divisor"]))


def expected_weight(s, rates):
    return billed_weight_for(s.weight, s.length, s.width, s.height, rates)


def needs_addl(weight, length, width, height, rates):
    return (weight > rates["addl_weight_lb"]
            or max(length, width, height) > rates["addl_longest_in"])


def triggers(s, rates):
    """Return (residential, das, additional handling) trigger flags."""
    return (s.residential, s.dest in rates["das_dest"],
            needs_addl(s.weight, s.length, s.width, s.height, rates))


# ---------- rules ----------

def check_row(s, rates, cents):
    """Return all findings for one row, except DUP001."""
    out = []

    def add(rule, text, impact):
        out.append(Finding(s.tracking, rule, text, money(impact)))

    miles, zone = zone_for(s.origin, s.dest, rates, cents)
    if s.billed_zone != zone:
        add("ZONE001", f"billed zone {s.billed_zone}, computed {zone}", 0)

    want = expected_weight(s, rates)
    if s.billed_weight < want:
        add("WT001", f"billed {s.billed_weight} lb, expected {want} (under-billed)", 0)
    elif s.billed_weight > want:
        add("WT002", f"billed {s.billed_weight} lb, expected {want} (over-billed)", 0)

    fees = (rates["residential_usd"], rates["das_usd"], rates["addl_handling_usd"])
    billed = (s.res, s.das, s.addl)
    names = ("residential", "DAS", "additional handling")
    flags = triggers(s, rates)
    for name, amount, flag in zip(names, billed, flags):
        if amount > 0 and not flag:
            add("SUR001", f"{name} {amount} billed with no trigger", amount)
    for name, amount, flag, fee in zip(names, billed, flags, fees):
        if flag and amount == 0:
            add("SUR002", f"{name} trigger present, charge is 0", -fee)

    fuel = fuel_for(rates, s.base, s.res, s.das, s.addl)
    if abs(s.fuel - fuel) > Decimal("0.02"):
        add("SUR003", f"fuel billed {s.fuel}, computed {fuel}", s.fuel - fuel)

    total = s.base + s.fuel + s.res + s.das + s.addl + s.other
    if abs(s.total - total) > CENT:
        add("SUR004", f"total billed {s.total}, sum of parts {total}", s.total - total)

    ground = rates["ground_days"][str(zone)]
    if s.service != "GROUND" and ground <= rates["service_days"][s.service]:
        add("SVC001", f"{s.service} in zone {zone}: ground takes {ground} day(s)", 0)
    promised = (ground if s.service == "GROUND"
                else rates["service_days"][s.service])
    if promised < s.transit_days:
        add("SVC002", f"promised {promised} day(s), took {s.transit_days}", 0)
    return out


def audit(shipments, rates, cents):
    """Return every finding, in file order. Mark repeat tracking numbers DUP001."""
    out, seen = [], set()
    for s in shipments:
        out.extend(check_row(s, rates, cents))
        if s.tracking in seen:
            out.append(Finding(s.tracking, "DUP001",
                               "tracking number seen earlier in the file",
                               money(s.total)))
        seen.add(s.tracking)
    return out


def summarize(findings):
    """Return {rule: (count, impact)} for rules that have findings."""
    out = {}
    for rule in RULES:
        hits = [f for f in findings if f.rule == rule]
        if hits:
            out[rule] = (len(hits), sum((f.impact for f in hits), Decimal("0.00")))
    return out


# ---------- input files ----------

def load_rates(path):
    with open(path, encoding="utf-8") as f:
        rates = json.load(f, parse_float=Decimal)
    missing = [k for k in RATE_KEYS if k not in rates]
    if missing:
        raise ValueError(f"rates file: missing key {missing[0]}")
    return rates


def load_centroids(path):
    cents = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for n, row in enumerate(csv.DictReader(f), 1):
            try:
                cents[row["code"]] = (float(row["lat"]), float(row["lon"]))
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"centroids file: bad row {n}") from None
    return cents


def _dec(text):
    d = Decimal(text)
    if not d.is_finite():
        raise InvalidOperation
    return d


def _text(value):
    if not value:
        raise ValueError
    return value


def _flag(value):
    if value not in ("Y", "N"):
        raise ValueError
    return value == "Y"


def _service(value):
    if value not in SERVICES:
        raise ValueError
    return value


def parse_row(raw, n):
    """Build a Shipment from a CSV dict. Raise SCHEMA002 on a bad field."""
    def get(name, conv):
        try:
            return conv(raw[name].strip())
        except (ValueError, InvalidOperation, TypeError, AttributeError):
            raise SchemaError("SCHEMA002", f"row {n} field {name}") from None

    return Shipment(
        get("tracking", _text), get("ship_date", date.fromisoformat),
        get("service", _service), get("origin", _text), get("dest", _text),
        get("weight_lb", _dec), get("length_in", _dec), get("width_in", _dec),
        get("height_in", _dec), get("residential", _flag),
        get("billed_weight_lb", _dec), get("billed_zone", int),
        get("base_usd", _dec), get("fuel_usd", _dec),
        get("residential_usd", _dec), get("das_usd", _dec),
        get("addl_handling_usd", _dec), get("other_usd", _dec),
        get("total_usd", _dec), get("transit_days", int))


def read_shipments(path, cents):
    """Read and validate a shipments CSV. Row numbers start at 1 (first data row)."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for col in COLUMNS:
            if col not in (reader.fieldnames or []):
                raise SchemaError("SCHEMA001", f"column {col}")
        rows = []
        for n, raw in enumerate(reader, 1):
            s = parse_row(raw, n)
            for field in ("origin", "dest"):
                if getattr(s, field) not in cents:
                    raise SchemaError("SCHEMA002", f"row {n} field {field}")
            rows.append(s)
    return rows
