"""Farmer and dealer management with seasonal purchase tracking."""

import csv
from decimal import Decimal
from pathlib import Path
from typing import Dict, Tuple, Union

# In-memory tracker: (farmer_id, season_key) -> total urea bags purchased
_SEASONAL_PURCHASES: Dict[Tuple[str, str], int] = {}


def load_farmers(path: Union[str, Path]) -> Dict[str, dict]:
    """Load farmer records (farmer_id, landholding in acres) from CSV."""
    farmers: Dict[str, dict] = {}
    with open(path, mode="r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            fid = (row.get("farmer_id") or row.get("id") or "").strip()
            if not fid:
                continue
            farmers[fid] = {
                "farmer_id": fid,
                "name": (row.get("name") or fid).strip(),
                "landholding": Decimal(str(row.get("landholding") or row.get("acres") or "0")),
                "district": (row.get("district") or "").strip(),
            }
    return farmers


def load_dealers(path: Union[str, Path]) -> Dict[str, dict]:
    """Load dealer records from CSV."""
    dealers: Dict[str, dict] = {}
    with open(path, mode="r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            did = (row.get("dealer_id") or row.get("id") or "").strip()
            if not did:
                continue
            dealers[did] = {
                "dealer_id": did,
                "name": (row.get("name") or did).strip(),
                "district": (row.get("district") or "").strip(),
            }
    return dealers


def record_farmer_purchase(farmer_id: str, season: str, quantity: int) -> dict:
    """Record accepted bags for a farmer in a given season."""
    key = (farmer_id, season)
    _SEASONAL_PURCHASES[key] = _SEASONAL_PURCHASES.get(key, 0) + int(quantity)
    return {
        "farmer_id": farmer_id,
        "season": season,
        "total_purchased": _SEASONAL_PURCHASES[key],
    }


def get_farmer_season_purchases(farmer_id: str, season: str) -> int:
    """Return total bags purchased by a farmer in a given season."""
    return _SEASONAL_PURCHASES.get((farmer_id, season), 0)


def reset_purchase_tracker() -> None:
    """Clear in-memory seasonal purchase tracking (useful for tests)."""
    _SEASONAL_PURCHASES.clear()
