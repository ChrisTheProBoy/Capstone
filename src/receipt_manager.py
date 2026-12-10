"""Receipt acknowledgement (BR-07).

A receipt is created for every manufacturer dispatch. It becomes saleable
only after POS acknowledgement. The receipt book itself keeps no stock
value; the engine moves acknowledged quantity into the stock ledger.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional

from .models import Receipt, to_qty, utcnow


class ReceiptBook:
    def __init__(self) -> None:
        self._items: dict[str, Receipt] = {}

    def create(
        self,
        dispatch_id: str,
        dealer_id: str,
        product_id: str,
        quantity: Any,
        manufacturer_id: str = "",
        mode: str = "truck",
        receipt_id: str = "",
    ) -> Receipt:
        rid = receipt_id or f"RCPT-{dispatch_id}"
        if rid in self._items:
            raise ValueError(f"duplicate receipt_id: {rid}")
        receipt = Receipt(
            receipt_id=rid,
            dispatch_id=dispatch_id,
            manufacturer_id=manufacturer_id,
            dealer_id=dealer_id,
            product_id=product_id,
            quantity=to_qty(quantity),
            mode=mode,
        )
        self._items[rid] = receipt
        return receipt

    def get(self, receipt_id: str) -> Optional[Receipt]:
        return self._items.get(receipt_id)

    def by_dispatch(self, dispatch_id: str) -> Optional[Receipt]:
        for receipt in self._items.values():
            if receipt.dispatch_id == dispatch_id:
                return receipt
        return None

    def acknowledge(self, receipt_id: str) -> Receipt:
        receipt = self._items.get(receipt_id)
        if receipt is None:
            raise KeyError(receipt_id)
        if receipt.acknowledged_at is None:
            receipt.acknowledged_at = utcnow()
        return receipt

    def list(
        self, dealer_id: Optional[str] = None, pending_only: bool = False
    ) -> list[Receipt]:
        items = list(self._items.values())
        if dealer_id:
            items = [r for r in items if r.dealer_id == dealer_id]
        if pending_only:
            items = [r for r in items if not r.acknowledged]
        return items

    def pending_quantity(self, dealer_id: Optional[str] = None) -> Decimal:
        return sum(
            (r.quantity for r in self.list(dealer_id, pending_only=True)), Decimal("0")
        )

    def acknowledged_quantity(self, dealer_id: Optional[str] = None) -> Decimal:
        return sum(
            (r.quantity for r in self.list(dealer_id) if r.acknowledged), Decimal("0")
        )
