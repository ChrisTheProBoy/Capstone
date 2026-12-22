"""Core business rules engine for PS-200 Fertiliser DBT Subsidy."""

import math
from decimal import Decimal
from typing import Dict, List, Optional, Union

from src.farmer_manager import get_farmer_season_purchases
from src.product_manager import load_products
from src.rate_manager import load_rates
from src.season_manager import get_season
from src.subsidy_calculator import calculate_subsidy

UREA_PERMITTED_MRP = Decimal("242")
MAX_TRANSACTION_BAGS = 50
MAX_SEASONAL_UREA_BAGS = 50
MIN_SEASONAL_UREA_BAGS = 1
UREA_BAGS_PER_ACRE = Decimal("2")

# Log of failed authentication decisions
_FAILED_SALE_DECISIONS: List[dict] = []


def calculate_urea_cap(landholding: Union[Decimal, float, int, str]) -> dict:
    """Calculate seasonal urea bag cap for a farmer's landholding (BR-05).

    - Maximum 2 bags per acre, rounded down to whole bags.
    - Minimum 1 bag.
    - Absolute maximum 50 bags.
    """
    acres = Decimal(str(landholding))
    raw_bags = math.floor(acres * UREA_BAGS_PER_ACRE)
    cap = max(MIN_SEASONAL_UREA_BAGS, min(MAX_SEASONAL_UREA_BAGS, raw_bags))
    return {
        "landholding": acres,
        "urea_cap": cap,
        "rule_id": "BR-05",
    }


def get_remaining_seasonal_allowance(
    farmer_id: str,
    season: str,
    landholding: Union[Decimal, float, int, str] = 1,
    previous_quantity: Optional[int] = None,
) -> dict:
    """Return remaining seasonal urea allowance for a farmer in a season."""
    cap = calculate_urea_cap(landholding)["urea_cap"]
    used = (
        int(previous_quantity)
        if previous_quantity is not None
        else get_farmer_season_purchases(farmer_id, season)
    )
    remaining = max(0, cap - used)
    return {
        "farmer_id": farmer_id,
        "season": season,
        "seasonal_cap": cap,
        "used_quantity": used,
        "remaining_allowance": remaining,
        "rule_id": "BR-05",
    }


def get_failed_sale_decisions() -> List[dict]:
    """Return recorded failed authentication sale decisions."""
    return list(_FAILED_SALE_DECISIONS)


def clear_failed_sale_decisions() -> None:
    """Clear recorded failed authentication sale decisions (for tests)."""
    _FAILED_SALE_DECISIONS.clear()


def validate_sale(
    sale: dict,
    farmer: dict,
    product: dict,
    previous_quantity: int = 0,
    rates: Optional[Dict[str, Dict[str, Decimal]]] = None,
) -> dict:
    """Validate a fertiliser sale against BR-01 through BR-11.

    Returns a structured dictionary:
    {
        "accepted": bool,
        "accepted_quantity": int,
        "rejected_quantity": int,
        "rule_ids": list[str],
        "subsidy": Decimal,
    }
    """
    requested_qty = int(sale.get("quantity", 0))
    if requested_qty <= 0:
        return {
            "accepted": False,
            "accepted_quantity": 0,
            "rejected_quantity": max(0, requested_qty),
            "rule_ids": ["BR-04"],
            "subsidy": Decimal("0.00"),
        }

    # BR-03: Aadhaar biometric or OTP authentication
    auth_type = str(sale.get("auth_type", "")).strip().lower()
    authenticated = bool(sale.get("authenticated", False))
    if auth_type not in {"biometric", "otp"} or not authenticated:
        decision = {
            "accepted": False,
            "accepted_quantity": 0,
            "rejected_quantity": requested_qty,
            "rule_ids": ["BR-03"],
            "subsidy": Decimal("0.00"),
        }
        _FAILED_SALE_DECISIONS.append(
            {
                "sale_id": sale.get("sale_id"),
                "farmer_id": farmer.get("farmer_id"),
                "product_id": product.get("product_id"),
                "auth_type": auth_type,
                "reason": "Authentication failed",
                "rule_id": "BR-03",
            }
        )
        return decision

    # BR-02: MRP validation (Urea MRP is Rs 242 per 45 kg bag)
    product_type = str(product.get("product_type", "")).strip().lower()
    permitted_mrp = (
        UREA_PERMITTED_MRP
        if product_type == "urea"
        else Decimal(str(product.get("mrp", "0")))
    )
    sale_mrp = Decimal(str(sale.get("mrp", permitted_mrp)))
    if permitted_mrp > 0 and sale_mrp > permitted_mrp:
        return {
            "accepted": False,
            "accepted_quantity": 0,
            "rejected_quantity": requested_qty,
            "rule_ids": ["BR-02"],
            "subsidy": Decimal("0.00"),
        }

    rule_ids: List[str] = []
    accepted_qty = requested_qty

    # BR-04: Per-transaction cap (max 50 bags of one product per farmer per transaction)
    if accepted_qty > MAX_TRANSACTION_BAGS:
        accepted_qty = MAX_TRANSACTION_BAGS
        rule_ids.append("BR-04")

    # BR-05: Seasonal urea cap (2 bags/acre, floor, min 1, max 50, partial acceptance)
    if product_type == "urea":
        season_info = get_season(sale["sale_date"])
        allowance = get_remaining_seasonal_allowance(
            farmer_id=str(farmer.get("farmer_id", "")),
            season=season_info["season_year"],
            landholding=farmer.get("landholding", 0),
            previous_quantity=previous_quantity,
        )
        remaining = allowance["remaining_allowance"]
        if accepted_qty > remaining:
            accepted_qty = remaining
            if "BR-05" not in rule_ids:
                rule_ids.append("BR-05")

    rejected_qty = requested_qty - accepted_qty
    accepted = accepted_qty > 0

    subsidy = Decimal("0.00")
    if accepted and rates is not None:
        sub_result = calculate_subsidy(product, accepted_qty, sale["sale_date"], rates)
        subsidy = sub_result["subsidy"]

    return {
        "accepted": accepted,
        "accepted_quantity": accepted_qty,
        "rejected_quantity": rejected_qty,
        "rule_ids": rule_ids,
        "subsidy": subsidy,
    }
