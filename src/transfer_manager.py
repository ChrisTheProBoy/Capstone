"""Dealer-to-dealer transfers, including inter-district in-transit tracking.

Transfers inside one district complete at once: stock leaves the source and
enters the destination. Transfers across districts stay `in_transit`: stock
leaves the source, and enters the destination only when it is received.
"""

from __future__ import annotations

from typing import Any, Optional

from .config import (
    TRANSFER_COMPLETED,
    TRANSFER_IN_TRANSIT,
    TRANSFER_RECEIVED,
    TRANSFER_REJECTED,
)
from .models import Transfer, to_qty, utcnow


class TransferBook:
    def __init__(self) -> None:
        self._items: dict[str, Transfer] = {}
        self._seq = 0

    def next_id(self) -> str:
        self._seq += 1
        return f"TRF-{self._seq:04d}"

    def add(self, record: Any, in_transit: bool = False) -> Transfer:
        if isinstance(record, Transfer):
            transfer = record
        else:
            data = dict(record)
            transfer = Transfer(
                transfer_id=str(data.get("transfer_id") or self.next_id()).strip(),
                from_dealer_id=str(data["from_dealer_id"]).strip(),
                to_dealer_id=str(data["to_dealer_id"]).strip(),
                product_id=str(data["product_id"]).strip(),
                quantity=to_qty(data["quantity"]),
                from_district=str(data.get("from_district") or "").strip(),
                to_district=str(data.get("to_district") or "").strip(),
            )
        if not transfer.transfer_id:
            transfer.transfer_id = self.next_id()
        if transfer.transfer_id in self._items:
            raise ValueError(f"duplicate transfer_id: {transfer.transfer_id}")
        transfer.status = TRANSFER_IN_TRANSIT if in_transit else TRANSFER_COMPLETED
        self._items[transfer.transfer_id] = transfer
        return transfer

    def get(self, transfer_id: str) -> Optional[Transfer]:
        return self._items.get(transfer_id)

    def mark_received(self, transfer_id: str) -> Transfer:
        transfer = self._items.get(transfer_id)
        if transfer is None:
            raise KeyError(transfer_id)
        if transfer.status != TRANSFER_IN_TRANSIT:
            raise ValueError(f"transfer is not in transit: {transfer_id}")
        transfer.status = TRANSFER_RECEIVED
        transfer.received_at = utcnow()
        return transfer

    def mark_rejected(self, transfer_id: str) -> None:
        transfer = self._items.get(transfer_id)
        if transfer is not None:
            transfer.status = TRANSFER_REJECTED

    def list(
        self, dealer_id: Optional[str] = None, status: Optional[str] = None
    ) -> list[Transfer]:
        items = list(self._items.values())
        if dealer_id:
            items = [
                t
                for t in items
                if t.from_dealer_id == dealer_id or t.to_dealer_id == dealer_id
            ]
        if status:
            items = [t for t in items if t.status == status]
        return items
