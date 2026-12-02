import unittest
from decimal import Decimal

import support
from shipping_zone_analyzer import core

R = support.RATES


class ZoneTests(unittest.TestCase):
    def test_edge_150_is_zone_2(self):
        self.assertEqual(core.zone_for_miles(150.0, R), 2)

    def test_just_over_150_is_zone_3(self):
        self.assertEqual(core.zone_for_miles(150.1, R), 3)

    def test_edge_2400_is_zone_8(self):
        self.assertEqual(core.zone_for_miles(2400.0, R), 8)

    def test_over_2400_is_zone_9(self):
        self.assertEqual(core.zone_for_miles(2400.1, R), 9)

    def test_same_hub_is_zone_2(self):
        miles, zone = core.zone_for("H00", "H00", R, support.CENTS)
        self.assertEqual((miles, zone), (0.0, 2))

    def test_unknown_code_raises(self):
        with self.assertRaises(KeyError):
            core.zone_for("H00", "NOPE", R, support.CENTS)

    def test_distance_and_zone_for_d04(self):
        miles, zone = core.zone_for("H00", "D04", R, support.CENTS)
        self.assertEqual((round(miles, 1), zone), (414.6, 4))


class WeightTests(unittest.TestCase):
    def test_ceil_of_12_0(self):
        self.assertEqual(core.actual_ceil(Decimal("12.0")), 12)

    def test_ceil_of_12_1(self):
        self.assertEqual(core.actual_ceil(Decimal("12.1")), 13)

    def test_dim_exact_multiple_stays(self):
        self.assertEqual(core.dim_ceil(Decimal(139), Decimal(5), Decimal(1), 139), 5)

    def test_max_picks_dim_weight(self):
        w = core.billed_weight_for(Decimal("3.0"), Decimal(20), Decimal(20),
                                   Decimal(20), R)
        self.assertEqual(w, 58)  # 8000 / 139 = 57.55, rounded up


class SurchargeTests(unittest.TestCase):
    def test_residential_trigger(self):
        self.assertEqual(core.triggers(support.ship(residential="Y"), R)[0], True)
        self.assertEqual(core.triggers(support.ship(residential="N"), R)[0], False)

    def test_das_trigger(self):
        self.assertTrue(core.triggers(support.ship(dest="D05"), R)[1])
        self.assertFalse(core.triggers(support.ship(dest="D04"), R)[1])

    def test_weight_50_0_no_handling(self):
        self.assertFalse(core.triggers(support.ship(weight_lb="50.0"), R)[2])

    def test_weight_50_1_handling(self):
        self.assertTrue(core.triggers(support.ship(weight_lb="50.1"), R)[2])

    def test_length_48_no_handling(self):
        self.assertFalse(core.triggers(support.ship(length_in="48"), R)[2])

    def test_length_49_handling(self):
        self.assertTrue(core.triggers(support.ship(length_in="49"), R)[2])


class MoneyTests(unittest.TestCase):
    def test_half_up_rounding(self):
        self.assertEqual(core.money(Decimal("0.125")), Decimal("0.13"))

    def test_fuel_on_base_plus_residential(self):
        fuel = core.fuel_for(R, Decimal("11.80"), Decimal("4.50"), Decimal(0), Decimal(0))
        self.assertEqual(fuel, Decimal("1.96"))


class RuleTests(unittest.TestCase):
    def test_clean_row_is_silent(self):
        self.assertEqual(support.rule_ids(), [])

    def test_zone001(self):
        self.assertEqual(support.rule_ids(billed_zone="5"), ["ZONE001"])

    def test_wt001(self):
        self.assertEqual(support.rule_ids(billed_weight_lb="12"), ["WT001"])

    def test_wt002(self):
        self.assertEqual(support.rule_ids(billed_weight_lb="14"), ["WT002"])

    def test_sur001(self):
        ids = support.rule_ids(residential_usd="4.50", fuel_usd="1.96",
                               total_usd="18.26")
        self.assertEqual(ids, ["SUR001"])

    def test_sur002(self):
        self.assertEqual(support.rule_ids(residential="Y"), ["SUR002"])

    def test_sur002_impact_is_negative_fee(self):
        s = support.ship(residential="Y")
        f = core.check_row(s, R, support.CENTS)[0]
        self.assertEqual(f.impact, Decimal("-4.50"))

    def test_sur003(self):
        self.assertEqual(support.rule_ids(fuel_usd="2.92", total_usd="14.72"), ["SUR003"])

    def test_sur003_silent_when_surcharge_is_missing(self):
        # Residential is missing, so fuel matches the billed charges.
        ids = support.rule_ids(residential="Y")
        self.assertNotIn("SUR003", ids)

    def test_sur004(self):
        self.assertEqual(support.rule_ids(total_usd="14.00"), ["SUR004"])

    def test_dup001(self):
        s = support.ship()
        found = core.audit([s, s], R, support.CENTS)
        self.assertEqual([f.rule for f in found], ["DUP001"])
        self.assertEqual(found[0].impact, Decimal("13.22"))

    def test_svc001(self):
        ids = support.rule_ids(service="EXPRESS2", dest="D02", billed_zone="2",
                               transit_days="2")
        self.assertEqual(ids, ["SVC001"])

    def test_svc002(self):
        self.assertEqual(support.rule_ids(transit_days="4"), ["SVC002"])


if __name__ == "__main__":
    unittest.main()
