"""Receipt acknowledgement management.

Receipts become saleable only after POS acknowledgement.
Unacknowledged receipts must never increase available book stock.
"""

from typing import Dict

_RECEIPTS: Dict[str, dict] = {}


def register_receipt(
    receipt_id: str,
    dealer_id: str,
    product_id: str,
    quantity: int,
    manufacturer_id: str = "",
) -> dict:
    """Register an incoming receipt as unacknowledged."""
    record = {
        "receipt_id": receipt_id,
        "dealer_id": dealer_id,
        "product_id": product_id,
        "quantity": int(quantity),
        "manufacturer_id": manufacturer_id,
        "acknowledged": False,
    }
    _RECEIPTS[receipt_id] = record
    return dict(record)


def get_receipt(receipt_id: str) -> dict:
    """Return a receipt record by ID."""
    return _RECEIPTS.get(receipt_id, {})


def mark_receipt_acknowledged(receipt_id: str) -> dict:
    """Mark a receipt as acknowledged and return the updated record."""
    if receipt_id not in _RECEIPTS:
        raise KeyError(f"Receipt not found: {receipt_id}")
    _RECEIPTS[receipt_id]["acknowledged"] = True
    return dict(_RECEIPTS[receipt_id])


def reset_receipts() -> None:
    """Clear in-memory receipts (useful for tests)."""
    _RECEIPTS.clear()
