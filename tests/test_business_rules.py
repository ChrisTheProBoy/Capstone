"""Unit tests for Module 1: Business Rules & Subsidy Engine."""

import csv
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from src.business_rules import (
    calculate_urea_cap,
    clear_failed_sale_decisions,
    get_failed_sale_decisions,
    get_season,
    load_products,
    load_rates,
    validate_sale,
)
from src.subsidy_calculator import calculate_subsidy


class TestBusinessRules(unittest.TestCase):
    def setUp(self) -> None:
        clear_failed_sale_decisions()
        self.urea_product = {
            "product_id": "P-UREA",
            "name": "Neem Coated Urea",
            "product_type": "Urea",
            "manufacturer_id": "M-01",
            "bag_size_kg": Decimal("45"),
            "mrp": Decimal("242"),
            "n_pct": Decimal("46"),
            "p_pct": Decimal("0"),
            "k_pct": Decimal("0"),
            "s_pct": Decimal("0"),
            "fixed_subsidy_per_tonne": Decimal("20000"),
        }
        self.dap_product = {
            "product_id": "P-DAP",
            "name": "DAP 18-46-0-0",
            "product_type": "DAP",
            "manufacturer_id": "M-02",
            "bag_size_kg": Decimal("50"),
            "mrp": Decimal("1350"),
            "n_pct": Decimal("18"),
            "p_pct": Decimal("46"),
            "k_pct": Decimal("0"),
            "s_pct": Decimal("0"),
            "fixed_subsidy_per_tonne": Decimal("0"),
        }
        self.rates = {
            "Kharif": {
                "N": Decimal("47.02"),
                "P": Decimal("28.72"),
                "K": Decimal("2.38"),
                "S": Decimal("1.89"),
            },
            "Rabi": {
                "N": Decimal("43.02"),
                "P": Decimal("32.20"),
                "K": Decimal("2.50"),
                "S": Decimal("2.00"),
            },
        }

    def test_0_4_acre_farmer_gets_one_bag(self) -> None:
        res = calculate_urea_cap(Decimal("0.4"))
        self.assertEqual(res["urea_cap"], 1)

    def test_1_acre_farmer_gets_two_bags(self) -> None:
        res = calculate_urea_cap(Decimal("1.0"))
        self.assertEqual(res["urea_cap"], 2)

    def test_maximum_50_bag_cap(self) -> None:
        res = calculate_urea_cap(Decimal("40"))
        self.assertEqual(res["urea_cap"], 50)

    def test_seasonal_cap_partial_acceptance(self) -> None:
        farmer = {"farmer_id": "F-01", "landholding": Decimal("2.0")}  # cap = 4
        sale = {
            "sale_id": "S-01",
            "quantity": 3,
            "sale_date": "2026-06-15",
            "auth_type": "biometric",
            "authenticated": True,
            "mrp": Decimal("242"),
        }
        res = validate_sale(sale, farmer, self.urea_product, previous_quantity=2, rates=self.rates)
        self.assertTrue(res["accepted"])
        self.assertEqual(res["accepted_quantity"], 2)
        self.assertEqual(res["rejected_quantity"], 1)
        self.assertIn("BR-05", res["rule_ids"])
        self.assertEqual(res["subsidy"], Decimal("1800.00"))

    def test_30_september_vs_1_october_rates(self) -> None:
        self.assertEqual(get_season("2026-09-30")["season"], "Kharif")
        self.assertEqual(get_season("2026-10-01")["season"], "Rabi")

        sub_sep = calculate_subsidy(self.dap_product, 1, "2026-09-30", self.rates)
        sub_oct = calculate_subsidy(self.dap_product, 1, "2026-10-01", self.rates)
        self.assertEqual(sub_sep["season"], "Kharif")
        self.assertEqual(sub_oct["season"], "Rabi")
        self.assertNotEqual(sub_sep["subsidy"], sub_oct["subsidy"])

    def test_failed_authentication_gives_zero_subsidy(self) -> None:
        farmer = {"farmer_id": "F-02", "landholding": Decimal("2.0")}
        sale = {
            "sale_id": "S-02",
            "quantity": 2,
            "sale_date": "2026-06-15",
            "auth_type": "otp",
            "authenticated": False,
            "mrp": Decimal("242"),
        }
        res = validate_sale(sale, farmer, self.urea_product, previous_quantity=0, rates=self.rates)
        self.assertFalse(res["accepted"])
        self.assertEqual(res["accepted_quantity"], 0)
        self.assertEqual(res["rejected_quantity"], 2)
        self.assertEqual(res["rule_ids"], ["BR-03"])
        self.assertEqual(res["subsidy"], Decimal("0.00"))
        self.assertEqual(len(get_failed_sale_decisions()), 1)

    def test_urea_mrp_violation(self) -> None:
        farmer = {"farmer_id": "F-03", "landholding": Decimal("2.0")}
        sale = {
            "sale_id": "S-03",
            "quantity": 1,
            "sale_date": "2026-06-15",
            "auth_type": "biometric",
            "authenticated": True,
            "mrp": Decimal("250"),
        }
        res = validate_sale(sale, farmer, self.urea_product, previous_quantity=0, rates=self.rates)
        self.assertFalse(res["accepted"])
        self.assertEqual(res["accepted_quantity"], 0)
        self.assertEqual(res["rejected_quantity"], 1)
        self.assertEqual(res["rule_ids"], ["BR-02"])
        self.assertEqual(res["subsidy"], Decimal("0.00"))

    def test_more_than_50_bags_in_one_transaction(self) -> None:
        farmer = {"farmer_id": "F-04", "landholding": Decimal("30.0")}
        sale = {
            "sale_id": "S-04",
            "quantity": 60,
            "sale_date": "2026-06-15",
            "auth_type": "biometric",
            "authenticated": True,
            "mrp": Decimal("1350"),
        }
        res = validate_sale(sale, farmer, self.dap_product, previous_quantity=0, rates=self.rates)
        self.assertTrue(res["accepted"])
        self.assertEqual(res["accepted_quantity"], 50)
        self.assertEqual(res["rejected_quantity"], 10)
        self.assertIn("BR-04", res["rule_ids"])

    def test_nutrient_subsidy_formula(self) -> None:
        # DAP: 18% N, 46% P -> per tonne = (18*10*47.02) + (46*10*28.72)
        # = 8463.60 + 13211.20 = 21674.80 per tonne
        # 50 kg bag = 21674.80 * 50 / 1000 = 1083.74 per bag
        res = calculate_subsidy(self.dap_product, 2, "2026-07-01", self.rates)
        self.assertEqual(res["subsidy_per_tonne"], Decimal("21674.80"))
        self.assertEqual(res["subsidy_per_bag"], Decimal("1083.74"))
        self.assertEqual(res["subsidy"], Decimal("2167.48"))

    def test_decimal_rounding_half_up(self) -> None:
        # 10% N * 10 * 1.005 = 100.50 per tonne; 50 kg bag = 5.025 -> 5.03 (ROUND_HALF_UP)
        product = {
            "product_id": "P-TEST",
            "product_type": "NPK",
            "bag_size_kg": Decimal("50"),
            "n_pct": Decimal("10"),
            "p_pct": Decimal("0"),
            "k_pct": Decimal("0"),
            "s_pct": Decimal("0"),
        }
        rates = {
            "Kharif": {"N": Decimal("1.005"), "P": Decimal("0"), "K": Decimal("0"), "S": Decimal("0")}
        }
        res = calculate_subsidy(product, 1, "2026-07-01", rates)
        self.assertEqual(res["subsidy_per_bag"], Decimal("5.03"))
        self.assertEqual(res["subsidy"], Decimal("5.03"))

    def test_csv_loaders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p_path = Path(tmp) / "products.csv"
            with open(p_path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["product_id", "name", "product_type", "manufacturer_id", "bag_size_kg", "mrp", "n_pct", "p_pct", "k_pct", "s_pct", "fixed_subsidy_per_tonne"])
                w.writerow(["P1", "Urea", "Urea", "M1", "45", "242", "46", "0", "0", "0", "20000"])
            products = load_products(p_path)
            self.assertIn("P1", products)
            self.assertEqual(products["P1"]["bag_size_kg"], Decimal("45"))

            r_path = Path(tmp) / "rates.csv"
            with open(r_path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["season", "N", "P", "K", "S"])
                w.writerow(["Kharif", "47.02", "28.72", "2.38", "1.89"])
            rates = load_rates(r_path)
            self.assertEqual(rates["Kharif"]["N"], Decimal("47.02"))


if __name__ == "__main__":
    unittest.main()
