"""Core Inventory & Reconciliation Engine interface (BR-07, BR-08)."""

from pathlib import Path
from typing import List, Union

from src.dispatch_manager import load_dispatches as _load_dispatches_csv
from src.receipt_manager import (
    get_receipt,
    mark_receipt_acknowledged,
    register_receipt,
)
from src.reconciliation import reconcile_stock
from src.stock_ledger import (
    add_acknowledged_receipt,
    get_book_stock,
    record_sale_deduction,
    set_opening_stock,
)
from src.transfer_manager import record_transfer


def load_dispatches(path: Union[str, Path]) -> List[dict]:
    """Load dispatches from CSV and register them as unacknowledged receipts."""
    dispatches = _load_dispatches_csv(path)
    for d in dispatches:
        register_receipt(
            receipt_id=d["receipt_id"],
            dealer_id=d["dealer_id"],
            product_id=d["product_id"],
            quantity=d["quantity"],
            manufacturer_id=d["manufacturer_id"],
        )
    return dispatches


def acknowledge_receipt(receipt_id: str) -> dict:
    """Acknowledge a receipt in POS so it becomes saleable book stock."""
    existing = get_receipt(receipt_id)
    if not existing:
        raise KeyError(f"Receipt not found: {receipt_id}")
    if existing["acknowledged"]:
        return {
            "acknowledged": True,
            "receipt_id": receipt_id,
            "already_acknowledged": True,
            "quantity": existing["quantity"],
        }

    updated = mark_receipt_acknowledged(receipt_id)
    add_acknowledged_receipt(
        updated["dealer_id"], updated["product_id"], updated["quantity"]
    )
    return {
        "acknowledged": True,
        "receipt_id": receipt_id,
        "already_acknowledged": False,
        "dealer_id": updated["dealer_id"],
        "product_id": updated["product_id"],
        "quantity": updated["quantity"],
    }


def get_available_stock(dealer_id: str, product_id: str) -> dict:
    """Return available POS book stock for a dealer and product."""
    available = get_book_stock(dealer_id, product_id)
    return {
        "dealer_id": dealer_id,
        "product_id": product_id,
        "available_stock": available,
    }


def validate_stock(dealer_id: str, product_id: str, quantity: int) -> dict:
    """Validate whether requested quantity is available in POS book stock (BR-07).

    Supports partial acceptance when available_stock > 0.
    """
    requested = int(quantity)
    available = get_book_stock(dealer_id, product_id)

    if requested <= 0:
        return {
            "valid": False,
            "available_stock": available,
            "accepted_quantity": 0,
            "rejected_quantity": max(0, requested),
            "rule_ids": ["BR-07"],
        }

    if available <= 0:
        return {
            "valid": False,
            "available_stock": available,
            "accepted_quantity": 0,
            "rejected_quantity": requested,
            "rule_ids": ["BR-07"],
        }

    if requested <= available:
        return {
            "valid": True,
            "available_stock": available,
            "accepted_quantity": requested,
            "rejected_quantity": 0,
            "rule_ids": [],
        }

    return {
        "valid": True,
        "available_stock": available,
        "accepted_quantity": available,
        "rejected_quantity": requested - available,
        "rule_ids": ["BR-07"],
    }


def deduct_stock(dealer_id: str, product_id: str, quantity: int) -> dict:
    """Deduct accepted sale quantity from POS book stock, preventing negative stock."""
    qty = int(quantity)
    available = get_book_stock(dealer_id, product_id)
    if qty <= 0 or qty > available:
        return {
            "deducted": False,
            "available_stock": available,
            "deducted_quantity": 0,
            "remaining_stock": available,
            "rule_ids": ["BR-07"],
        }

    record_sale_deduction(dealer_id, product_id, qty)
    remaining = get_book_stock(dealer_id, product_id)
    return {
        "deducted": True,
        "available_stock": available,
        "deducted_quantity": qty,
        "remaining_stock": remaining,
        "rule_ids": [],
    }
