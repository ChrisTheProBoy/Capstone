"""Lightweight web UI server for PS-200 Fertiliser DBT Subsidy & Inventory Engine."""

import json
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

from src.business_rules import calculate_urea_cap, get_season, validate_sale
from src.inventory import (
    deduct_stock,
    get_available_stock,
    reconcile_stock,
    set_opening_stock,
    validate_stock,
)
from src.subsidy_calculator import calculate_subsidy

DEFAULT_PRODUCTS = {
    "P-UREA": {
        "product_id": "P-UREA",
        "name": "Neem Coated Urea",
        "product_type": "Urea",
        "manufacturer_id": "M-01",
        "bag_size_kg": Decimal("45"),
        "mrp": Decimal("242"),
        "n_pct": Decimal("46"),
        "p_pct": Decimal("0"),
        "k_pct": Decimal("0"),
        "s_pct": Decimal("0"),
        "fixed_subsidy_per_tonne": Decimal("20000"),
    },
    "P-DAP": {
        "product_id": "P-DAP",
        "name": "DAP 18-46-0-0",
        "product_type": "DAP",
        "manufacturer_id": "M-02",
        "bag_size_kg": Decimal("50"),
        "mrp": Decimal("1350"),
        "n_pct": Decimal("18"),
        "p_pct": Decimal("46"),
        "k_pct": Decimal("0"),
        "s_pct": Decimal("0"),
        "fixed_subsidy_per_tonne": Decimal("0"),
    },
}

DEFAULT_RATES = {
    "Kharif": {
        "N": Decimal("47.02"),
        "P": Decimal("28.72"),
        "K": Decimal("2.38"),
        "S": Decimal("1.89"),
    },
    "Rabi": {
        "N": Decimal("43.02"),
        "P": Decimal("32.20"),
        "K": Decimal("2.50"),
        "S": Decimal("2.00"),
    },
}

# Seed initial dealer stock
set_opening_stock("D-01", "P-UREA", 100)
set_opening_stock("D-01", "P-DAP", 60)

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>PS-200 Fertiliser DBT Subsidy & Inventory Engine</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; background: #f4f6f8; color: #1e293b; margin: 0; padding: 24px; }
    .container { max-width: 1000px; margin: 0 auto; }
    h1 { margin-bottom: 4px; color: #0f172a; }
    .subtitle { color: #64748b; margin-bottom: 24px; }
    .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
    @media (max-width: 768px) { .grid { grid-template-columns: 1fr; } }
    .card { background: #fff; border-radius: 10px; padding: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
    h2 { margin-top: 0; font-size: 1.15rem; border-bottom: 1px solid #e2e8f0; padding-bottom: 8px; }
    label { display: block; font-size: 0.85rem; font-weight: 600; margin-top: 10px; color: #475569; }
    input, select { width: 100%; padding: 8px 10px; margin-top: 4px; border: 1px solid #cbd5e1; border-radius: 6px; box-sizing: border-box; }
    button { margin-top: 14px; padding: 10px 16px; background: #2563eb; color: #fff; border: none; border-radius: 6px; font-weight: 600; cursor: pointer; width: 100%; }
    button:hover { background: #1d4ed8; }
    pre { background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 6px; overflow-x: auto; font-size: 0.85rem; margin-top: 12px; }
  </style>
</head>
<body>
  <div class="container">
    <h1>PS-200 Fertiliser DBT Subsidy &amp; Inventory Engine</h1>
    <div class="subtitle">Interactive Dashboard for Business Rules (Module 1) &amp; Inventory Reconciliation (Module 2)</div>
    <div class="grid">
      <div class="card">
        <h2>1. POS Sale &amp; Subsidy Validation</h2>
        <label>Dealer ID</label>
        <input id="dealer_id" value="D-01" />
        <label>Product</label>
        <select id="product_id">
          <option value="P-UREA">P-UREA (Neem Coated Urea - Rs 242)</option>
          <option value="P-DAP">P-DAP (DAP 18-46-0-0 - Rs 1350)</option>
        </select>
        <label>Farmer Landholding (Acres)</label>
        <input id="landholding" type="number" step="0.1" value="2.0" />
        <label>Previous Seasonal Urea Bags</label>
        <input id="prev_qty" type="number" value="0" />
        <label>Requested Quantity (Bags)</label>
        <input id="qty" type="number" value="3" />
        <label>Sale Date</label>
        <input id="sale_date" type="date" value="2026-06-15" />
        <label>MRP Charged (Rs)</label>
        <input id="mrp" type="number" value="242" />
        <label>Aadhaar Auth</label>
        <select id="auth">
          <option value="true">Authenticated (Biometric/OTP)</option>
          <option value="false">Failed Authentication</option>
        </select>
        <button onclick="runSale()">Validate &amp; Deduct Stock</button>
        <pre id="sale_out">Click "Validate & Deduct Stock" to test...</pre>
      </div>

      <div class="card">
        <h2>2. Stock &amp; Monthly Reconciliation</h2>
        <button onclick="checkStock()">Refresh Dealer D-01 Stock</button>
        <pre id="stock_out">Click "Refresh Dealer D-01 Stock"...</pre>

        <h2 style="margin-top: 20px;">Reconcile Physical Stock (BR-08)</h2>
        <label>Product</label>
        <select id="rec_product">
          <option value="P-UREA">P-UREA</option>
          <option value="P-DAP">P-DAP</option>
        </select>
        <label>Physical Stock Count (Bags)</label>
        <input id="phys_stock" type="number" value="92" />
        <label>Monthly Throughput (Bags)</label>
        <input id="throughput" type="number" value="1000" />
        <button onclick="runReconcile()">Run Reconciliation</button>
        <pre id="rec_out">Click "Run Reconciliation"...</pre>
      </div>
    </div>
  </div>

  <script>
    async function postJSON(url, data) {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
      });
      return res.json();
    }

    async function runSale() {
      const payload = {
        dealer_id: document.getElementById('dealer_id').value,
        product_id: document.getElementById('product_id').value,
        landholding: document.getElementById('landholding').value,
        previous_quantity: Number(document.getElementById('prev_qty').value),
        quantity: Number(document.getElementById('qty').value),
        sale_date: document.getElementById('sale_date').value,
        mrp: document.getElementById('mrp').value,
        authenticated: document.getElementById('auth').value === 'true'
      };
      const out = await postJSON('/api/sale', payload);
      document.getElementById('sale_out').textContent = JSON.stringify(out, null, 2);
      checkStock();
    }

    async function checkStock() {
      const res = await fetch('/api/stock?dealer_id=D-01');
      const out = await res.json();
      document.getElementById('stock_out').textContent = JSON.stringify(out, null, 2);
    }

    async function runReconcile() {
      const payload = {
        dealer_id: 'D-01',
        product_id: document.getElementById('rec_product').value,
        physical_stock: Number(document.getElementById('phys_stock').value),
        throughput: Number(document.getElementById('throughput').value)
      };
      const out = await postJSON('/api/reconcile', payload);
      document.getElementById('rec_out').textContent = JSON.stringify(out, null, 2);
    }

    checkStock();
  </script>
</body>
</html>
"""


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return str(obj)
        return super().default(obj)


class AppHandler(BaseHTTPRequestHandler):
    def _send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, cls=DecimalEncoder).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif parsed.path == "/api/stock":
            urea = get_available_stock("D-01", "P-UREA")
            dap = get_available_stock("D-01", "P-DAP")
            self._send_json({"P-UREA": urea["available_stock"], "P-DAP": dap["available_stock"]})
        else:
            self._send_json({"error": "Not found"}, status=404)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8")
        data = json.loads(raw) if raw else {}

        if self.path == "/api/sale":
            product = DEFAULT_PRODUCTS[data["product_id"]]
            farmer = {"farmer_id": "F-DEMO", "landholding": Decimal(str(data["landholding"]))}
            sale = {
                "sale_id": "S-WEB",
                "quantity": int(data["quantity"]),
                "sale_date": data["sale_date"],
                "auth_type": "biometric",
                "authenticated": bool(data["authenticated"]),
                "mrp": Decimal(str(data["mrp"])),
            }
            stock_check = validate_stock(data["dealer_id"], data["product_id"], sale["quantity"])
            if not stock_check["valid"]:
                self._send_json({"stock_check": stock_check, "sale_result": None})
                return

            sale["quantity"] = stock_check["accepted_quantity"]
            sale_res = validate_sale(
                sale,
                farmer,
                product,
                previous_quantity=int(data.get("previous_quantity", 0)),
                rates=DEFAULT_RATES,
            )
            if sale_res["accepted"]:
                deduct_stock(data["dealer_id"], data["product_id"], sale_res["accepted_quantity"])
            self._send_json({"stock_check": stock_check, "sale_result": sale_res})

        elif self.path == "/api/reconcile":
            product = DEFAULT_PRODUCTS[data["product_id"]]
            sub_per_bag = calculate_subsidy(product, 1, "2026-06-15", DEFAULT_RATES)["subsidy_per_bag"]
            rec = reconcile_stock(
                dealer_id=data["dealer_id"],
                product_id=data["product_id"],
                physical_stock=int(data["physical_stock"]),
                throughput=int(data["throughput"]),
                subsidy_per_bag=sub_per_bag,
                manufacturer_id=product["manufacturer_id"],
            )
            self._send_json(rec)
        else:
            self._send_json({"error": "Not found"}, status=404)


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", 8000), AppHandler)
    print("Server running at http://127.0.0.1:8000")
    server.serve_forever()
