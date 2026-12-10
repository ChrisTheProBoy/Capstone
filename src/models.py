"""Shared data models and Decimal helpers.

All quantities and money values use Decimal. The helpers reject NaN, Inf
and unparseable text so a bad CSV row cannot poison the ledger.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

ZERO = Decimal("0")
ONE = Decimal("1")


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def to_decimal(value: Any, field_name: str = "value") -> Decimal:
    """Convert a value to Decimal or raise ValueError."""
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, bool) or value is None:
        raise ValueError(f"{field_name} must be a number")
    else:
        text = str(value).strip().replace(",", "")
        if not text:
            raise ValueError(f"{field_name} must not be empty")
        try:
            result = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"{field_name} is not a number: {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"{field_name} must be finite")
    return result


def to_money(value: Any) -> Decimal:
    return to_decimal(value, "amount").quantize(Decimal("0.01"))


def to_qty(value: Any) -> Decimal:
    return to_decimal(value, "quantity").quantize(Decimal("0.001"))


def quantity_text(value: Decimal) -> str:
    """Plain text for a quantity: 20 not 20.000."""
    text = format(value.normalize(), "f")
    return text


@dataclass
class Dispatch:
    dispatch_id: str
    manufacturer_id: str
    dealer_id: str
    product_id: str
    quantity: Decimal
    mode: str
    dispatch_date: str = ""
    receipt_id: str = ""

    def to_dict(self) -> dict:
        return {
            "dispatch_id": self.dispatch_id,
            "manufacturer_id": self.manufacturer_id,
            "dealer_id": self.dealer_id,
            "product_id": self.product_id,
            "quantity": self.quantity,
            "mode": self.mode,
            "dispatch_date": self.dispatch_date,
            "receipt_id": self.receipt_id,
        }


@dataclass
class Receipt:
    receipt_id: str
    dispatch_id: str
    manufacturer_id: str
    dealer_id: str
    product_id: str
    quantity: Decimal
    mode: str = "truck"
    acknowledged_at: Optional[str] = None

    @property
    def acknowledged(self) -> bool:
        return self.acknowledged_at is not None

    def to_dict(self) -> dict:
        return {
            "receipt_id": self.receipt_id,
            "dispatch_id": self.dispatch_id,
            "manufacturer_id": self.manufacturer_id,
            "dealer_id": self.dealer_id,
            "product_id": self.product_id,
            "quantity": self.quantity,
            "mode": self.mode,
            "acknowledged": self.acknowledged,
            "acknowledged_at": self.acknowledged_at,
        }


@dataclass
class LedgerEntry:
    entry_id: str
    dealer_id: str
    product_id: str
    kind: str
    quantity: Decimal
    reference: str = ""
    manufacturer_id: str = ""
    created_at: str = field(default_factory=utcnow)

    def to_dict(self) -> dict:
        return {
            "entry_id": self.entry_id,
            "dealer_id": self.dealer_id,
            "product_id": self.product_id,
            "kind": self.kind,
            "quantity": self.quantity,
            "reference": self.reference,
            "manufacturer_id": self.manufacturer_id,
            "created_at": self.created_at,
        }


@dataclass
class Transfer:
    transfer_id: str
    from_dealer_id: str
    to_dealer_id: str
    product_id: str
    quantity: Decimal
    from_district: str = ""
    to_district: str = ""
    status: str = "completed"
    created_at: str = field(default_factory=utcnow)
    received_at: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "transfer_id": self.transfer_id,
            "from_dealer_id": self.from_dealer_id,
            "to_dealer_id": self.to_dealer_id,
            "product_id": self.product_id,
            "quantity": self.quantity,
            "from_district": self.from_district,
            "to_district": self.to_district,
            "status": self.status,
            "created_at": self.created_at,
            "received_at": self.received_at,
        }
