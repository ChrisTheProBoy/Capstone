"""End-to-end tests for the PS-200 transaction and integration engine.

Run from the project root:
    python -m unittest discover -s tests -t .
"""

from __future__ import annotations

import csv
import json
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from main import run_pipeline  # noqa: E402
from src.claims import ClaimsCalculator  # noqa: E402
from src.common import SaleDecision  # noqa: E402

SALES_COLUMNS = [
    "transaction_id",
    "dealer_id",
    "farmer_id",
    "product_id",
    "manufacturer_id",
    "pos_device_id",
    "sale_date",
    "sale_time",
    "quantity",
    "selling_price",
    "authentication_type",
    "authentication_status",
]

FARMER_COLUMNS = ["farmer_id", "farmer_name", "district", "state", "status", "seasonal_allowance_bags"]
DEALER_COLUMNS = ["dealer_id", "dealer_name", "district", "state", "status"]
PRODUCT_COLUMNS = ["product_id", "product_name", "manufacturer_id", "mrp", "subsidy_per_bag", "unit"]
INVENTORY_COLUMNS = ["dealer_id", "product_id", "opening_stock_bags"]
RECONCILIATION_COLUMNS = ["dealer_id", "product_id", "physical_count_bags", "counted_on"]


def sale(
    transaction_id: str,
    farmer_id: str,
    quantity: str,
    *,
    sale_date: str = "2026-07-06",
    sale_time: str = "10:00:00",
    dealer_id: str = "D1",
    product_id: str = "P1",
    selling_price: str = "1200.00",
    auth_type: str = "AADHAAR",
    auth_status: str = "SUCCESS",
    device_id: str = "DEV1",
    manufacturer_id: str = "",
) -> dict:
    return {
        "transaction_id": transaction_id,
        "dealer_id": dealer_id,
        "farmer_id": farmer_id,
        "product_id": product_id,
        "manufacturer_id": manufacturer_id,
        "pos_device_id": device_id,
        "sale_date": sale_date,
        "sale_time": sale_time,
        "quantity": quantity,
        "selling_price": selling_price,
        "authentication_type": auth_type,
        "authentication_status": auth_status,
    }


class PipelineTest(unittest.TestCase):
    """Base class: builds a temporary data directory and runs the pipeline."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ps200_test_"))
        self.data = self.tmp / "data"
        self.data.mkdir()
        self.out = self.tmp / "outputs"
        self.farmers = [
            {
                "farmer_id": f"F{index:02d}",
                "farmer_name": f"Farmer {index}",
                "district": "Pune",
                "state": "Maharashtra",
                "status": "ACTIVE",
                "seasonal_allowance_bags": "",
            }
            for index in range(1, 41)
        ]
        self.dealers = [
            {"dealer_id": "D1", "dealer_name": "Dealer One", "district": "Pune", "state": "MH", "status": "ACTIVE"},
            {"dealer_id": "D2", "dealer_name": "Dealer Two", "district": "Pune", "state": "MH", "status": "ACTIVE"},
        ]
        self.products = [
            {"product_id": "P1", "product_name": "Urea", "manufacturer_id": "M1", "mrp": "1200.00", "subsidy_per_bag": "150.50", "unit": "BAG"},
            {"product_id": "P2", "product_name": "DAP", "manufacturer_id": "M2", "mrp": "900.00", "subsidy_per_bag": "100.00", "unit": "BAG"},
        ]
        self.inventory = [
            {"dealer_id": "D1", "product_id": "P1", "opening_stock_bags": "1000"},
            {"dealer_id": "D1", "product_id": "P2", "opening_stock_bags": "1000"},
            {"dealer_id": "D2", "product_id": "P1", "opening_stock_bags": "1000"},
        ]
        self.reconciliation: list = []

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers ----------------------------------------------------------
    def write_csv(self, name: str, columns: list, rows: list) -> None:
        with (self.data / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            for row in rows:
                writer.writerow({column: row.get(column, "") for column in columns})

    def set_allowance(self, farmer_id: str, allowance: str) -> None:
        for farmer in self.farmers:
            if farmer["farmer_id"] == farmer_id:
                farmer["seasonal_allowance_bags"] = allowance

    def set_stock(self, dealer_id: str, product_id: str, stock: str) -> None:
        for row in self.inventory:
            if row["dealer_id"] == dealer_id and row["product_id"] == product_id:
                row["opening_stock_bags"] = stock
                return
        self.inventory.append(
            {"dealer_id": dealer_id, "product_id": product_id, "opening_stock_bags": stock}
        )

    def execute(self, sales: list, config: dict | None = None) -> dict:
        self.write_csv("pos_sales.csv", SALES_COLUMNS, sales)
        self.write_csv("farmers.csv", FARMER_COLUMNS, self.farmers)
        self.write_csv("dealers.csv", DEALER_COLUMNS, self.dealers)
        self.write_csv("products.csv", PRODUCT_COLUMNS, self.products)
        self.write_csv("inventory.csv", INVENTORY_COLUMNS, self.inventory)
        if self.reconciliation:
            self.write_csv("stock_reconciliation.csv", RECONCILIATION_COLUMNS, self.reconciliation)
        config_path = None
        if config:
            config_path = self.tmp / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
        return run_pipeline(self.data, self.out, config_path)

    def rows(self, name: str) -> list:
        with (self.out / name).open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))

    def decision(self, transaction_id: str) -> dict:
        for row in self.rows("sale_decisions.csv"):
            if row["transaction_id"] == transaction_id:
                return row
        self.fail(f"no decision for {transaction_id}")

    def closing_stock(self, dealer_id: str = "D1", product_id: str = "P1") -> str:
        for row in self.rows("dealer_reconciliation.csv"):
            if row["dealer_id"] == dealer_id and row["product_id"] == product_id:
                return row["closing_expected_bags"]
        self.fail(f"no reconciliation row for {dealer_id}/{product_id}")

    # -- transaction decisions -------------------------------------------
    def test_successful_authenticated_sale(self) -> None:
        self.execute([sale("T1", "F01", "5")])
        row = self.decision("T1")
        self.assertEqual(row["status"], "ACCEPTED")
        self.assertEqual(row["accepted_quantity"], "5.000")
        self.assertEqual(row["rejected_quantity"], "0.000")
        self.assertEqual(row["subsidy_quantity"], "5.000")
        self.assertEqual(row["subsidy_amount"], "752.50")
        self.assertEqual(row["season"], "KHARIF")
        self.assertIn("BR-07", row["rule_ids"])
        self.assertEqual(self.closing_stock(), "995.000")

    def test_failed_authentication(self) -> None:
        self.execute([sale("T1", "F01", "5", auth_status="FAILED")])
        row = self.decision("T1")
        self.assertEqual(row["status"], "REJECTED")
        self.assertEqual(row["accepted_quantity"], "0.000")
        self.assertEqual(row["subsidy_quantity"], "0.000")
        self.assertIn("BR-02", row["rule_ids"])
        self.assertEqual(self.closing_stock(), "1000.000")
        rejected = self.rows("rejected_transactions.csv")
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]["rule_id"], "BR-02")

    def test_mrp_violation(self) -> None:
        self.execute([sale("T1", "F01", "5", selling_price="1300.00")])
        row = self.decision("T1")
        self.assertEqual(row["status"], "REJECTED")
        self.assertIn("BR-01", row["rule_ids"])
        self.assertIn("MRP", row["reason"])
        self.assertEqual(self.closing_stock(), "1000.000")

    def test_seasonal_cap(self) -> None:
        self.set_allowance("F01", "10")
        self.execute(
            [
                sale("T1", "F01", "8", sale_time="10:00:00"),
                sale("T2", "F01", "8", sale_time="11:00:00"),
            ]
        )
        first = self.decision("T1")
        second = self.decision("T2")
        self.assertEqual(first["status"], "ACCEPTED")
        self.assertEqual(second["status"], "PARTIAL")
        self.assertEqual(second["accepted_quantity"], "2.000")
        self.assertEqual(second["rejected_quantity"], "6.000")
        self.assertIn("BR-04", second["rule_ids"])
        self.assertEqual(self.closing_stock(), "990.000")

    def test_partial_acceptance(self) -> None:
        self.set_stock("D1", "P1", "3")
        self.execute([sale("T1", "F01", "5")])
        row = self.decision("T1")
        self.assertEqual(row["status"], "PARTIAL")
        self.assertEqual(row["accepted_quantity"], "3.000")
        self.assertEqual(row["rejected_quantity"], "2.000")
        self.assertEqual(row["subsidy_quantity"], "3.000")
        self.assertIn("BR-05", row["rule_ids"])
        self.assertEqual(self.closing_stock(), "0.000")

    def test_insufficient_stock(self) -> None:
        self.set_stock("D1", "P1", "0")
        self.execute([sale("T1", "F01", "5")])
        row = self.decision("T1")
        self.assertEqual(row["status"], "REJECTED")
        self.assertEqual(row["accepted_quantity"], "0.000")
        self.assertIn("BR-05", row["rule_ids"])
        self.assertEqual(self.closing_stock(), "0.000")

    def test_last_available_stock_bag(self) -> None:
        self.set_stock("D1", "P1", "5")
        self.execute(
            [
                sale("T1", "F01", "5", sale_time="10:00:00"),
                sale("T2", "F02", "1", sale_time="11:00:00"),
            ]
        )
        self.assertEqual(self.decision("T1")["status"], "ACCEPTED")
        self.assertEqual(self.decision("T1")["accepted_quantity"], "5.000")
        self.assertEqual(self.decision("T2")["status"], "REJECTED")
        self.assertEqual(self.closing_stock(), "0.000")

    def test_malformed_and_duplicate_records(self) -> None:
        bad = sale("T1", "F01", "")
        duplicate = sale("T2", "F01", "2")
        duplicate["transaction_id"] = "T2"
        self.execute([bad, duplicate, dict(duplicate)])
        by_transaction: dict = {}
        for row in self.rows("sale_decisions.csv"):
            by_transaction.setdefault(row["transaction_id"], []).append(row)
        self.assertIn("DATA-INVALID", by_transaction["T1"][0]["rule_ids"])
        self.assertEqual(by_transaction["T2"][0]["status"], "ACCEPTED")
        self.assertEqual(len(by_transaction["T2"]), 2)
        self.assertEqual(by_transaction["T2"][1]["rule_ids"], "DATA-DUPLICATE")
        rejected = self.rows("rejected_transactions.csv")
        self.assertEqual(len(rejected), 2)
        self.assertIn("DATA-DUPLICATE", {row["rule_id"] for row in rejected})

    # -- diversion --------------------------------------------------------
    def test_more_than_25_bags_per_farmer_per_day(self) -> None:
        config = {"per_transaction_cap_bags": "50"}
        self.execute(
            [
                sale("T1", "F01", "20", sale_time="09:00:00"),
                sale("T2", "F01", "10", sale_time="10:00:00"),
            ],
            config,
        )
        flags = self.rows("diversion_flags.csv")
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0]["check_code"], "A")
        self.assertEqual(flags[0]["subject"], "F01")
        self.assertEqual(flags[0]["metric"], "30.000")

    def test_exactly_25_bags_does_not_flag(self) -> None:
        config = {"per_transaction_cap_bags": "50"}
        self.execute(
            [
                sale("T1", "F01", "20", sale_time="09:00:00"),
                sale("T2", "F01", "5", sale_time="10:00:00"),
            ],
            config,
        )
        self.assertEqual(self.rows("diversion_flags.csv"), [])

    @staticmethod
    def spread_time(index: int) -> str:
        """Spread sales over hours so the hourly velocity check stays quiet."""
        return f"{8 + (index - 1) // 10:02d}:{(index - 1) % 10:02d}:00"

    def test_top20_concentration_exactly_50_percent(self) -> None:
        sales = [
            sale(f"T{index:03d}", f"F{index:02d}", "2.5", sale_time=self.spread_time(index))
            for index in range(1, 41)
        ]
        self.execute(sales)
        self.assertEqual(self.rows("diversion_flags.csv"), [])

    def test_top20_concentration_above_50_percent(self) -> None:
        sales = []
        for index in range(1, 21):
            sales.append(sale(f"T{index:03d}", f"F{index:02d}", "3", sale_time=self.spread_time(index)))
        for index in range(21, 41):
            sales.append(sale(f"T{index:03d}", f"F{index:02d}", "2", sale_time=self.spread_time(index)))
        self.execute(sales)
        flags = self.rows("diversion_flags.csv")
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0]["check_code"], "B")
        self.assertEqual(flags[0]["metric"], "0.6000")

    def test_exactly_10_sales_per_hour(self) -> None:
        sales = [
            sale(f"T{index:03d}", f"F{index:02d}", "1", sale_time=f"10:{index:02d}:00")
            for index in range(1, 11)
        ]
        self.execute(sales)
        self.assertEqual(self.rows("diversion_flags.csv"), [])

    def test_more_than_10_sales_per_hour(self) -> None:
        sales = [
            sale(f"T{index:03d}", f"F{index:02d}", "1", sale_time=f"10:{index:02d}:00")
            for index in range(1, 12)
        ]
        self.execute(sales)
        flags = self.rows("diversion_flags.csv")
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0]["check_code"], "C")
        self.assertEqual(flags[0]["metric"], "11")

    def test_two_flags_suspend_dealer(self) -> None:
        config = {"per_transaction_cap_bags": "50"}
        sales = [
            sale("T1", "F01", "20", sale_time="09:00:00"),
            sale("T2", "F01", "10", sale_time="10:00:00"),
        ]
        for index in range(1, 12):
            sales.append(
                sale(f"T{index + 10:03d}", f"F{index + 1:02d}", "1", sale_time=f"15:{index:02d}:00")
            )
        self.execute(sales, config)
        suspensions = self.rows("suspended_dealers.csv")
        self.assertEqual(len(suspensions), 1)
        self.assertEqual(suspensions[0]["dealer_id"], "D1")
        self.assertEqual(suspensions[0]["month"], "2026-07")
        self.assertEqual(suspensions[0]["checks"], "A;C")
        weekly = self.rows("weekly_manufacturer_claims.csv")
        self.assertTrue(weekly)
        self.assertEqual(weekly[0]["gross_subsidy"], "0.00")
        self.assertGreater(Decimal(weekly[0]["held_subsidy_suspended_dealers"]), Decimal("0"))

    # -- claims -----------------------------------------------------------
    def test_weekly_claims(self) -> None:
        self.execute([sale("T1", "F01", "5")])
        weekly = self.rows("weekly_manufacturer_claims.csv")
        self.assertEqual(len(weekly), 1)
        self.assertEqual(weekly[0]["manufacturer_id"], "M1")
        self.assertEqual(weekly[0]["week_start"], "2026-07-06")
        self.assertEqual(weekly[0]["week_end"], "2026-07-12")
        self.assertEqual(weekly[0]["gross_subsidy"], "753.00")
        self.assertEqual(weekly[0]["initial_payment_95"], "715.00")
        self.assertEqual(weekly[0]["holdback_5"], "38.00")
        self.assertEqual(weekly[0]["sales_count"], "1")

    def test_monthly_claims(self) -> None:
        self.execute(
            [
                sale("T1", "F01", "5", sale_date="2026-07-06"),
                sale("T2", "F02", "2", sale_date="2026-07-20"),
            ]
        )
        weekly = self.rows("weekly_manufacturer_claims.csv")
        monthly = self.rows("monthly_manufacturer_claims.csv")
        self.assertEqual(len(weekly), 2)
        self.assertEqual(len(monthly), 1)
        self.assertEqual(monthly[0]["month"], "2026-07")
        self.assertEqual(monthly[0]["week_count"], "2")
        self.assertEqual(monthly[0]["gross_subsidy"], "1054.00")
        self.assertEqual(
            Decimal(monthly[0]["gross_subsidy"]),
            sum(Decimal(row["gross_subsidy"]) for row in weekly),
        )

    def test_payment_allocation_95_5(self) -> None:
        self.execute([sale("T1", "F01", "5")])
        weekly = self.rows("weekly_manufacturer_claims.csv")[0]
        gross = Decimal(weekly["gross_subsidy"])
        initial = Decimal(weekly["initial_payment_95"])
        holdback = Decimal(weekly["holdback_5"])
        self.assertEqual(initial + holdback, gross)
        self.assertEqual(initial, Decimal("715.00"))
        self.assertEqual(holdback, Decimal("38.00"))
        payments = self.rows("manufacturer_payments.csv")
        types = {row["payment_type"] for row in payments}
        self.assertIn("WEEKLY_INITIAL_95", types)
        self.assertIn("MONTHLY_HOLDBACK_RELEASE", types)

    def test_recovery_integration(self) -> None:
        self.set_stock("D1", "P1", "10")
        self.reconciliation = [
            {"dealer_id": "D1", "product_id": "P1", "physical_count_bags": "5.5", "counted_on": "2026-07-31"}
        ]
        self.execute([sale("T1", "F01", "4")])
        recovery = self.rows("subsidy_recovery.csv")
        self.assertEqual(len(recovery), 1)
        self.assertEqual(recovery[0]["shortage_quantity"], "0.500")
        self.assertEqual(recovery[0]["recovery_amount"], "75.00")
        monthly = self.rows("monthly_manufacturer_claims.csv")[0]
        self.assertEqual(monthly["recovered_amount"], "75.00")
        self.assertEqual(monthly["holdback_released"], "0.00")
        self.assertEqual(monthly["unrecovered_shortage"], "45.00")
        payments = self.rows("manufacturer_payments.csv")
        self.assertIn("RECOVERY_DEDUCTION", {row["payment_type"] for row in payments})

    def test_no_duplicate_claims(self) -> None:
        sales = [sale("T1", "F01", "5"), sale("T2", "F02", "3", sale_date="2026-07-08")]
        self.execute(sales)
        first = self.rows("weekly_manufacturer_claims.csv")
        first_monthly = self.rows("monthly_manufacturer_claims.csv")
        self.out = self.tmp / "outputs_second"
        self.execute(sales)
        second = self.rows("weekly_manufacturer_claims.csv")
        second_monthly = self.rows("monthly_manufacturer_claims.csv")
        self.assertEqual(first, second)
        self.assertEqual(first_monthly, second_monthly)

        calculator = ClaimsCalculator({"claims": {}})
        decisions = [
            SaleDecision(
                decision_id="DEC-1",
                transaction_id="T1",
                dealer_id="D1",
                farmer_id="F01",
                product_id="P1",
                manufacturer_id="M1",
                pos_device_id="DEV1",
                sale_date="2026-07-06",
                sale_time="10:00:00",
                season="KHARIF",
                requested_quantity=Decimal("5"),
                accepted_quantity=Decimal("5"),
                rejected_quantity=Decimal("0"),
                subsidy_quantity=Decimal("5"),
                selling_price=Decimal("1200"),
                mrp=Decimal("1200"),
                subsidy_per_bag=Decimal("150.50"),
                status="ACCEPTED",
            )
        ]
        first_run = calculator.build_weekly(decisions)
        second_run = calculator.build_weekly(decisions)
        self.assertEqual(len(first_run), 1)
        self.assertEqual(len(second_run), 1)
        self.assertEqual(first_run[0].gross_subsidy, second_run[0].gross_subsidy)
        self.assertGreater(calculator.duplicates_prevented, 0)


if __name__ == "__main__":
    unittest.main()
