"""PS-200 Module 2: Inventory & Reconciliation Engine (BR-07, BR-08).

Public facade. Every function returns a structured dictionary.

Run with a single shared engine:
    from src import inventory
    inventory.load_dispatches("data/dispatches.csv")
    inventory.acknowledge_receipt("RCPT-DSP-1001")
    inventory.validate_stock("DLR-101", "UREA-46", 10)
    inventory.deduct_stock("DLR-101", "UREA-46", 10)
    inventory.reconcile_stock("DLR-101", "UREA-46", physical_stock=70, throughput=1000)

Or create isolated engines for tests and per-request work:
    engine = inventory.InventoryEngine()
"""

from __future__ import annotations

import csv
import os
from decimal import Decimal
from typing import Any, Optional

from .config import (
    BR_RECONCILIATION,
    BR_STOCK_GATE,
    DEFAULT_SUBSIDY_PER_BAG,
    TOLERANCE_RATE,
    TRANSFER_IN_TRANSIT,
    TRANSFER_RECEIVED,
    TRANSFER_REJECTED,
)
from .dispatch_manager import DispatchBook
from .models import ZERO, to_decimal, to_money, to_qty
from .receipt_manager import ReceiptBook
from .reconciliation import build_recovery_details, compute_reconciliation
from .stock_ledger import (
    KIND_RECEIPT,
    KIND_SALE,
    KIND_TRANSFER_IN,
    KIND_TRANSFER_OUT,
    StockLedger,
)
from .transfer_manager import TransferBook


def to_jsonable(value: Any) -> Any:
    """Recursively convert Decimal and dataclasses for JSON output."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {key: to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    if hasattr(value, "to_dict"):
        return to_jsonable(value.to_dict())
    return value


class InventoryEngine:
    def __init__(
        self,
        subsidy_per_bag: Any = DEFAULT_SUBSIDY_PER_BAG,
        tolerance_rate: Any = TOLERANCE_RATE,
    ) -> None:
        self.ledger = StockLedger()
        self.dispatches = DispatchBook()
        self.receipts = ReceiptBook()
        self.transfers = TransferBook()
        self.subsidy_per_bag = to_decimal(subsidy_per_bag, "subsidy_per_bag")
        self.tolerance_rate = to_decimal(tolerance_rate, "tolerance_rate")
        self._counts: dict[tuple[str, str, str], Decimal] = {}

    # --------------------------------------------------------------- dispatches
    def load_dispatches(self, path: str) -> dict:
        loaded = self.dispatches.load_csv(path)
        receipts_created = 0
        for dispatch in loaded["dispatches"]:
            if self.receipts.by_dispatch(dispatch.dispatch_id) is not None:
                continue
            try:
                receipt = self.receipts.create(
                    dispatch_id=dispatch.dispatch_id,
                    dealer_id=dispatch.dealer_id,
                    product_id=dispatch.product_id,
                    quantity=dispatch.quantity,
                    manufacturer_id=dispatch.manufacturer_id,
                    mode=dispatch.mode,
                    receipt_id=dispatch.receipt_id,
                )
                dispatch.receipt_id = receipt.receipt_id
                receipts_created += 1
            except ValueError as exc:
                loaded["errors"].append(
                    {"row": 0, "error": f"{dispatch.dispatch_id}: {exc}"}
                )
        return {
            "path": path,
            "loaded": loaded["loaded"],
            "skipped": loaded["skipped"],
            "receipts_created": receipts_created,
            "dispatches": [d.to_dict() for d in loaded["dispatches"]],
            "errors": loaded["errors"],
            "rule_ids": [],
        }

    def load_opening_stock(self, path: str) -> dict:
        """CSV: dealer_id,product_id,quantity"""
        rows, errors = [], []
        if not os.path.isfile(path):
            return {
                "loaded": 0,
                "errors": [{"row": 0, "error": f"file not found: {path}"}],
                "rule_ids": [],
            }
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            for index, raw in enumerate(reader, start=2):
                row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
                if not any(row.values()):
                    continue
                try:
                    entry = self.set_opening_stock(
                        row.get("dealer_id", ""),
                        row.get("product_id", ""),
                        row.get("quantity", ""),
                    )
                    rows.append(entry)
                except ValueError as exc:
                    errors.append({"row": index, "error": str(exc)})
        return {"loaded": len(rows), "errors": errors, "rule_ids": []}

    def load_physical_counts(self, path: str) -> dict:
        """CSV: period,dealer_id,product_id,physical_stock"""
        saved = 0
        errors = []
        if not os.path.isfile(path):
            return {
                "loaded": 0,
                "errors": [{"row": 0, "error": f"file not found: {path}"}],
                "rule_ids": [BR_RECONCILIATION],
            }
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            for index, raw in enumerate(reader, start=2):
                row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
                if not any(row.values()):
                    continue
                try:
                    period = row.get("period", "")
                    dealer_id = row.get("dealer_id", "")
                    product_id = row.get("product_id", "")
                    if not dealer_id or not product_id:
                        raise ValueError("dealer_id and product_id are required")
                    self._counts[(period, dealer_id, product_id)] = to_qty(
                        row.get("physical_stock", "")
                    )
                    saved += 1
                except ValueError as exc:
                    errors.append({"row": index, "error": str(exc)})
        return {
            "loaded": saved,
            "errors": errors,
            "rule_ids": [BR_RECONCILIATION],
        }

    # ----------------------------------------------------------------- receipts
    def acknowledge_receipt(self, receipt_id: str) -> dict:
        receipt = self.receipts.get(receipt_id)
        if receipt is None:
            return {
                "ok": False,
                "error": "unknown_receipt",
                "receipt_id": receipt_id,
                "rule_ids": [BR_STOCK_GATE],
            }
        already = receipt.acknowledged
        self.receipts.acknowledge(receipt_id)
        if not already:
            self.ledger.record(
                receipt.dealer_id,
                receipt.product_id,
                KIND_RECEIPT,
                receipt.quantity,
                reference=receipt.receipt_id,
                manufacturer_id=receipt.manufacturer_id,
            )
        balance = self.ledger.balance(receipt.dealer_id, receipt.product_id)
        return {
            "ok": True,
            "receipt_id": receipt.receipt_id,
            "dispatch_id": receipt.dispatch_id,
            "dealer_id": receipt.dealer_id,
            "product_id": receipt.product_id,
            "manufacturer_id": receipt.manufacturer_id,
            "mode": receipt.mode,
            "quantity": receipt.quantity,
            "already_acknowledged": already,
            "saleable_quantity": receipt.quantity,
            "available_stock": balance["book_stock"],
            "acknowledged_at": receipt.acknowledged_at,
            "rule_ids": [BR_STOCK_GATE],
        }

    def pending_receipts(self, dealer_id: Optional[str] = None) -> list[dict]:
        return [r.to_dict() for r in self.receipts.list(dealer_id, pending_only=True)]

    # -------------------------------------------------------------- stock ledger
    def set_opening_stock(
        self, dealer_id: str, product_id: str, quantity: Any
    ) -> dict:
        if not dealer_id or not product_id:
            raise ValueError("dealer_id and product_id are required")
        entry = self.ledger.set_opening(dealer_id, product_id, quantity)
        balance = self.ledger.balance(dealer_id, product_id)
        return {
            "ok": True,
            "dealer_id": dealer_id,
            "product_id": product_id,
            "opening_stock": entry.quantity,
            "available_stock": balance["book_stock"],
            "rule_ids": [BR_STOCK_GATE],
        }

    def get_available_stock(self, dealer_id: str, product_id: str) -> dict:
        balance = self.ledger.balance(dealer_id, product_id)
        return {
            "dealer_id": dealer_id,
            "product_id": product_id,
            "available_stock": balance["book_stock"],
            "opening_stock": balance["opening_stock"],
            "acknowledged_receipts": balance["acknowledged_receipts"],
            "accepted_sales": balance["accepted_sales"],
            "incoming_transfers": balance["incoming_transfers"],
            "outgoing_transfers": balance["outgoing_transfers"],
            "pending_receipts": self.receipts.pending_quantity(dealer_id),
            "rule_ids": [BR_STOCK_GATE],
        }

    def validate_stock(self, dealer_id: str, product_id: str, quantity: Any) -> dict:
        try:
            requested = to_qty(quantity)
        except ValueError:
            return {
                "valid": False,
                "dealer_id": dealer_id,
                "product_id": product_id,
                "available_stock": self.ledger.balance(dealer_id, product_id)["book_stock"],
                "requested_quantity": ZERO,
                "accepted_quantity": ZERO,
                "rejected_quantity": ZERO,
                "reason": "invalid_quantity",
                "rule_ids": [BR_STOCK_GATE],
            }
        available = self.ledger.balance(dealer_id, product_id)["book_stock"]
        if requested <= ZERO:
            accepted = ZERO
            reason = "invalid_quantity"
        else:
            accepted = min(requested, available)
            reason = "ok"
        rejected = requested - accepted
        if requested > ZERO and rejected == ZERO:
            status = "accepted"
        elif requested > ZERO and accepted > ZERO:
            status = "partial"
        else:
            status = "rejected"
            reason = reason if requested <= ZERO else "insufficient_stock"
        return {
            "valid": status == "accepted",
            "dealer_id": dealer_id,
            "product_id": product_id,
            "available_stock": available,
            "requested_quantity": requested,
            "accepted_quantity": accepted,
            "rejected_quantity": rejected,
            "status": status,
            "reason": reason,
            "rule_ids": [BR_STOCK_GATE],
        }

    def deduct_stock(
        self,
        dealer_id: str,
        product_id: str,
        quantity: Any,
        allow_partial: bool = False,
        reference: str = "",
        manufacturer_id: str = "",
    ) -> dict:
        """Stock gate for POS sales. Deducts only accepted quantities."""
        check = self.validate_stock(dealer_id, product_id, quantity)
        requested = check["requested_quantity"]
        accepted = check["accepted_quantity"]
        deducted = accepted if (check["valid"] or (allow_partial and accepted > 0)) else ZERO
        if deducted > 0:
            self.ledger.record(
                dealer_id,
                product_id,
                KIND_SALE,
                deducted,
                reference=reference or "pos-sale",
                manufacturer_id=manufacturer_id,
            )
        if deducted == 0:
            status = "rejected"
        elif deducted < requested:
            status = "partial"
        else:
            status = "accepted"
        remaining = self.ledger.balance(dealer_id, product_id)["book_stock"]
        return {
            "valid": check["valid"],
            "dealer_id": dealer_id,
            "product_id": product_id,
            "available_stock": remaining,
            "available_stock_before": check["available_stock"],
            "requested_quantity": requested,
            "accepted_quantity": deducted,
            "rejected_quantity": requested - deducted,
            "deducted": deducted,
            "remaining_stock": remaining,
            "status": status,
            "reason": check["reason"],
            "rule_ids": [BR_STOCK_GATE],
        }

    def record_sale(self, dealer_id: str, product_id: str, quantity: Any, **kwargs: Any) -> dict:
        """Alias of deduct_stock for the transaction engine."""
        return self.deduct_stock(dealer_id, product_id, quantity, **kwargs)

    # ----------------------------------------------------------------- transfers
    def record_transfer(self, transfer: Any, allow_partial: bool = False) -> dict:
        """Record a dealer-to-dealer transfer under BR-07.

        Cross-district transfers stay in transit: the source is debited now,
        the destination is credited on receive_transfer().
        """
        data = transfer.to_dict() if hasattr(transfer, "to_dict") else dict(transfer)
        try:
            from_dealer = str(data["from_dealer_id"]).strip()
            to_dealer = str(data["to_dealer_id"]).strip()
            product_id = str(data["product_id"]).strip()
            quantity = to_qty(data["quantity"])
        except (KeyError, ValueError) as exc:
            return {
                "ok": False,
                "error": "invalid_transfer",
                "detail": str(exc),
                "accepted_quantity": ZERO,
                "rejected_quantity": ZERO,
                "rule_ids": [BR_STOCK_GATE],
            }
        if not from_dealer or not to_dealer or not product_id:
            return {
                "ok": False,
                "error": "invalid_transfer",
                "detail": "from_dealer_id, to_dealer_id and product_id are required",
                "accepted_quantity": ZERO,
                "rejected_quantity": ZERO,
                "rule_ids": [BR_STOCK_GATE],
            }
        if from_dealer == to_dealer:
            return {
                "ok": False,
                "error": "same_dealer",
                "accepted_quantity": ZERO,
                "rejected_quantity": quantity,
                "rule_ids": [BR_STOCK_GATE],
            }
        check = self.validate_stock(from_dealer, product_id, quantity)
        accepted = check["accepted_quantity"]
        if not (check["valid"] or (allow_partial and accepted > 0)):
            return {
                "ok": False,
                "error": "insufficient_stock",
                "dealer_id": from_dealer,
                "product_id": product_id,
                "supplier_available_stock": check["available_stock"],
                "requested_quantity": quantity,
                "accepted_quantity": ZERO,
                "rejected_quantity": quantity,
                "rule_ids": [BR_STOCK_GATE],
            }
        from_district = str(data.get("from_district") or "").strip()
        to_district = str(data.get("to_district") or "").strip()
        in_transit = bool(from_district and to_district and from_district != to_district)
        record = self.transfers.add(
            {
                "transfer_id": data.get("transfer_id") or self.transfers.next_id(),
                "from_dealer_id": from_dealer,
                "to_dealer_id": to_dealer,
                "product_id": product_id,
                "quantity": accepted,
                "from_district": from_district,
                "to_district": to_district,
            },
            in_transit=in_transit,
        )
        self.ledger.record(
            from_dealer,
            product_id,
            KIND_TRANSFER_OUT,
            accepted,
            reference=record.transfer_id,
        )
        if not in_transit:
            self.ledger.record(
                to_dealer,
                product_id,
                KIND_TRANSFER_IN,
                accepted,
                reference=record.transfer_id,
            )
        return {
            "ok": True,
            "transfer_id": record.transfer_id,
            "status": record.status,
            "in_transit": in_transit,
            "from_dealer_id": from_dealer,
            "to_dealer_id": to_dealer,
            "product_id": product_id,
            "requested_quantity": quantity,
            "accepted_quantity": accepted,
            "rejected_quantity": quantity - accepted,
            "source_available_stock": self.ledger.balance(from_dealer, product_id)["book_stock"],
            "destination_available_stock": self.ledger.balance(to_dealer, product_id)["book_stock"],
            "rule_ids": [BR_STOCK_GATE],
        }

    def receive_transfer(self, transfer_id: str) -> dict:
        """Acknowledge an in-transit transfer and credit the destination."""
        transfer = self.transfers.get(transfer_id)
        if transfer is None:
            return {
                "ok": False,
                "error": "unknown_transfer",
                "transfer_id": transfer_id,
                "rule_ids": [BR_STOCK_GATE],
            }
        if transfer.status != TRANSFER_IN_TRANSIT:
            return {
                "ok": False,
                "error": "not_in_transit",
                "transfer_id": transfer_id,
                "status": transfer.status,
                "rule_ids": [BR_STOCK_GATE],
            }
        self.transfers.mark_received(transfer_id)
        self.ledger.record(
            transfer.to_dealer_id,
            transfer.product_id,
            KIND_TRANSFER_IN,
            transfer.quantity,
            reference=transfer.transfer_id,
        )
        return {
            "ok": True,
            "transfer_id": transfer_id,
            "status": transfer.status,
            "dealer_id": transfer.to_dealer_id,
            "product_id": transfer.product_id,
            "quantity": transfer.quantity,
            "available_stock": self.ledger.balance(
                transfer.to_dealer_id, transfer.product_id
            )["book_stock"],
            "rule_ids": [BR_STOCK_GATE],
        }

    def reject_transfer(self, transfer_id: str) -> dict:
        transfer = self.transfers.get(transfer_id)
        if transfer is None:
            return {
                "ok": False,
                "error": "unknown_transfer",
                "transfer_id": transfer_id,
                "rule_ids": [BR_STOCK_GATE],
            }
        self.transfers.mark_rejected(transfer_id)
        return {
            "ok": True,
            "transfer_id": transfer_id,
            "status": TRANSFER_REJECTED,
            "rule_ids": [BR_STOCK_GATE],
        }

    def in_transit(self) -> list[dict]:
        return [t.to_dict() for t in self.transfers.list(status=TRANSFER_IN_TRANSIT)]

    # ------------------------------------------------------------ reconciliation
    def _manufacturer_for(self, dealer_id: str, product_id: str) -> Optional[str]:
        for dispatch in self.dispatches.list(dealer_id):
            if dispatch.product_id == product_id:
                return dispatch.manufacturer_id
        receipt = next(
            (
                r
                for r in self.receipts.list(dealer_id)
                if r.product_id == product_id and r.manufacturer_id
            ),
            None,
        )
        return receipt.manufacturer_id if receipt else None

    def reconcile_stock(
        self,
        dealer_id: str,
        product_id: str,
        physical_stock: Any,
        throughput: Any,
        subsidy_per_bag: Any = None,
        period: Optional[str] = None,
        manufacturer_id: Optional[str] = None,
    ) -> dict:
        try:
            physical = to_qty(physical_stock)
        except ValueError:
            physical = self._counts.get((period or "", dealer_id, product_id), ZERO)
        balance = self.ledger.balance(dealer_id, product_id)
        result = compute_reconciliation(
            book_stock=balance["book_stock"],
            physical_stock=physical,
            throughput=throughput,
            subsidy_per_bag=self.subsidy_per_bag
            if subsidy_per_bag is None
            else subsidy_per_bag,
            tolerance_rate=self.tolerance_rate,
        )
        details = build_recovery_details(
            dealer_id=dealer_id,
            product_id=product_id,
            manufacturer_id=manufacturer_id or self._manufacturer_for(dealer_id, product_id),
            period=period,
            result=result,
        )
        details["components"] = {
            "opening_stock": balance["opening_stock"],
            "acknowledged_receipts": balance["acknowledged_receipts"],
            "accepted_sales": balance["accepted_sales"],
            "outgoing_transfers": balance["outgoing_transfers"],
            "incoming_transfers": balance["incoming_transfers"],
        }
        details["recovery_amount"] = to_money(details["recovery_amount"])
        return details

    # -------------------------------------------------------------------- views
    def stock_positions(self) -> list[dict]:
        return [self.ledger.balance(d, p) for d, p in self.ledger.keys()]

    def total_pending_quantity(self) -> Decimal:
        return self.receipts.pending_quantity()


# --------------------------------------------------------------- shared engine
_ENGINE = InventoryEngine()


def get_engine() -> InventoryEngine:
    return _ENGINE


def use_engine(engine: InventoryEngine) -> InventoryEngine:
    global _ENGINE
    _ENGINE = engine
    return _ENGINE


def reset_engine(**kwargs: Any) -> InventoryEngine:
    return use_engine(InventoryEngine(**kwargs))


def load_dispatches(path: str) -> dict:
    return _ENGINE.load_dispatches(path)


def load_opening_stock(path: str) -> dict:
    return _ENGINE.load_opening_stock(path)


def load_physical_counts(path: str) -> dict:
    return _ENGINE.load_physical_counts(path)


def acknowledge_receipt(receipt_id: str) -> dict:
    return _ENGINE.acknowledge_receipt(receipt_id)


def get_available_stock(dealer_id: str, product_id: str) -> dict:
    return _ENGINE.get_available_stock(dealer_id, product_id)


def validate_stock(dealer_id: str, product_id: str, quantity: Any) -> dict:
    return _ENGINE.validate_stock(dealer_id, product_id, quantity)


def deduct_stock(dealer_id: str, product_id: str, quantity: Any, **kwargs: Any) -> dict:
    return _ENGINE.deduct_stock(dealer_id, product_id, quantity, **kwargs)


def record_transfer(transfer: Any, **kwargs: Any) -> dict:
    return _ENGINE.record_transfer(transfer, **kwargs)


def reconcile_stock(
    dealer_id: str,
    product_id: str,
    physical_stock: Any,
    throughput: Any,
    **kwargs: Any,
) -> dict:
    return _ENGINE.reconcile_stock(
        dealer_id, product_id, physical_stock, throughput, **kwargs
    )


# ------------------------------------------------ TransactionEngine adapter
from typing import Dict, Iterable, List, Mapping  # noqa: E402

from .common import RecordError, fmt_qty, qty  # noqa: E402
from .common import to_decimal as _common_to_decimal  # noqa: E402


class Inventory:
    """Adapter exposing the TransactionEngine Inventory interface over InventoryEngine."""

    def __init__(self, config: Optional[Mapping[str, Any]] = None) -> None:
        self.config = dict(config or {})
        self.engine = InventoryEngine()

    def load_rows(self, rows: Iterable[Mapping[str, str]]) -> None:
        for row in rows:
            dealer_id = str(row.get("dealer_id", "")).strip()
            product_id = str(row.get("product_id", "")).strip()
            if not dealer_id or not product_id:
                raise RecordError("inventory row: dealer_id and product_id are required")
            opening = qty(_common_to_decimal(row.get("opening_stock_bags", "0"), "opening_stock_bags"))
            if opening < 0:
                raise RecordError(f"inventory row: negative opening stock for {dealer_id}/{product_id}")
            current = self.engine.ledger.balance(dealer_id, product_id)["opening_stock"]
            self.engine.set_opening_stock(dealer_id, product_id, current + opening)

    def available(self, dealer_id: str, product_id: str) -> Decimal:
        return qty(self.engine.get_available_stock(dealer_id, product_id)["available_stock"])

    def deduct(self, dealer_id: str, product_id: str, quantity: Decimal) -> bool:
        amount = qty(quantity)
        if amount <= 0:
            return False
        result = self.engine.deduct_stock(dealer_id, product_id, amount, allow_partial=False)
        return bool(result["valid"] and result["deducted"] > 0)

    def snapshot(self) -> List[Dict[str, str]]:
        rows: List[Dict[str, str]] = []
        for dealer_id, product_id in sorted(self.engine.ledger.keys()):
            balance = self.engine.ledger.balance(dealer_id, product_id)
            rows.append(
                {
                    "dealer_id": dealer_id,
                    "product_id": product_id,
                    "opening_stock_bags": fmt_qty(balance["opening_stock"]),
                    "issued_bags": fmt_qty(balance["accepted_sales"]),
                    "closing_expected_bags": fmt_qty(balance["book_stock"]),
                }
            )
        return rows

    def reconcile(self, physical_rows: Iterable[Mapping[str, str]]) -> List[Dict[str, str]]:
        results: List[Dict[str, str]] = []
        seen = set()
        for row in physical_rows:
            dealer_id = str(row.get("dealer_id", "")).strip()
            product_id = str(row.get("product_id", "")).strip()
            if not dealer_id or not product_id:
                raise RecordError("stock reconciliation row: dealer_id and product_id are required")
            counted = qty(_common_to_decimal(row.get("physical_count_bags", "0"), "physical_count_bags"))
            key = (dealer_id, product_id)
            if key in seen:
                raise RecordError(
                    f"stock reconciliation row: duplicate count for {dealer_id}/{product_id}"
                )
            seen.add(key)
            balance = self.engine.ledger.balance(dealer_id, product_id)
            expected = qty(balance["book_stock"])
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
                    "opening_stock_bags": fmt_qty(balance["opening_stock"]),
                    "issued_bags": fmt_qty(balance["accepted_sales"]),
                    "closing_expected_bags": fmt_qty(expected),
                    "physical_count_bags": fmt_qty(counted),
                    "shortage_bags": fmt_qty(difference if difference > 0 else Decimal("0")),
                    "surplus_bags": fmt_qty(-difference if difference < 0 else Decimal("0")),
                    "status": status,
                }
            )
        return results
