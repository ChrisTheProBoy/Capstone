"""Unit tests for Module 2: Inventory & Reconciliation Engine."""

import csv
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from src.dispatch_manager import reset_dispatches
from src.inventory import (
    acknowledge_receipt,
    deduct_stock,
    get_available_stock,
    load_dispatches,
    reconcile_stock,
    record_transfer,
    set_opening_stock,
    validate_stock,
)
from src.receipt_manager import reset_receipts
from src.stock_ledger import reset_ledger
from src.transfer_manager import reset_transfers


class TestInventory(unittest.TestCase):
    def setUp(self) -> None:
        reset_dispatches()
        reset_receipts()
        reset_ledger()
        reset_transfers()

    def test_opening_stock_calculation(self) -> None:
        set_opening_stock("D-01", "P-UREA", 50)
        res = get_available_stock("D-01", "P-UREA")
        self.assertEqual(res["available_stock"], 50)

    def test_unacknowledged_and_acknowledged_receipts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d_path = Path(tmp) / "dispatches.csv"
            with open(d_path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["dispatch_id", "receipt_id", "manufacturer_id", "dealer_id", "product_id", "quantity", "mode", "dispatch_date"])
                w.writerow(["DSP-1", "RCP-1", "M-01", "D-01", "P-UREA", "100", "rake", "2026-06-01"])
            load_dispatches(d_path)

        # Unacknowledged receipt must NOT increase available book stock
        self.assertEqual(get_available_stock("D-01", "P-UREA")["available_stock"], 0)

        # Acknowledge receipt -> becomes saleable
        ack = acknowledge_receipt("RCP-1")
        self.assertTrue(ack["acknowledged"])
        self.assertEqual(get_available_stock("D-01", "P-UREA")["available_stock"], 100)

    def test_selling_last_available_bag(self) -> None:
        set_opening_stock("D-01", "P-UREA", 1)
        val = validate_stock("D-01", "P-UREA", 1)
        self.assertTrue(val["valid"])
        self.assertEqual(val["accepted_quantity"], 1)
        self.assertEqual(val["rejected_quantity"], 0)

        ded = deduct_stock("D-01", "P-UREA", 1)
        self.assertTrue(ded["deducted"])
        self.assertEqual(ded["remaining_stock"], 0)

    def test_selling_more_than_available_stock(self) -> None:
        set_opening_stock("D-01", "P-UREA", 10)
        val = validate_stock("D-01", "P-UREA", 15)
        self.assertTrue(val["valid"])
        self.assertEqual(val["accepted_quantity"], 10)
        self.assertEqual(val["rejected_quantity"], 5)
        self.assertEqual(val["rule_ids"], ["BR-07"])

    def test_negative_stock_prevention(self) -> None:
        set_opening_stock("D-01", "P-UREA", 5)
        ded = deduct_stock("D-01", "P-UREA", 10)
        self.assertFalse(ded["deducted"])
        self.assertEqual(ded["deducted_quantity"], 0)
        self.assertEqual(ded["remaining_stock"], 5)
        self.assertEqual(ded["rule_ids"], ["BR-07"])

    def test_incoming_and_outgoing_transfers(self) -> None:
        set_opening_stock("D-01", "P-UREA", 40)
        set_opening_stock("D-02", "P-UREA", 10)
        tr = record_transfer({
            "from_dealer_id": "D-01",
            "to_dealer_id": "D-02",
            "product_id": "P-UREA",
            "quantity": 15,
        })
        self.assertTrue(tr["accepted"])
        self.assertEqual(get_available_stock("D-01", "P-UREA")["available_stock"], 25)
        self.assertEqual(get_available_stock("D-02", "P-UREA")["available_stock"], 25)

    def test_exactly_0_5_percent_variance_tolerated(self) -> None:
        set_opening_stock("D-01", "P-UREA", 100)
        # Throughput = 1000 -> 0.5% tolerance = 5
        rec = reconcile_stock(
            dealer_id="D-01",
            product_id="P-UREA",
            physical_stock=95,
            throughput=1000,
            subsidy_per_bag=Decimal("900.00"),
            manufacturer_id="M-01",
        )
        self.assertEqual(rec["variance"], Decimal("5"))
        self.assertEqual(rec["tolerance"], Decimal("5.000"))
        self.assertEqual(rec["excess_bags"], Decimal("0"))
        self.assertEqual(rec["recovery_amount"], Decimal("0.00"))
        self.assertEqual(rec["rule_ids"], [])

    def test_variance_above_0_5_percent_and_recovery_amount(self) -> None:
        set_opening_stock("D-01", "P-UREA", 100)
        # Throughput = 1000 -> 0.5% tolerance = 5; physical = 92 -> variance = 8 -> excess = 3
        rec = reconcile_stock(
            dealer_id="D-01",
            product_id="P-UREA",
            physical_stock=92,
            throughput=1000,
            subsidy_per_bag=Decimal("900.00"),
            manufacturer_id="M-01",
        )
        self.assertEqual(rec["variance"], Decimal("8"))
        self.assertEqual(rec["excess_bags"], Decimal("3.000"))
        self.assertEqual(rec["recovery_amount"], Decimal("2700.00"))
        self.assertEqual(rec["rule_ids"], ["BR-08"])
        self.assertEqual(rec["manufacturer_id"], "M-01")

    def test_product_wise_stock_separation(self) -> None:
        set_opening_stock("D-01", "P-UREA", 30)
        set_opening_stock("D-01", "P-DAP", 12)
        self.assertEqual(get_available_stock("D-01", "P-UREA")["available_stock"], 30)
        self.assertEqual(get_available_stock("D-01", "P-DAP")["available_stock"], 12)


if __name__ == "__main__":
    unittest.main()
