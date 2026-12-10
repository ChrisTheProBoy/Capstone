"""Manufacturer dispatch management: load and store rake/truck dispatches."""

import csv
from pathlib import Path
from typing import Dict, List, Union

_DISPATCHES: Dict[str, dict] = {}


def load_dispatches(path: Union[str, Path]) -> List[dict]:
    """Load dispatch CSV records into memory and return them as a list of dicts."""
    loaded: List[dict] = []
    with open(path, mode="r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            dispatch_id = (row.get("dispatch_id") or row.get("receipt_id") or "").strip()
            if not dispatch_id:
                continue
            record = {
                "dispatch_id": dispatch_id,
                "receipt_id": (row.get("receipt_id") or dispatch_id).strip(),
                "manufacturer_id": (row.get("manufacturer_id") or "").strip(),
                "dealer_id": (row.get("dealer_id") or "").strip(),
                "product_id": (row.get("product_id") or "").strip(),
                "quantity": int(row.get("quantity") or 0),
                "mode": (row.get("mode") or row.get("transport_mode") or "truck").strip().lower(),
                "dispatch_date": (row.get("dispatch_date") or "").strip(),
            }
            _DISPATCHES[dispatch_id] = record
            loaded.append(record)
    return loaded


def get_dispatch(dispatch_id: str) -> dict:
    """Return a dispatch record by ID."""
    return _DISPATCHES.get(dispatch_id, {})


def reset_dispatches() -> None:
    """Clear in-memory dispatches (useful for tests)."""
    _DISPATCHES.clear()
