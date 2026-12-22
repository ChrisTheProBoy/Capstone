"""Rate management: load Kharif and Rabi nutrient subsidy rates from CSV."""

import csv
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Dict, Union

from src.season_manager import get_season


def load_rates(path: Union[str, Path]) -> Dict[str, Dict[str, Decimal]]:
    """Load Kharif and Rabi nutrient rates (Rs per kg) from CSV.

    Returns a dict keyed by season ('Kharif', 'Rabi') with N, P, K, S Decimal rates.
    """
    rates: Dict[str, Dict[str, Decimal]] = {}
    with open(path, mode="r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            season = (row.get("season") or "").strip().capitalize()
            if not season:
                continue
            rates[season] = {
                "N": Decimal(str(row.get("N") or row.get("n_rate") or "0")),
                "P": Decimal(str(row.get("P") or row.get("p_rate") or "0")),
                "K": Decimal(str(row.get("K") or row.get("k_rate") or "0")),
                "S": Decimal(str(row.get("S") or row.get("s_rate") or "0")),
            }
    return rates


def get_rates_for_date(
    sale_date: Union[date, datetime, str],
    rates: Dict[str, Dict[str, Decimal]],
) -> dict:
    """Select seasonal nutrient rates based on SALE DATE."""
    season_info = get_season(sale_date)
    season = season_info["season"]
    if season not in rates:
        raise KeyError(f"Rates not found for season: {season}")
    return {
        "season": season,
        "season_year": season_info["season_year"],
        "rates": rates[season],
        "rule_id": "BR-06",
    }
