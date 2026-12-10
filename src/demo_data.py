"""Demo data for the dashboard. Not used by the engine or the tests."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from .inventory import InventoryEngine

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
PERIOD = "2026-11"
DEMO_SUBSIDY = Decimal("450")

DEALERS = [
    {
        "dealer_id": "DLR-101",
        "name": "Agri Bharat Seeds & Fertiliser",
        "district": "Nashik",
        "state": "Maharashtra",
    },
    {
        "dealer_id": "DLR-102",
        "name": "Shree Krishna Agro Centre",
        "district": "Pune",
        "state": "Maharashtra",
    },
    {
        "dealer_id": "DLR-103",
        "name": "Vidarbha Krishi Bhandar",
        "district": "Nagpur",
        "state": "Maharashtra",
    },
    {
        "dealer_id": "DLR-104",
        "name": "Godavari Farm Services",
        "district": "Nashik",
        "state": "Maharashtra",
    },
]

PRODUCTS = [
    {"product_id": "UREA-46", "name": "Urea 46% N", "pack": "45 kg"},
    {"product_id": "DAP-18-46", "name": "DAP 18-46-0", "pack": "50 kg"},
    {"product_id": "MOP-60", "name": "MOP 60% K2O", "pack": "50 kg"},
]

MANUFACTURERS = {
    "MFG-001": "Coromandel International",
    "MFG-002": "IFFCO",
    "MFG-003": "RCF",
}

THROUGHPUT = {
    ("DLR-101", "UREA-46"): Decimal("1000"),
    ("DLR-101", "DAP-18-46"): Decimal("600"),
    ("DLR-102", "UREA-46"): Decimal("800"),
    ("DLR-102", "MOP-60"): Decimal("400"),
    ("DLR-103", "UREA-46"): Decimal("900"),
    ("DLR-103", "DAP-18-46"): Decimal("500"),
    ("DLR-104", "UREA-46"): Decimal("200"),
}

ACKNOWLEDGED = [
    "RCPT-DSP-1001",
    "RCPT-DSP-1002",
    "RCPT-DSP-1003",
    "RCPT-DSP-1004",
    "RCPT-DSP-1005",
    "RCPT-DSP-1006",
]

SALES = [
    ("DLR-101", "UREA-46", 604),
    ("DLR-101", "DAP-18-46", 210),
    ("DLR-102", "UREA-46", 300),
    ("DLR-102", "MOP-60", 60),
    ("DLR-103", "UREA-46", 150),
    ("DLR-103", "DAP-18-46", 95),
]

TRANSFERS = [
    {
        "transfer_id": "TRF-2001",
        "from_dealer_id": "DLR-101",
        "to_dealer_id": "DLR-104",
        "product_id": "UREA-46",
        "quantity": 40,
        "from_district": "Nashik",
        "to_district": "Nashik",
    },
    {
        "transfer_id": "TRF-2002",
        "from_dealer_id": "DLR-102",
        "to_dealer_id": "DLR-103",
        "product_id": "MOP-60",
        "quantity": 25,
        "from_district": "Pune",
        "to_district": "Nagpur",
    },
]


def build_engine() -> InventoryEngine:
    engine = InventoryEngine(subsidy_per_bag=DEMO_SUBSIDY)
    engine.load_opening_stock(str(DATA_DIR / "opening_stock.csv"))
    engine.load_dispatches(str(DATA_DIR / "dispatches.csv"))
    for receipt_id in ACKNOWLEDGED:
        engine.acknowledge_receipt(receipt_id)
    for dealer_id, product_id, quantity in SALES:
        engine.deduct_stock(dealer_id, product_id, quantity, reference="POS")
    for transfer in TRANSFERS:
        engine.record_transfer(transfer)
    engine.load_physical_counts(str(DATA_DIR / "physical_counts.csv"))
    return engine
