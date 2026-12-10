"""Product-wise stock ledger per dealer (BR-07).

Book stock = opening stock + acknowledged receipts - accepted sales
             - outgoing transfers + incoming transfers.

Only acknowledged receipts are recorded here. An unacknowledged receipt is
therefore never saleable. Sale and transfer-out entries refuse to push the
balance below zero, even when a caller bypasses the engine.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Iterable, Optional

from .models import LedgerEntry, ZERO, to_decimal, to_qty, utcnow

KIND_OPENING = "opening"
KIND_RECEIPT = "receipt"
KIND_SALE = "sale"
KIND_TRANSFER_IN = "transfer_in"
KIND_TRANSFER_OUT = "transfer_out"

KINDS = (KIND_OPENING, KIND_RECEIPT, KIND_SALE, KIND_TRANSFER_IN, KIND_TRANSFER_OUT)
OUTBOUND_KINDS = (KIND_SALE, KIND_TRANSFER_OUT)


class StockLedger:
    """Append-only ledger with derived per dealer/product balances."""

    def __init__(self) -> None:
        self._entries: list[LedgerEntry] = []
        self._seq = 0

    # ------------------------------------------------------------------ writes
    def record(
        self,
        dealer_id: str,
        product_id: str,
        kind: str,
        quantity: Any,
        reference: str = "",
        manufacturer_id: str = "",
    ) -> LedgerEntry:
        if kind not in KINDS:
            raise ValueError(f"unknown ledger kind: {kind}")
        qty = to_qty(quantity)
        if qty < ZERO:
            raise ValueError("ledger quantity must not be negative")
        if kind in OUTBOUND_KINDS:
            available = self.balance(dealer_id, product_id)["book_stock"]
            if qty > available:
                raise ValueError(
                    f"stock gate: {qty} exceeds available {available} "
                    f"for {dealer_id}/{product_id}"
                )
        self._seq += 1
        entry = LedgerEntry(
            entry_id=f"LED-{self._seq:05d}",
            dealer_id=dealer_id,
            product_id=product_id,
            kind=kind,
            quantity=qty,
            reference=reference,
            manufacturer_id=manufacturer_id,
            created_at=utcnow(),
        )
        self._entries.append(entry)
        return entry

    def set_opening(
        self, dealer_id: str, product_id: str, quantity: Any, reference: str = "opening"
    ) -> LedgerEntry:
        """Set the opening stock. A later call replaces the opening value."""
        qty = to_qty(quantity)
        if qty < ZERO:
            raise ValueError("opening stock must not be negative")
        for entry in self._entries:
            if (
                entry.kind == KIND_OPENING
                and entry.dealer_id == dealer_id
                and entry.product_id == product_id
            ):
                entry.quantity = qty
                return entry
        return self.record(
            dealer_id, product_id, KIND_OPENING, qty, reference=reference
        )

    # ------------------------------------------------------------------- reads
    def balance(self, dealer_id: str, product_id: str) -> dict:
        opening = receipts = sales = incoming = outgoing = ZERO
        count = 0
        for entry in self._entries:
            if entry.dealer_id != dealer_id or entry.product_id != product_id:
                continue
            count += 1
            if entry.kind == KIND_OPENING:
                opening += entry.quantity
            elif entry.kind == KIND_RECEIPT:
                receipts += entry.quantity
            elif entry.kind == KIND_SALE:
                sales += entry.quantity
            elif entry.kind == KIND_TRANSFER_IN:
                incoming += entry.quantity
            elif entry.kind == KIND_TRANSFER_OUT:
                outgoing += entry.quantity
        book_stock = opening + receipts - sales - outgoing + incoming
        return {
            "dealer_id": dealer_id,
            "product_id": product_id,
            "opening_stock": opening,
            "acknowledged_receipts": receipts,
            "accepted_sales": sales,
            "incoming_transfers": incoming,
            "outgoing_transfers": outgoing,
            "book_stock": book_stock,
            "entry_count": count,
        }

    def keys(self) -> list[tuple[str, str]]:
        return sorted({(e.dealer_id, e.product_id) for e in self._entries})

    def entries(
        self,
        dealer_id: Optional[str] = None,
        product_id: Optional[str] = None,
        kind: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> list[LedgerEntry]:
        rows: Iterable[LedgerEntry] = self._entries
        if dealer_id is not None:
            rows = [e for e in rows if e.dealer_id == dealer_id]
        if product_id is not None:
            rows = [e for e in rows if e.product_id == product_id]
        if kind is not None:
            rows = [e for e in rows if e.kind == kind]
        rows = list(rows)
        if limit is not None:
            rows = rows[-limit:]
        return rows

    def total_book_stock(self) -> Decimal:
        return sum((self.balance(d, p)["book_stock"] for d, p in self.keys()), ZERO)
