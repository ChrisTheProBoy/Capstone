"""Unit tests for the PS-200 Inventory & Reconciliation Engine (BR-07, BR-08)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.inventory import InventoryEngine  # noqa: E402


@pytest.fixture()
def engine() -> InventoryEngine:
    return InventoryEngine(subsidy_per_bag=Decimal("100"))


def add_dispatch(
    engine: InventoryEngine,
    dispatch_id: str = "DSP-1",
    dealer_id: str = "DLR-1",
    product_id: str = "UREA",
    quantity: str = "30",
    manufacturer_id: str = "MFG-1",
    mode: str = "truck",
) -> str:
    """Register one dispatch and its (unacknowledged) receipt."""
    dispatch = engine.dispatches.add(
        {
            "dispatch_id": dispatch_id,
            "manufacturer_id": manufacturer_id,
            "dealer_id": dealer_id,
            "product_id": product_id,
            "quantity": quantity,
            "mode": mode,
        }
    )
    receipt = engine.receipts.create(
        dispatch_id=dispatch.dispatch_id,
        dealer_id=dispatch.dealer_id,
        product_id=dispatch.product_id,
        quantity=dispatch.quantity,
        manufacturer_id=dispatch.manufacturer_id,
        mode=dispatch.mode,
    )
    return receipt.receipt_id


# --------------------------------------------------------------------- opening
def test_opening_stock(engine: InventoryEngine) -> None:
    result = engine.set_opening_stock("DLR-1", "UREA", "100")
    assert result["opening_stock"] == Decimal("100")
    stock = engine.get_available_stock("DLR-1", "UREA")
    assert stock["available_stock"] == Decimal("100")
    assert stock["opening_stock"] == Decimal("100")
    assert stock["acknowledged_receipts"] == Decimal("0")


# -------------------------------------------------------------------- receipts
def test_acknowledged_receipt_increases_stock(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 10)
    receipt_id = add_dispatch(engine, quantity="30")
    result = engine.acknowledge_receipt(receipt_id)
    assert result["ok"] is True
    assert result["available_stock"] == Decimal("40")
    assert engine.get_available_stock("DLR-1", "UREA")["available_stock"] == Decimal("40")


def test_unacknowledged_receipt_is_not_saleable(engine: InventoryEngine) -> None:
    receipt_id = add_dispatch(engine, quantity="30")
    stock = engine.get_available_stock("DLR-1", "UREA")
    assert stock["available_stock"] == Decimal("0")
    assert stock["pending_receipts"] == Decimal("30")

    gate = engine.validate_stock("DLR-1", "UREA", 1)
    assert gate["valid"] is False
    assert gate["accepted_quantity"] == Decimal("0")

    engine.acknowledge_receipt(receipt_id)
    assert engine.get_available_stock("DLR-1", "UREA")["available_stock"] == Decimal("30")
    # A second acknowledgement must not add stock twice.
    again = engine.acknowledge_receipt(receipt_id)
    assert again["already_acknowledged"] is True
    assert engine.get_available_stock("DLR-1", "UREA")["available_stock"] == Decimal("30")


# ------------------------------------------------------------------ stock gate
def test_sell_last_available_bag(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 1)
    result = engine.deduct_stock("DLR-1", "UREA", 1)
    assert result["valid"] is True
    assert result["accepted_quantity"] == Decimal("1")
    assert result["rejected_quantity"] == Decimal("0")
    assert result["remaining_stock"] == Decimal("0")
    assert engine.get_available_stock("DLR-1", "UREA")["available_stock"] == Decimal("0")


def test_sell_more_than_available(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 5)
    result = engine.deduct_stock("DLR-1", "UREA", 6)
    assert result["valid"] is False
    assert result["status"] == "rejected"
    assert result["accepted_quantity"] == Decimal("0")
    assert result["rejected_quantity"] == Decimal("6")
    assert result["remaining_stock"] == Decimal("5")
    assert result["rule_ids"] == ["BR-07"]


def test_partial_sale_is_optional(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 4)
    blocked = engine.deduct_stock("DLR-1", "UREA", 10)
    assert blocked["accepted_quantity"] == Decimal("0")
    assert blocked["available_stock"] == Decimal("4")

    partial = engine.deduct_stock("DLR-1", "UREA", 10, allow_partial=True)
    assert partial["valid"] is False
    assert partial["status"] == "partial"
    assert partial["accepted_quantity"] == Decimal("4")
    assert partial["rejected_quantity"] == Decimal("6")
    assert partial["remaining_stock"] == Decimal("0")


def test_negative_stock_prevented(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 2)
    for _ in range(5):
        result = engine.deduct_stock("DLR-1", "UREA", 3, allow_partial=True)
        assert result["remaining_stock"] >= 0
    assert engine.get_available_stock("DLR-1", "UREA")["available_stock"] == Decimal("0")

    with pytest.raises(ValueError):
        engine.ledger.record("DLR-1", "UREA", "sale", 1)
    assert engine.get_available_stock("DLR-1", "UREA")["available_stock"] == Decimal("0")


# -------------------------------------------------------------------- transfers
def test_incoming_and_outgoing_transfers(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 100)
    engine.set_opening_stock("DLR-2", "UREA", 20)
    result = engine.record_transfer(
        {
            "transfer_id": "TRF-1",
            "from_dealer_id": "DLR-1",
            "to_dealer_id": "DLR-2",
            "product_id": "UREA",
            "quantity": 30,
            "from_district": "Nashik",
            "to_district": "Nashik",
        }
    )
    assert result["ok"] is True
    assert result["status"] == "completed"
    assert result["in_transit"] is False
    assert engine.get_available_stock("DLR-1", "UREA")["available_stock"] == Decimal("70")
    destination = engine.get_available_stock("DLR-2", "UREA")
    assert destination["available_stock"] == Decimal("50")
    assert destination["incoming_transfers"] == Decimal("30")

    balance = engine.ledger.balance("DLR-1", "UREA")
    assert balance["outgoing_transfers"] == Decimal("30")


def test_transfer_rejected_without_stock(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 5)
    result = engine.record_transfer(
        {
            "from_dealer_id": "DLR-1",
            "to_dealer_id": "DLR-2",
            "product_id": "UREA",
            "quantity": 10,
            "from_district": "Nashik",
            "to_district": "Pune",
        }
    )
    assert result["ok"] is False
    assert result["error"] == "insufficient_stock"
    assert engine.get_available_stock("DLR-1", "UREA")["available_stock"] == Decimal("5")


def test_inter_district_in_transit_tracking(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 50)
    result = engine.record_transfer(
        {
            "from_dealer_id": "DLR-1",
            "to_dealer_id": "DLR-2",
            "product_id": "UREA",
            "quantity": 20,
            "from_district": "Nashik",
            "to_district": "Pune",
        }
    )
    assert result["in_transit"] is True
    assert result["status"] == "in_transit"
    assert engine.get_available_stock("DLR-1", "UREA")["available_stock"] == Decimal("30")
    # In transit stock is not counted at the destination yet.
    assert engine.get_available_stock("DLR-2", "UREA")["available_stock"] == Decimal("0")
    assert len(engine.in_transit()) == 1

    received = engine.receive_transfer(result["transfer_id"])
    assert received["ok"] is True
    assert received["available_stock"] == Decimal("20")
    assert engine.in_transit() == []


# ---------------------------------------------------------------- reconciliation
def test_reconciliation_exactly_half_percent_variance(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 100)
    result = engine.reconcile_stock("DLR-1", "UREA", physical_stock=95, throughput=1000)
    assert result["book_stock"] == Decimal("100")
    assert result["variance"] == Decimal("5")
    assert result["tolerance"] == Decimal("5.000")
    assert result["excess_bags"] == Decimal("0")
    assert result["recovery_amount"] == Decimal("0.00")
    assert result["within_tolerance"] is True


def test_reconciliation_variance_above_half_percent(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 100)
    result = engine.reconcile_stock("DLR-1", "UREA", physical_stock=94, throughput=1000)
    assert result["variance"] == Decimal("6")
    assert result["tolerance"] == Decimal("5.000")
    assert result["excess_bags"] == Decimal("1.000")
    assert result["within_tolerance"] is False
    assert result["rule_ids"] == ["BR-08"]


def test_recovery_amount_and_details(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 100)
    add_dispatch(engine, quantity="10", manufacturer_id="MFG-9")
    engine.acknowledge_receipt("RCPT-DSP-1")
    result = engine.reconcile_stock(
        "DLR-1", "UREA", physical_stock=104, throughput=1000, subsidy_per_bag=100
    )
    # book 110, physical 104 -> variance 6, tolerance 5, excess 1 bag
    assert result["book_stock"] == Decimal("110")
    assert result["variance"] == Decimal("6")
    assert result["excess_bags"] == Decimal("1")
    assert result["recovery_amount"] == Decimal("100.00")
    assert result["manufacturer_id"] == "MFG-9"
    assert result["dealer_id"] == "DLR-1"
    assert result["recovery_required"] is True
    assert result["components"]["acknowledged_receipts"] == Decimal("10")

    # Surplus stock gives no recovery.
    surplus = engine.reconcile_stock("DLR-1", "UREA", physical_stock=120, throughput=1000)
    assert surplus["variance"] == Decimal("-10")
    assert surplus["excess_bags"] == Decimal("0")
    assert surplus["recovery_amount"] == Decimal("0.00")


def test_product_wise_stock_separation(engine: InventoryEngine) -> None:
    engine.set_opening_stock("DLR-1", "UREA", 100)
    engine.set_opening_stock("DLR-1", "DAP", 25)
    engine.deduct_stock("DLR-1", "UREA", 40)
    dap = engine.get_available_stock("DLR-1", "DAP")
    urea = engine.get_available_stock("DLR-1", "UREA")
    assert urea["available_stock"] == Decimal("60")
    assert dap["available_stock"] == Decimal("25")
    assert dap["accepted_sales"] == Decimal("0")

    other_dealer = engine.get_available_stock("DLR-2", "UREA")
    assert other_dealer["available_stock"] == Decimal("0")


# ------------------------------------------------------------------- CSV loading
def test_load_dispatches_csv(engine: InventoryEngine, tmp_path: Path) -> None:
    csv_path = tmp_path / "dispatches.csv"
    csv_path.write_text(
        "dispatch_id,manufacturer_id,dealer_id,product_id,quantity,mode,dispatch_date\n"
        "DSP-1,MFG-1,DLR-1,UREA,100,rake,2026-11-01\n"
        "DSP-2,MFG-1,DLR-1,DAP,50,truck,2026-11-02\n"
        "DSP-3,MFG-2,DLR-2,UREA,20,ship,2026-11-03\n"
        "DSP-1,MFG-1,DLR-1,UREA,10,truck,2026-11-04\n",
        encoding="utf-8",
    )
    result = engine.load_dispatches(str(csv_path))
    assert result["loaded"] == 2
    assert result["receipts_created"] == 2
    assert len(result["errors"]) == 2

    stock = engine.get_available_stock("DLR-1", "UREA")
    assert stock["available_stock"] == Decimal("0")
    ack = engine.acknowledge_receipt("RCPT-DSP-1")
    assert ack["available_stock"] == Decimal("100")

    counts = tmp_path / "counts.csv"
    counts.write_text(
        "period,dealer_id,product_id,physical_stock\n"
        "2026-11,DLR-1,UREA,96\n",
        encoding="utf-8",
    )
    loaded_counts = engine.load_physical_counts(str(counts))
    assert loaded_counts["loaded"] == 1
    reconciled = engine.reconcile_stock(
        "DLR-1", "UREA", physical_stock=None, throughput=1000, period="2026-11"
    )
    assert reconciled["physical_stock"] == Decimal("96")
    assert reconciled["variance"] == Decimal("4")
