"""Dashboard server for the PS-200 Inventory & Reconciliation Engine.

Standard library only. Run:  python app.py   then open http://127.0.0.1:8000
"""

from __future__ import annotations

import json
import os
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from src.demo_data import (
    DEALERS,
    DEMO_SUBSIDY,
    MANUFACTURERS,
    PERIOD,
    PRODUCTS,
    THROUGHPUT,
    build_engine,
)
from src.inventory import to_jsonable, use_engine

ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"

ENGINE = use_engine(build_engine())


def build_state() -> dict:
    positions = []
    for dealer, product in ENGINE.ledger.keys():
        balance = ENGINE.ledger.balance(dealer, product)
        pending = sum(
            (
                r.quantity
                for r in ENGINE.receipts.list(dealer)
                if r.product_id == product and not r.acknowledged
            ),
            Decimal("0"),
        )
        positions.append({**balance, "pending_receipts": pending})

    reconciliations = []
    for dealer, product in ENGINE.ledger.keys():
        rec = ENGINE.reconcile_stock(
            dealer,
            product,
            physical_stock=None,
            throughput=THROUGHPUT.get((dealer, product), Decimal("0")),
            period=PERIOD,
            subsidy_per_bag=DEMO_SUBSIDY,
        )
        reconciliations.append(rec)
    reconciliations.sort(key=lambda r: r["recovery_amount"], reverse=True)

    receipts = [r.to_dict() for r in ENGINE.receipts.list()]
    receipts.sort(key=lambda r: (r["acknowledged"], r["receipt_id"]))

    total_book = sum((p["book_stock"] for p in positions), Decimal("0"))
    pending_qty = sum((p["pending_receipts"] for p in positions), Decimal("0"))
    total_pending = len([r for r in receipts if not r["acknowledged"]])
    recovery_total = sum((r["recovery_amount"] for r in reconciliations), Decimal("0"))
    recovery_count = len([r for r in reconciliations if r["recovery_required"]])

    return {
        "period": PERIOD,
        "subsidy_per_bag": DEMO_SUBSIDY,
        "dealers": DEALERS,
        "products": PRODUCTS,
        "manufacturers": MANUFACTURERS,
        "positions": positions,
        "reconciliations": reconciliations,
        "receipts": receipts,
        "transfers": [t.to_dict() for t in ENGINE.transfers.list()],
        "ledger": [e.to_dict() for e in ENGINE.ledger.entries(limit=14)][::-1],
        "kpis": {
            "book_stock": total_book,
            "pending_bags": pending_qty,
            "pending_receipts": total_pending,
            "recovery_total": recovery_total,
            "recovery_count": recovery_count,
            "in_transit": len(ENGINE.in_transit()),
            "dealers": len(DEALERS),
            "positions": len(positions),
        },
        "rule_ids": ["BR-07", "BR-08"],
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "PS200Inventory/1.0"

    # ------------------------------------------------------------------ helpers
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(to_jsonable(payload), indent=2).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    # ---------------------------------------------------------------------- GET
    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/state":
            self._send_json(build_state())
            return
        static = {
            "/": "index.html",
            "/index.html": "index.html",
            "/style.css": "style.css",
            "/app.js": "app.js",
        }.get(path)
        if static is None:
            if path == "/favicon.ico":
                self._send(204, b"", "image/x-icon")
            else:
                self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        target = WEB_DIR / static
        if not target.is_file():
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
        }.get(target.suffix, "application/octet-stream")
        self._send(200, target.read_bytes(), content_type)

    # --------------------------------------------------------------------- POST
    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        data = self._read_json()
        try:
            if path == "/api/validate":
                result = ENGINE.validate_stock(
                    str(data.get("dealer_id", "")),
                    str(data.get("product_id", "")),
                    data.get("quantity", 0),
                )
            elif path == "/api/acknowledge":
                result = ENGINE.acknowledge_receipt(str(data.get("receipt_id", "")))
            elif path == "/api/reconcile":
                result = ENGINE.reconcile_stock(
                    str(data.get("dealer_id", "")),
                    str(data.get("product_id", "")),
                    physical_stock=data.get("physical_stock"),
                    throughput=data.get("throughput", 0),
                    subsidy_per_bag=data.get("subsidy_per_bag", DEMO_SUBSIDY),
                    period=PERIOD,
                )
            else:
                self._send_json({"error": "not_found"}, 404)
                return
        except (ValueError, KeyError) as exc:
            self._send_json({"error": "bad_request", "detail": str(exc)}, 400)
            return
        self._send_json(result)

    def log_message(self, fmt: str, *args) -> None:
        if self.path.startswith("/api/"):
            super().log_message(fmt, *args)


def main() -> None:
    host = os.environ.get("PS200_HOST", "127.0.0.1")
    port = int(os.environ.get("PS200_PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"PS-200 Inventory & Reconciliation dashboard: http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
