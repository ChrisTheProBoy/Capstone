"""Product-wise dealer stock ledger."""

from typing import Dict, Tuple

# (dealer_id, product_id) -> ledger entry
_LEDGER: Dict[Tuple[str, str], dict] = {}


def _ensure_entry(dealer_id: str, product_id: str) -> dict:
    key = (dealer_id, product_id)
    if key not in _LEDGER:
        _LEDGER[key] = {
            "opening_stock": 0,
            "receipts": 0,
            "sales": 0,
            "outgoing_transfers": 0,
            "incoming_transfers": 0,
        }
    return _LEDGER[key]


def set_opening_stock(dealer_id: str, product_id: str, quantity: int) -> dict:
    """Set opening stock for a dealer and product."""
    entry = _ensure_entry(dealer_id, product_id)
    entry["opening_stock"] = int(quantity)
    return dict(entry)


def add_acknowledged_receipt(dealer_id: str, product_id: str, quantity: int) -> dict:
    """Record acknowledged receipt quantity into the ledger."""
    entry = _ensure_entry(dealer_id, product_id)
    entry["receipts"] += int(quantity)
    return dict(entry)


def record_sale_deduction(dealer_id: str, product_id: str, quantity: int) -> dict:
    """Record accepted POS sale deduction."""
    entry = _ensure_entry(dealer_id, product_id)
    entry["sales"] += int(quantity)
    return dict(entry)


def record_outgoing_transfer(dealer_id: str, product_id: str, quantity: int) -> dict:
    """Record outgoing dealer-to-dealer transfer."""
    entry = _ensure_entry(dealer_id, product_id)
    entry["outgoing_transfers"] += int(quantity)
    return dict(entry)


def record_incoming_transfer(dealer_id: str, product_id: str, quantity: int) -> dict:
    """Record incoming dealer-to-dealer transfer."""
    entry = _ensure_entry(dealer_id, product_id)
    entry["incoming_transfers"] += int(quantity)
    return dict(entry)


def get_book_stock(dealer_id: str, product_id: str) -> int:
    """Calculate book stock:

    Opening stock + Receipts - Sales - Outgoing transfers + Incoming transfers
    """
    entry = _ensure_entry(dealer_id, product_id)
    return (
        entry["opening_stock"]
        + entry["receipts"]
        - entry["sales"]
        - entry["outgoing_transfers"]
        + entry["incoming_transfers"]
    )


def get_ledger_entry(dealer_id: str, product_id: str) -> dict:
    """Return a copy of the ledger entry."""
    return dict(_ensure_entry(dealer_id, product_id))


def reset_ledger() -> None:
    """Clear in-memory ledger (useful for tests)."""
    _LEDGER.clear()
