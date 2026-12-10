"""Inventory module (BR-05 stock ledger) for PS-200.

INTEGRATION NOTE
----------------
This file is owned by the inventory member. The implementation below is a
working baseline that keeps the interface stable for the integration layer.
Replace the bodies, keep the exported names and signatures:

    Inventory(config)
    Inventory.load_rows(rows)                  # dealer_id, product_id, opening_stock_bags
    Inventory.available(dealer_id, product_id) -> Decimal
    Inventory.deduct(dealer_id, product_id, quantity) -> bool
    Inventory.snapshot() -> list[dict]
    Inventory.reconcile(physical_rows) -> list[dict]

Rejected quantities are never deducted. A deduction that would make stock
negative is refused and returns False.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from .common import RecordError, fmt_qty, qty, to_decimal


@dataclass
class StockPosition:
    dealer_id: str
    product_id: str
    opening_stock: Decimal
    issued: Decimal = Decimal("0")

    @property
    def available(self) -> Decimal:
        return self.opening_stock - self.issued

    @property
    def closing_expected(self) -> Decimal:
        return self.available


class Inventory:
    """Per dealer/product stock ledger."""

    def __init__(self, config: Optional[Mapping[str, Any]] = None):
        self.config = dict(config or {})
        self._positions: Dict[Tuple[str, str], StockPosition] = {}

    # -- loading ----------------------------------------------------------
    def load_rows(self, rows: Iterable[Mapping[str, str]]) -> None:
        for row in rows:
            dealer_id = str(row.get("dealer_id", "")).strip()
            product_id = str(row.get("product_id", "")).strip()
            if not dealer_id or not product_id:
                raise RecordError("inventory row: dealer_id and product_id are required")
            opening = qty(to_decimal(row.get("opening_stock_bags", "0"), "opening_stock_bags"))
            if opening < 0:
                raise RecordError(f"inventory row: negative opening stock for {dealer_id}/{product_id}")
            key = (dealer_id, product_id)
            if key in self._positions:
                self._positions[key].opening_stock += opening
            else:
                self._positions[key] = StockPosition(dealer_id, product_id, opening)

    def ensure(self, dealer_id: str, product_id: str) -> StockPosition:
        key = (dealer_id, product_id)
        if key not in self._positions:
            self._positions[key] = StockPosition(dealer_id, product_id, Decimal("0"))
        return self._positions[key]

    # -- queries and moves ------------------------------------------------
    def available(self, dealer_id: str, product_id: str) -> Decimal:
        position = self._positions.get((dealer_id, product_id))
        return position.available if position else Decimal("0")

    def deduct(self, dealer_id: str, product_id: str, quantity: Decimal) -> bool:
        amount = qty(quantity)
        if amount <= 0:
            return False
        position = self._positions.get((dealer_id, product_id))
        if position is None or position.available < amount:
            return False
        position.issued += amount
        return True

    def snapshot(self) -> List[Dict[str, str]]:
        rows = []
        for key in sorted(self._positions):
            position = self._positions[key]
            rows.append(
                {
                    "dealer_id": position.dealer_id,
                    "product_id": position.product_id,
                    "opening_stock_bags": fmt_qty(position.opening_stock),
                    "issued_bags": fmt_qty(position.issued),
                    "closing_expected_bags": fmt_qty(position.closing_expected),
                }
            )
        return rows

    # -- physical reconciliation -----------------------------------------
    def reconcile(self, physical_rows: Iterable[Mapping[str, str]]) -> List[Dict[str, str]]:
        """Compare expected closing stock with a physical count.

        A positive shortage (expected > counted) is a recovery candidate.
        A surplus is reported but never recovered.
        """
        results: List[Dict[str, str]] = []
        seen = set()
        for row in physical_rows:
            dealer_id = str(row.get("dealer_id", "")).strip()
            product_id = str(row.get("product_id", "")).strip()
            if not dealer_id or not product_id:
                raise RecordError("stock reconciliation row: dealer_id and product_id are required")
            counted = qty(to_decimal(row.get("physical_count_bags", "0"), "physical_count_bags"))
            key = (dealer_id, product_id)
            if key in seen:
                raise RecordError(
                    f"stock reconciliation row: duplicate count for {dealer_id}/{product_id}"
                )
            seen.add(key)
            position = self.ensure(dealer_id, product_id)
            expected = position.closing_expected
            difference = expected - counted
            if difference > 0:
                status = "SHORTAGE"
            elif difference < 0:
                status = "SURPLUS"
            else:
                status = "MATCH"
            results.append(
                {
                    "dealer_id": dealer_id,
                    "product_id": product_id,
                    "opening_stock_bags": fmt_qty(position.opening_stock),
                    "issued_bags": fmt_qty(position.issued),
                    "closing_expected_bags": fmt_qty(expected),
                    "physical_count_bags": fmt_qty(counted),
                    "shortage_bags": fmt_qty(difference if difference > 0 else Decimal("0")),
                    "surplus_bags": fmt_qty(-difference if difference < 0 else Decimal("0")),
                    "status": status,
                }
            )
        return results
