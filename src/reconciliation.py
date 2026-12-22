"""Monthly stock reconciliation and subsidy recovery (BR-08)."""

import csv
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Dict, Union

from src.stock_ledger import get_book_stock

TOLERANCE_RATE = Decimal("0.005")  # 0.5%
PAISE = Decimal("0.01")


def load_physical_counts(path: Union[str, Path]) -> Dict[tuple, int]:
    """Load monthly physical stock counts from CSV keyed by (dealer_id, product_id)."""
    counts: Dict[tuple, int] = {}
    with open(path, mode="r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            dealer_id = (row.get("dealer_id") or "").strip()
            product_id = (row.get("product_id") or "").strip()
            if not dealer_id or not product_id:
                continue
            counts[(dealer_id, product_id)] = int(row.get("physical_stock") or 0)
    return counts


def reconcile_stock(
    dealer_id: str,
    product_id: str,
    physical_stock: int,
    throughput: int,
    subsidy_per_bag: Union[Decimal, float, int, str] = Decimal("0"),
    manufacturer_id: str = "",
) -> dict:
    """Reconcile book stock against physical stock (BR-08).

    - Variance = Book stock - Physical stock
    - Tolerance = 0.5% of monthly throughput (exact 0.5% is tolerated)
    - Recovery begins only when variance > tolerance
    """
    book_stock = get_book_stock(dealer_id, product_id)
    variance = Decimal(book_stock - int(physical_stock))
    tolerance = (Decimal(str(throughput)) * TOLERANCE_RATE)

    if variance > tolerance:
        excess_bags = variance - tolerance
        rule_ids = ["BR-08"]
    else:
        excess_bags = Decimal("0")
        rule_ids = []

    sub_bag = Decimal(str(subsidy_per_bag))
    recovery_amount = (excess_bags * sub_bag).quantize(PAISE, rounding=ROUND_HALF_UP)

    return {
        "dealer_id": dealer_id,
        "product_id": product_id,
        "manufacturer_id": manufacturer_id,
        "book_stock": book_stock,
        "physical_stock": int(physical_stock),
        "variance": variance,
        "tolerance": tolerance,
        "excess_bags": excess_bags,
        "recovery_amount": recovery_amount,
        "rule_ids": rule_ids,
    }
