"""Write synthetic sample files. Usage: python tools/gen_samples.py [OUTDIR]

The output is the same on every run (seed 2026).
"""
import csv
import json
import random
import sys
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from shipping_zone_analyzer import core  # noqa: E402

RATES_TEXT = {
    "bands_miles": [150, 300, 600, 1000, 1400, 1800, 2400], "first_zone": 2,
    "dim_divisor": 139, "fuel_pct": 0.12, "residential_usd": 4.50,
    "das_usd": 3.25, "addl_handling_usd": 18.00, "addl_weight_lb": 50,
    "addl_longest_in": 48, "das_dest": ["D05", "D08"],
    "ground_days": {"2": 1, "3": 2, "4": 3, "5": 4, "6": 5, "7": 5, "8": 6, "9": 7},
    "service_days": {"EXPRESS2": 2, "OVERNIGHT": 1},
}
RATES = json.loads(json.dumps(RATES_TEXT), parse_float=D)
# Destinations sit on one meridian south of the origin, so miles = 69.10 per degree.
CENTROIDS = [("H00", 40.0, -90.0), ("D02", 39.0, -90.0), ("D03", 37.0, -90.0),
             ("D04", 34.0, -90.0), ("D05", 30.0, -90.0), ("D06", 25.0, -90.0),
             ("D07", 17.0, -90.0), ("D08", 11.0, -90.0), ("D09", 0.0, -90.0)]
CENTS = {c: (lat, lon) for c, lat, lon in CENTROIDS}
DESTS = [c for c, _, _ in CENTROIDS[1:]]
ZONE = {d: core.zone_for("H00", d, RATES, CENTS)[1] for d in DESTS}
MULT = {"GROUND": D("1.00"), "EXPRESS2": D("1.90"), "OVERNIGHT": D("2.80")}
MIN_ZONE = {"GROUND": 2, "EXPRESS2": 5, "OVERNIGHT": 3}
ZERO = D("0.00")


def promised_days(service, zone):
    if service == "GROUND":
        return RATES["ground_days"][str(zone)]
    return RATES["service_days"][service]


def reprice(r):
    """Recompute fuel and total from the billed charges."""
    r["fuel_usd"] = core.fuel_for(RATES, r["base_usd"], r["residential_usd"],
                                  r["das_usd"], r["addl_handling_usd"])
    retotal(r)


def retotal(r):
    r["total_usd"] = (r["base_usd"] + r["fuel_usd"] + r["residential_usd"]
                      + r["das_usd"] + r["addl_handling_usd"] + r["other_usd"])


def make(rng, dest=None, service=None, res=None, heavy=False):
    """Build one clean row, consistent with every rule."""
    if service is None:
        service = rng.choices(core.SERVICES, weights=(70, 15, 15))[0]
    if dest is None:
        dest = rng.choice([d for d in DESTS if ZONE[d] >= MIN_ZONE[service]])
    zone = ZONE[dest]
    want_dim = rng.random() < 0.25
    while True:
        sides = [rng.randint(4, 40) for _ in range(3)]
        dim = core.dim_ceil(*map(D, sides), RATES["dim_divisor"])
        if heavy:
            w10 = 550
        elif want_dim and dim >= 2:
            w10 = rng.randint(10, min(45, dim - 1) * 10)  # actual weight is smaller
        elif not want_dim and dim <= 45:
            w10 = rng.randint(max(10, dim * 10), 450)  # actual weight is larger
        else:
            continue
        break
    weight = D(w10) / 10
    length, width, height = map(D, sides)
    billed = core.billed_weight_for(weight, length, width, height, RATES)
    is_res = rng.random() < 0.4 if res is None else res
    r = {
        "ship_date": (date(2026, 10, 1) + timedelta(days=rng.randint(0, 30))).isoformat(),
        "service": service, "origin": "H00", "dest": dest,
        "weight_lb": f"{weight:.1f}", "length_in": sides[0], "width_in": sides[1],
        "height_in": sides[2], "residential": "Y" if is_res else "N",
        "billed_weight_lb": billed, "billed_zone": zone,
        "base_usd": core.money((D("3.00") + D("0.65") * billed + D("1.25") * zone)
                               * MULT[service]),
        "residential_usd": core.money(RATES["residential_usd"]) if is_res else ZERO,
        "das_usd": core.money(RATES["das_usd"]) if dest in RATES["das_dest"] else ZERO,
        "addl_handling_usd": core.money(RATES["addl_handling_usd"]) if heavy else ZERO,
        "other_usd": ZERO,
    }
    reprice(r)
    days = promised_days(service, zone)
    r["transit_days"] = days - 1 if days > 1 and rng.random() < 0.3 else days
    r["_zone"] = zone
    return r


def planted(rng, tally):
    """Build the 35 planted unique rows; the 2 duplicates come later."""
    rows = []

    def plant(rule, r, impact=ZERO):
        tally[rule][0] += 1
        tally[rule][1] += impact
        rows.append(r)

    for _ in range(4):
        r = make(rng, dest=rng.choice(DESTS[:7]))
        r["billed_zone"] = r["_zone"] + 1
        plant("ZONE001", r)
    for rule, delta, count in (("WT001", -1, 3), ("WT002", 2, 3)):
        for _ in range(count):
            r = make(rng)
            while r["billed_weight_lb"] < 3:
                r = make(rng)
            r["billed_weight_lb"] += delta
            plant(rule, r)
    for _ in range(5):
        r = make(rng, res=False)
        r["residential_usd"] = core.money(RATES["residential_usd"])
        reprice(r)
        plant("SUR001", r, r["residential_usd"])
    for _ in range(5):
        r = make(rng, res=True)
        r["residential_usd"] = ZERO
        reprice(r)
        plant("SUR002", r, -core.money(RATES["residential_usd"]))
    for _ in range(3):
        r = make(rng)
        r["fuel_usd"] += D("1.50")
        retotal(r)
        plant("SUR003", r, D("1.50"))
    for _ in range(2):
        r = make(rng)
        r["total_usd"] += D("0.75")
        plant("SUR004", r, D("0.75"))
    for service, dest in (("EXPRESS2", "D02"), ("EXPRESS2", "D02"), ("EXPRESS2", "D03"),
                          ("EXPRESS2", "D03"), ("OVERNIGHT", "D02"), ("OVERNIGHT", "D02")):
        r = make(rng, dest=dest, service=service)
        r["transit_days"] = RATES["service_days"][service]
        plant("SVC001", r)
    for _ in range(4):
        r = make(rng, service="GROUND")
        r["transit_days"] = promised_days("GROUND", r["_zone"]) + 1
        plant("SVC002", r)
    return rows


def generate(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2026)
    tally = {rule: [0, D("0.00")] for rule in core.RULES}
    clean = [make(rng) for _ in range(548)] + [make(rng, heavy=True) for _ in range(15)]
    items = [(r, True) for r in clean] + [(r, False) for r in planted(rng, tally)]
    rng.shuffle(items)
    rows = []
    for n, (r, is_clean) in enumerate(items, 1):
        r["tracking"] = f"T{n:07d}"
        rows.append(r)
    # Insert two exact copies of clean rows, later in the file.
    sources = rng.sample([i for i, (_, c) in enumerate(items) if c], 2)
    inserts = sorted(((min(len(rows), i + 1 + rng.randint(0, 40)), i) for i in sources),
                     reverse=True)
    copies = [(pos, dict(rows[i])) for pos, i in inserts]  # copy before any insert
    for pos, copy in copies:
        rows.insert(pos, copy)
        tally["DUP001"][0] += 1
        tally["DUP001"][1] += copy["total_usd"]
    assert len(rows) == 600

    with open(out / "shipments.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(core.COLUMNS)
        for r in rows:
            w.writerow([f"{r[c]:.2f}" if c.endswith("_usd") else r[c] for c in core.COLUMNS])
    with open(out / "centroids.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["code", "lat", "lon"])
        w.writerows(CENTROIDS)
    (out / "rates.json").write_text(json.dumps(RATES_TEXT, indent=2) + "\n", encoding="utf-8")
    expected = {"findings": sum(c for c, _ in tally.values()),
                "rules": {k: {"count": c, "impact_usd": f"{i:.2f}"}
                          for k, (c, i) in tally.items()}}
    (out / "expected.json").write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    generate(sys.argv[1] if len(sys.argv) > 1 else ROOT / "samples")
