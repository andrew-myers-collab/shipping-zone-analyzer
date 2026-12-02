"""Report tables: zones, service mix, surcharges. A table is (header, rows of text)."""
from decimal import Decimal
from fractions import Fraction

from .core import SERVICES, money, zone_for, zone_list

SURCHARGES = (("fuel", "fuel"), ("residential", "res"), ("DAS", "das"),
              ("additional handling", "addl"), ("other", "other"))


def shares(values):
    """Percent shares to 0.1, adjusted so they add to exactly 100.0."""
    total = sum(Fraction(v) for v in values)
    if total == 0:
        return [Decimal("0.0")] * len(values)
    exact = [Fraction(v) * 1000 / total for v in values]
    tenths = [int(x) for x in exact]
    by_remainder = sorted(range(len(values)), key=lambda i: exact[i] - tenths[i],
                          reverse=True)
    for i in by_remainder[:1000 - sum(tenths)]:
        tenths[i] += 1
    return [Decimal(t) / 10 for t in tenths]


def _avg(total, n):
    return money(total / n) if n else money(0)


def unique(shipments):
    """Drop rows whose tracking number already appeared."""
    seen, out = set(), []
    for s in shipments:
        if s.tracking not in seen:
            seen.add(s.tracking)
            out.append(s)
    return out


def build_report(shipments, rates, cents):
    rows = unique(shipments)
    zoned = [(s, zone_for(s.origin, s.dest, rates, cents)[1]) for s in rows]
    zones = zone_list(rates)

    # Table 1: zones
    groups = {z: [s for s, zz in zoned if zz == z] for z in zones}
    pct = shares([len(groups[z]) for z in zones])
    t1 = []
    for z, share in zip(zones, pct):
        g = groups[z]
        lbs = sum((s.billed_weight for s in g), Decimal(0))
        spend = sum((s.total for s in g), Decimal(0))
        per_lb = money(spend / lbs) if lbs else money(0)
        t1.append([str(z), str(len(g)), f"{share:.1f}", f"{_avg(lbs, len(g)):.2f}",
                   f"{_avg(spend, len(g)):.2f}", f"{per_lb:.2f}",
                   str(sum(1 for s in g if s.billed_zone != z))])
    zone_table = (["zone", "shipments", "share_pct", "avg_billed_lb", "avg_total_usd",
                   "usd_per_billed_lb", "zone_mismatches"], t1)

    # Table 2: service mix and zone-by-service matrix
    by_svc = {v: [s for s in rows if s.service == v] for v in SERVICES}
    spends = [sum((s.total for s in by_svc[v]), Decimal(0)) for v in SERVICES]
    count_pct = shares([len(by_svc[v]) for v in SERVICES])
    spend_pct = shares(spends)
    t2 = [[v, str(len(by_svc[v])), f"{cp:.1f}", f"{sp:.2f}", f"{sh:.1f}",
           f"{_avg(sp, len(by_svc[v])):.2f}"]
          for v, cp, sp, sh in zip(SERVICES, count_pct, spends, spend_pct)]
    service_table = (["service", "shipments", "share_pct", "spend_usd",
                      "spend_share_pct", "avg_total_usd"], t2)
    matrix = (["zone", *SERVICES],
              [[str(z), *(str(sum(1 for s, zz in zoned if zz == z and s.service == v))
                          for v in SERVICES)] for z in zones])

    # Table 3: surcharges
    base_total = sum((s.base for s in rows), Decimal(0))
    t3 = []
    for label, attr in SURCHARGES:
        amounts = [getattr(s, attr) for s in rows]
        spend = sum(amounts, Decimal(0))
        ratio = money(spend * 100 / base_total) if base_total else money(0)
        t3.append([label, str(sum(1 for a in amounts if a > 0)), f"{spend:.2f}",
                   f"{ratio:.2f}"])
    surcharge_table = (["type", "lines", "spend_usd", "pct_of_base_spend"], t3)

    return {"zones": zone_table, "services": service_table, "matrix": matrix,
            "surcharges": surcharge_table}


def render(title, table):
    """Format one table as aligned text. The first column is left-aligned."""
    header, rows = table
    widths = [max(len(c) for c in col) for col in zip(header, *rows)]

    def line(cells):
        return "  ".join(c.ljust(w) if i == 0 else c.rjust(w)
                         for i, (c, w) in enumerate(zip(cells, widths)))

    return "\n".join([title, line(header), *(line(r) for r in rows)])
