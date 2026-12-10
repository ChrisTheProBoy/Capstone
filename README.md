# AI-005-PS-200 · Fertiliser DBT Subsidy, Inventory, Reconciliation & Diversion Engine

Integrated team repository combining:
1. **Transaction, Diversion, Claims & Integration Engine (`main.py`)** — reads POS sales CSV files, applies subsidy business rules (`BR-01`–`BR-10`), detects diversion, builds manufacturer claims, and writes ten output reports.
2. **Inventory & Reconciliation Engine + Dashboard (`app.py`, `web/`, Module 2)** — manages dealer inventory, dispatches, receipts, stock movement, stock gate, inter-district transfers, and physical reconciliation (`BR-07`, `BR-08`), plus a standard-library HTTP dashboard.

Python 3.9+ standard library only (plus `pytest` for `tests/test_inventory.py`).

## How to run

### 1. CLI Transaction & Integration Engine
```bash
python main.py --data-dir data --output-dir outputs
```
Optional policy overrides:
```bash
python main.py --data-dir data --output-dir outputs --config config/business_rules.json
```
Writes `outputs/execution_summary.txt` and 9 CSV reports. Exit code `0` means success; exit code `2` means a required input file or column is missing.

### 2. Inventory & Reconciliation Dashboard
```bash
python app.py
# http://127.0.0.1:8000
```
Uses demo data in `data/` (`dispatches.csv`, `opening_stock.csv`, `physical_counts.csv`) and an in-memory engine.

### 3. Run the tests
```bash
python -m unittest discover -s tests -t .
python -m pytest
```

## Project structure

| File / Folder | Purpose |
| --- | --- |
| `main.py` | CLI Transaction & Integration Engine entry point |
| `app.py` | Standard-library HTTP server and JSON API for the dashboard |
| `web/` | Glassmorphism dashboard (`index.html`, `app.js`, `style.css`) |
| `src/transaction_engine.py` | POS sale evaluation and integration pipeline |
| `src/business_rules.py` | Subsidy business rules (`BusinessRules`, `evaluate`) |
| `src/diversion.py` | Diversion checks A, B, C and dealer suspension (`BR-09`) |
| `src/claims.py` | Weekly claims (95%/5% split) and monthly settlement (`BR-10`) |
| `src/report_generator.py` | Generates the 10 CLI output reports |
| `src/inventory.py` | `InventoryEngine`, shared Module 2 functions, and `Inventory` adapter for `TransactionEngine` |
| `src/dispatch_manager.py` | Dispatch CSV loading (rake and truck) |
| `src/receipt_manager.py` | Receipts and POS acknowledgement |
| `src/stock_ledger.py` | Append-only product-wise ledger per dealer |
| `src/reconciliation.py` | Book stock, variance, 0.5% tolerance, recovery math |
| `src/transfer_manager.py` | Dealer-to-dealer and in-transit transfers |
| `src/models.py` | Shared data models and `Decimal` helpers |
| `src/config.py` | Module 2 rule IDs, 0.5% tolerance, default subsidy rate |
| `src/demo_data.py` | Demo seed for the dashboard |
| `config/business_rules.json` | Policy configuration overrides |
| `tests/` | `test_transactions.py` (20 tests) and `test_inventory.py` (15 tests) |

## Team

| Member | Role |
| --- | --- |
| dan-jose2006 | Admin / leader |
| chrisderick4626e | Collaborator |
| christpb | Owner |
