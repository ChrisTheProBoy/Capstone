"""Manufacturer dispatch loading (rake and truck).

CSV header (first row):
    dispatch_id,manufacturer_id,dealer_id,product_id,quantity,mode,dispatch_date,receipt_id

`mode` is rake or truck. `dispatch_date` and `receipt_id` are optional.
Bad rows are collected in `errors`; good rows still load.
"""

from __future__ import annotations

import csv
import os
from decimal import Decimal
from typing import Any, Optional

from .config import DISPATCH_MODES
from .models import Dispatch, to_decimal, to_qty

REQUIRED_COLUMNS = (
    "dispatch_id",
    "manufacturer_id",
    "dealer_id",
    "product_id",
    "quantity",
    "mode",
)


class DispatchBook:
    def __init__(self) -> None:
        self._items: dict[str, Dispatch] = {}

    def add(self, record: Any) -> Dispatch:
        if isinstance(record, Dispatch):
            dispatch = record
        else:
            data = dict(record)
            dispatch = Dispatch(
                dispatch_id=str(data["dispatch_id"]).strip(),
                manufacturer_id=str(data["manufacturer_id"]).strip(),
                dealer_id=str(data["dealer_id"]).strip(),
                product_id=str(data["product_id"]).strip(),
                quantity=to_qty(data["quantity"]),
                mode=str(data["mode"]).strip().lower(),
                dispatch_date=str(data.get("dispatch_date") or "").strip(),
                receipt_id=str(data.get("receipt_id") or "").strip(),
            )
        self._validate(dispatch)
        if dispatch.dispatch_id in self._items:
            raise ValueError(f"duplicate dispatch_id: {dispatch.dispatch_id}")
        self._items[dispatch.dispatch_id] = dispatch
        return dispatch

    @staticmethod
    def _validate(dispatch: Dispatch) -> None:
        for name in ("dispatch_id", "manufacturer_id", "dealer_id", "product_id"):
            if not getattr(dispatch, name):
                raise ValueError(f"{name} is required")
        if dispatch.quantity <= 0:
            raise ValueError("quantity must be greater than zero")
        if dispatch.mode not in DISPATCH_MODES:
            raise ValueError(f"mode must be one of {', '.join(DISPATCH_MODES)}")

    def load_csv(self, path: str) -> dict:
        if not os.path.isfile(path):
            return {
                "path": path,
                "loaded": 0,
                "skipped": 0,
                "dispatches": [],
                "errors": [{"row": 0, "error": f"file not found: {path}"}],
                "rule_ids": [],
            }
        loaded: list[Dispatch] = []
        errors: list[dict] = []
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            headers = [h.strip().lower() for h in (reader.fieldnames or [])]
            missing = [c for c in REQUIRED_COLUMNS if c not in headers]
            if missing:
                return {
                    "path": path,
                    "loaded": 0,
                    "skipped": 0,
                    "dispatches": [],
                    "errors": [
                        {"row": 0, "error": f"missing columns: {', '.join(missing)}"}
                    ],
                    "rule_ids": [],
                }
            reader.fieldnames = headers
            for index, raw in enumerate(reader, start=2):
                row = {
                    (key or "").strip().lower(): (value or "").strip()
                    for key, value in raw.items()
                }
                if not any(row.values()):
                    continue
                try:
                    dispatch = self.add(
                        {
                            "dispatch_id": row.get("dispatch_id", ""),
                            "manufacturer_id": row.get("manufacturer_id", ""),
                            "dealer_id": row.get("dealer_id", ""),
                            "product_id": row.get("product_id", ""),
                            "quantity": row.get("quantity", ""),
                            "mode": row.get("mode", ""),
                            "dispatch_date": row.get("dispatch_date", ""),
                            "receipt_id": row.get("receipt_id", ""),
                        }
                    )
                    loaded.append(dispatch)
                except ValueError as exc:
                    errors.append({"row": index, "error": str(exc)})
        return {
            "path": path,
            "loaded": len(loaded),
            "skipped": len(errors),
            "dispatches": [d for d in loaded],
            "errors": errors,
            "rule_ids": [],
        }

    def get(self, dispatch_id: str) -> Optional[Dispatch]:
        return self._items.get(dispatch_id)

    def list(self, dealer_id: Optional[str] = None) -> list[Dispatch]:
        items = list(self._items.values())
        if dealer_id:
            items = [d for d in items if d.dealer_id == dealer_id]
        return items
