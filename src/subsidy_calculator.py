"""Subsidy calculation engine (BR-01, BR-11)."""

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Union

from src.rate_manager import get_rates_for_date

PAISE = Decimal("0.01")
KG_PER_TONNE = Decimal("1000")


def _round_paise(amount: Decimal) -> Decimal:
    return amount.quantize(PAISE, rounding=ROUND_HALF_UP)


def calculate_subsidy(
    product: dict,
    quantity: int,
    sale_date: Union[date, datetime, str],
    rates: Dict[str, Dict[str, Decimal]],
) -> dict:
    """Calculate nutrient or fixed urea subsidy for accepted quantity.

    - Urea uses fixed_subsidy_per_tonne.
    - P & K fertilisers use: sum((nutrient_pct * 10 kg) * seasonal_rate_per_kg) per tonne.
    - Subsidy per bag is rounded to paise using ROUND_HALF_UP.
    - Total subsidy = subsidy_per_bag * quantity, rounded to paise.
    """
    if quantity <= 0:
        return {
            "subsidy_per_tonne": Decimal("0.00"),
            "subsidy_per_bag": Decimal("0.00"),
            "subsidy": Decimal("0.00"),
            "season": get_rates_for_date(sale_date, rates)["season"],
            "rule_ids": ["BR-01", "BR-11"],
        }

    product_type = str(product.get("product_type", "")).strip().lower()
    bag_size_kg = Decimal(str(product.get("bag_size_kg", "50")))

    season_rate_info = get_rates_for_date(sale_date, rates)
    season = season_rate_info["season"]
    season_rates = season_rate_info["rates"]

    if product_type == "urea":
        subsidy_per_tonne = Decimal(str(product.get("fixed_subsidy_per_tonne", "0")))
    else:
        n_pct = Decimal(str(product.get("n_pct", "0")))
        p_pct = Decimal(str(product.get("p_pct", "0")))
        k_pct = Decimal(str(product.get("k_pct", "0")))
        s_pct = Decimal(str(product.get("s_pct", "0")))

        subsidy_per_tonne = (
            (n_pct * Decimal("10")) * Decimal(str(season_rates.get("N", "0")))
            + (p_pct * Decimal("10")) * Decimal(str(season_rates.get("P", "0")))
            + (k_pct * Decimal("10")) * Decimal(str(season_rates.get("K", "0")))
            + (s_pct * Decimal("10")) * Decimal(str(season_rates.get("S", "0")))
        )

    raw_per_bag = (subsidy_per_tonne * bag_size_kg) / KG_PER_TONNE
    subsidy_per_bag = _round_paise(raw_per_bag)
    total_subsidy = _round_paise(subsidy_per_bag * Decimal(quantity))

    return {
        "subsidy_per_tonne": _round_paise(subsidy_per_tonne),
        "subsidy_per_bag": subsidy_per_bag,
        "subsidy": total_subsidy,
        "season": season,
        "rule_ids": ["BR-01", "BR-11"],
    }
