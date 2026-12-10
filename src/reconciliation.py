"""Monthly stock reconciliation and subsidy recovery (BR-08).

Book stock = opening + receipts - sales - outgoing transfers + incoming transfers
Variance   = book stock - physical stock
Tolerance  = 0.5% of monthly throughput (exactly 0.5% is tolerated)
Excess     = max(0, variance - tolerance)
Recovery   = excess bags * subsidy per bag
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional

from .config import BR_RECONCILIATION, TOLERANCE_RATE
from .models import ZERO, to_decimal, to_money, to_qty


def compute_reconciliation(
    book_stock: Any,
    physical_stock: Any,
    throughput: Any,
    subsidy_per_bag: Any = ZERO,
    tolerance_rate: Any = TOLERANCE_RATE,
) -> dict:
    """Pure calculation used by the engine and the claims module."""
    book = to_qty(book_stock)
    physical = to_qty(physical_stock)
    monthly_throughput = to_qty(throughput)
    rate = to_decimal(tolerance_rate, "tolerance_rate")
    subsidy = to_decimal(subsidy_per_bag, "subsidy_per_bag")

    if book < ZERO or physical < ZERO or monthly_throughput < ZERO:
        raise ValueError("stocks and throughput must not be negative")
    if rate < ZERO or subsidy < ZERO:
        raise ValueError("tolerance rate and subsidy must not be negative")

    variance = book - physical
    tolerance = (monthly_throughput * rate).quantize(Decimal("0.001"))
    excess_bags = max(ZERO, variance - tolerance).quantize(Decimal("0.001"))
    recovery_amount = to_money(excess_bags * subsidy)

    return {
        "book_stock": book,
        "physical_stock": physical,
        "variance": variance,
        "throughput": monthly_throughput,
        "tolerance": tolerance,
        "tolerance_rate": rate,
        "excess_bags": excess_bags,
        "subsidy_per_bag": subsidy,
        "recovery_amount": recovery_amount,
        "within_tolerance": variance <= tolerance,
        "rule_ids": [BR_RECONCILIATION],
    }


def build_recovery_details(
    dealer_id: str,
    product_id: str,
    manufacturer_id: Optional[str],
    period: Optional[str],
    result: dict,
) -> dict:
    """Structured recovery record for the claims module."""
    return {
        "dealer_id": dealer_id,
        "product_id": product_id,
        "manufacturer_id": manufacturer_id,
        "period": period,
        "book_stock": result["book_stock"],
        "physical_stock": result["physical_stock"],
        "variance": result["variance"],
        "throughput": result["throughput"],
        "tolerance": result["tolerance"],
        "tolerance_rate": result["tolerance_rate"],
        "excess_bags": result["excess_bags"],
        "subsidy_per_bag": result["subsidy_per_bag"],
        "recovery_amount": result["recovery_amount"],
        "recovery_required": result["recovery_amount"] > ZERO,
        "within_tolerance": result["within_tolerance"],
        "rule_ids": list(result["rule_ids"]),
    }
