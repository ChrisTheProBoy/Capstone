"""Dealer-to-dealer stock transfer management."""

from typing import List

from src.stock_ledger import (
    get_book_stock,
    record_incoming_transfer,
    record_outgoing_transfer,
)

_TRANSFERS: List[dict] = []


def record_transfer(transfer: dict) -> dict:
    """Record a dealer-to-dealer stock transfer.

    Expected keys: from_dealer_id, to_dealer_id, product_id, quantity.
    Prevents negative stock on the sending dealer.
    """
    from_dealer = str(transfer["from_dealer_id"])
    to_dealer = str(transfer["to_dealer_id"])
    product_id = str(transfer["product_id"])
    quantity = int(transfer["quantity"])

    if quantity <= 0:
        return {
            "accepted": False,
            "reason": "Transfer quantity must be positive",
            "rule_ids": ["BR-07"],
        }

    available = get_book_stock(from_dealer, product_id)
    if quantity > available:
        return {
            "accepted": False,
            "available_stock": available,
            "requested_quantity": quantity,
            "reason": "Insufficient stock for transfer",
            "rule_ids": ["BR-07"],
        }

    record_outgoing_transfer(from_dealer, product_id, quantity)
    record_incoming_transfer(to_dealer, product_id, quantity)

    record = {
        "transfer_id": transfer.get("transfer_id", f"TR-{len(_TRANSFERS) + 1}"),
        "from_dealer_id": from_dealer,
        "to_dealer_id": to_dealer,
        "product_id": product_id,
        "quantity": quantity,
        "status": "completed",
    }
    _TRANSFERS.append(record)
    return {"accepted": True, **record, "rule_ids": []}


def get_transfers() -> List[dict]:
    """Return all recorded transfers."""
    return list(_TRANSFERS)


def reset_transfers() -> None:
    """Clear in-memory transfers (useful for tests)."""
    _TRANSFERS.clear()
