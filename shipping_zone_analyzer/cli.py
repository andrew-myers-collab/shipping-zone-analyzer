"""Command line: audit, report, zone."""
import argparse
import csv
import sys
from pathlib import Path

from . import core, report


def _write_csv(path, table, extra=None):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(table[0])
        w.writerows(table[1])
        if extra:  # a second table after one blank line
            w.writerow([])
            w.writerow(extra[0])
            w.writerows(extra[1])


def _money_text(x):
    return f"{'-' if x < 0 else ''}${abs(x):.2f}"


def cmd_audit(args, rates, cents):
    shipments = core.read_shipments(args.shipments, cents)
    findings = core.audit(shipments, rates, cents)
    summary = core.summarize(findings)
    for rule, (count, impact) in summary.items():
        print(f"{rule:<9}{count:<4}impact {_money_text(impact)}")
    if findings:
        print("\nFirst 3 tracking numbers per rule")
        for rule in summary:
            ids = [f.tracking for f in findings if f.rule == rule][:3]
            print(f"{rule:<9}{', '.join(ids)}")
        print()
    print(f"{len(findings)} findings")
    if args.findings:
        with open(args.findings, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["tracking", "rule", "message", "impact_usd"])
            w.writerows([x.tracking, x.rule, x.message, f"{x.impact:.2f}"]
                        for x in findings)
    return 1 if findings else 0


def cmd_report(args, rates, cents):
    shipments = core.read_shipments(args.shipments, cents)
    rep = report.build_report(shipments, rates, cents)
    print(report.render("Zones", rep["zones"]))
    print()
    print(report.render("Service mix", rep["services"]))
    print()
    print(report.render("Zone by service (shipments)", rep["matrix"]))
    print()
    print(report.render("Surcharges", rep["surcharges"]))
    if args.csv_dir:
        out = Path(args.csv_dir)
        out.mkdir(parents=True, exist_ok=True)
        _write_csv(out / "zones.csv", rep["zones"])
        _write_csv(out / "services.csv", rep["services"], rep["matrix"])
        _write_csv(out / "surcharges.csv", rep["surcharges"])
    return 0


def cmd_zone(args, rates, cents):
    for code in (args.origin, args.dest):
        if code not in cents:
            raise ValueError(f"unknown code {code}")
    miles, zone = core.zone_for(args.origin, args.dest, rates, cents)
    print(f"{args.origin} {args.dest}  miles {miles:.1f}  zone {zone}")
    return 0


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--rates", required=True, metavar="RATES.json")
    common.add_argument("--centroids", required=True, metavar="CENTROIDS.csv")
    p = argparse.ArgumentParser(prog="shipping_zone_analyzer")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit", parents=[common], help="flag billing differences")
    a.add_argument("shipments")
    a.add_argument("--findings", metavar="OUT.csv")
    a.set_defaults(func=cmd_audit)
    r = sub.add_parser("report", parents=[common], help="zone, service, surcharge tables")
    r.add_argument("shipments")
    r.add_argument("--csv-dir", metavar="DIR")
    r.set_defaults(func=cmd_report)
    z = sub.add_parser("zone", parents=[common], help="zone for one pair")
    z.add_argument("origin")
    z.add_argument("dest")
    z.set_defaults(func=cmd_zone)
    return p


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as e:  # argparse exits 2 on a usage error
        return e.code if isinstance(e.code, int) else 2
    try:
        rates = core.load_rates(args.rates)
        cents = core.load_centroids(args.centroids)
        return args.func(args, rates, cents)
    except (OSError, ValueError) as e:  # includes SchemaError
        print(e, file=sys.stderr)
        return 2
