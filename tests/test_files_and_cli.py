import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import support
from shipping_zone_analyzer import cli, core, report

S = support.SAMPLES
SAMPLE_ARGS = ["--rates", str(S / "rates.json"), "--centroids", str(S / "centroids.csv")]


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def sample_data():
    rates = core.load_rates(S / "rates.json")
    cents = core.load_centroids(S / "centroids.csv")
    return rates, cents, core.read_shipments(S / "shipments.csv", cents)


class SchemaTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name) / "s.csv"

    def test_missing_column(self):
        self.path.write_text("tracking,ship_date\nT1,2026-10-05\n")
        with self.assertRaises(core.SchemaError) as cm:
            core.read_shipments(self.path, support.CENTS)
        self.assertEqual(str(cm.exception), "SCHEMA001 column service")

    def test_bad_number_field(self):
        support.write_shipments(self.path, [support.raw(), support.raw(weight_lb="abc")])
        with self.assertRaises(core.SchemaError) as cm:
            core.read_shipments(self.path, support.CENTS)
        self.assertEqual(str(cm.exception), "SCHEMA002 row 2 field weight_lb")

    def test_bad_date_field(self):
        support.write_shipments(self.path, [support.raw(ship_date="10/05/2026")])
        with self.assertRaises(core.SchemaError) as cm:
            core.read_shipments(self.path, support.CENTS)
        self.assertEqual(str(cm.exception), "SCHEMA002 row 1 field ship_date")

    def test_unknown_hub_code(self):
        support.write_shipments(self.path, [support.raw(dest="ZZZ")])
        with self.assertRaises(core.SchemaError) as cm:
            core.read_shipments(self.path, support.CENTS)
        self.assertEqual(str(cm.exception), "SCHEMA002 row 1 field dest")


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rates, cls.cents, cls.rows = sample_data()
        cls.rep = report.build_report(cls.rows, cls.rates, cls.cents)

    def test_zone_table_has_8_rows(self):
        self.assertEqual([r[0] for r in self.rep["zones"][1]], list("23456789"))

    def test_zone_shares_add_to_100(self):
        total = sum(Decimal(r[2]) for r in self.rep["zones"][1])
        self.assertEqual(total, Decimal("100.0"))

    def test_service_spend_adds_to_total(self):
        spend = sum(Decimal(r[3]) for r in self.rep["services"][1])
        expect = sum(s.total for s in report.unique(self.rows))
        self.assertEqual(spend, expect)

    def test_service_shares_add_to_100(self):
        self.assertEqual(sum(Decimal(r[4]) for r in self.rep["services"][1]),
                         Decimal("100.0"))

    def test_duplicates_excluded(self):
        self.assertEqual(len(self.rows), 600)
        self.assertEqual(sum(int(r[1]) for r in self.rep["zones"][1]), 598)

    def test_zone_mismatch_count(self):
        self.assertEqual(sum(int(r[6]) for r in self.rep["zones"][1]), 4)

    def test_shares_sum_exactly(self):
        self.assertEqual(sum(report.shares([1, 1, 1])), Decimal("100.0"))

    def test_csv_files_written(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, _ = run_cli("report", str(S / "shipments.csv"),
                                 "--csv-dir", str(Path(d) / "out"), *SAMPLE_ARGS)
            self.assertEqual(code, 0)
            for name in ("zones.csv", "services.csv", "surcharges.csv"):
                self.assertTrue((Path(d) / "out" / name).read_text().startswith(
                    {"zones.csv": "zone,", "services.csv": "service,",
                     "surcharges.csv": "type,"}[name]))


class SampleTests(unittest.TestCase):
    def test_audit_matches_expected_json(self):
        rates, cents, rows = sample_data()
        summary = core.summarize(core.audit(rows, rates, cents))
        expected = json.loads((S / "expected.json").read_text())
        got = {k: {"count": c, "impact_usd": f"{i:.2f}"} for k, (c, i) in summary.items()}
        self.assertEqual(got, expected["rules"])
        self.assertEqual(sum(c for c, _ in summary.values()), expected["findings"])
        self.assertEqual(expected["findings"], 37)

    def test_generator_is_repeatable_with_600_rows(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            for d in (a, b):
                subprocess.run([sys.executable, str(support.ROOT / "tools" / "gen_samples.py"), d],
                               check=True)
            for name in ("shipments.csv", "centroids.csv", "rates.json", "expected.json"):
                self.assertEqual((Path(a) / name).read_bytes(), (Path(b) / name).read_bytes())
            lines = (Path(a) / "shipments.csv").read_text().splitlines()
            self.assertEqual(len(lines) - 1, 600)
            # Compare with normalized line ends (a checkout may use CRLF).
            self.assertEqual((Path(a) / "shipments.csv").read_bytes(),
                             (S / "shipments.csv").read_bytes().replace(b"\r\n", b"\n"))


class CliTests(unittest.TestCase):
    def test_exit_1_with_findings(self):
        code, out, _ = run_cli("audit", str(S / "shipments.csv"), *SAMPLE_ARGS)
        self.assertEqual(code, 1)
        self.assertIn("SUR001   5   impact $22.50", out)
        self.assertTrue(out.rstrip().endswith("37 findings"))

    def test_exit_0_without_findings(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "clean.csv"
            support.write_shipments(path, [support.raw()])
            code, out, _ = run_cli("audit", str(path), *SAMPLE_ARGS)
        self.assertEqual((code, out.strip()), (0, "0 findings"))

    def test_exit_2_on_schema_error(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.csv"
            path.write_text("tracking\nT1\n")
            code, _, err = run_cli("audit", str(path), *SAMPLE_ARGS)
        self.assertEqual(code, 2)
        self.assertIn("SCHEMA001 column ship_date", err)

    def test_exit_2_on_usage_error(self):
        self.assertEqual(run_cli("audit")[0], 2)

    def test_zone_command(self):
        code, out, _ = run_cli("zone", "H00", "D04", *SAMPLE_ARGS)
        self.assertEqual((code, out.strip()), (0, "H00 D04  miles 414.6  zone 4"))

    def test_zone_unknown_code_exits_2(self):
        self.assertEqual(run_cli("zone", "H00", "NOPE", *SAMPLE_ARGS)[0], 2)

    def test_findings_csv_written(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "f.csv"
            run_cli("audit", str(S / "shipments.csv"), "--findings", str(out), *SAMPLE_ARGS)
            lines = out.read_text().splitlines()
        self.assertEqual(lines[0], "tracking,rule,message,impact_usd")
        self.assertEqual(len(lines) - 1, 37)


class SourceTests(unittest.TestCase):
    def test_no_float_money_and_no_third_party_import(self):
        stdlib = set(sys.stdlib_module_names) | {"shipping_zone_analyzer"}
        for path in (support.ROOT / "shipping_zone_analyzer").glob("*.py"):
            text = path.read_text()
            self.assertNotIn("float(", text.replace("float(row", ""), path.name)
            for line in text.splitlines():
                if line.startswith(("import ", "from ")) and not line.startswith("from ."):
                    mod = line.split()[1].split(".")[0]
                    self.assertIn(mod, stdlib, f"{path.name}: {line}")


if __name__ == "__main__":
    unittest.main()
