# Capstone · Inventory & Reconciliation Engine

Module 2 of **AI-005-PS-200**, the Fertiliser DBT Subsidy, Dealer Stock
Reconciliation and Diversion Detection Engine.

Owner: dealer inventory, dispatches, receipts, stock movement, stock gate and
reconciliation (BR-07, BR-08). Python 3 standard library plus `pytest` for the
tests.

## Run the tests

```bash
python -m pip install pytest
python -m pytest
```

15 tests cover opening stock, acknowledged and unacknowledged receipts, last-bag
sale, over-selling, partial sales, negative stock prevention, transfers,
inter-district in-transit stock, exact 0.5% variance, variance above tolerance,
subsidy recovery, product-wise separation and CSV loading.

## Run the dashboard

```bash
python app.py
# http://127.0.0.1:8000
```

The dashboard uses demo data in `data/` and an in-memory engine. It shows
product-wise stock, reconciliation with recovery, receipt acknowledgement, the
stock gate simulator and the ledger. No extra packages are needed.

## Structure

| File | Purpose |
| --- | --- |
| `src/inventory.py` | Public facade, `InventoryEngine`, shared engine functions |
| `src/dispatch_manager.py` | Dispatch CSV loading (rake and truck) |
| `src/receipt_manager.py` | Receipts and POS acknowledgement |
| `src/stock_ledger.py` | Append-only product-wise ledger per dealer |
| `src/reconciliation.py` | Book stock, variance, tolerance, recovery math |
| `src/transfer_manager.py` | Dealer-to-dealer and in-transit transfers |
| `src/models.py` | Shared data models and Decimal helpers |
| `src/config.py` | Rule IDs, 0.5% tolerance, default subsidy rate |
| `src/demo_data.py` | Demo seed for the dashboard |
| `app.py` | Standard-library HTTP server and JSON API |
| `web/` | Glassmorphism dashboard |

## Shared interface

All functions return structured dictionaries. Import the module-level functions
for one shared engine, or create an isolated engine with `InventoryEngine()`.

```python
from src import inventory

inventory.load_dispatches("data/dispatches.csv")        # -> loaded, receipts_created, errors
inventory.acknowledge_receipt("RCPT-DSP-1001")          # -> ok, quantity, available_stock
inventory.get_available_stock("DLR-101", "UREA-46")     # -> available_stock, components
inventory.validate_stock("DLR-101", "UREA-46", 10)      # -> valid, accepted, rejected
inventory.deduct_stock("DLR-101", "UREA-46", 10)        # -> deducted, remaining_stock
inventory.record_transfer({                             # -> transfer_id, status, in_transit
    "from_dealer_id": "DLR-101",
    "to_dealer_id": "DLR-104",
    "product_id": "UREA-46",
    "quantity": 40,
    "from_district": "Nashik",
    "to_district": "Nashik",
})
inventory.reconcile_stock("DLR-101", "UREA-46",
                          physical_stock=70, throughput=1000,
                          subsidy_per_bag=450, period="2026-11")
```

### Stock gate (BR-07)

```python
{
    "valid": True,
    "available_stock": 20,
    "accepted_quantity": 10,
    "rejected_quantity": 0,
    "rule_ids": ["BR-07"]
}
```

`valid` is true only when the full quantity is accepted. `status` is
`accepted`, `partial` or `rejected`. A partial deduction happens only with
`allow_partial=True`; the default is all-or-nothing. The ledger refuses any
entry that would make stock negative.

### Reconciliation (BR-08)

```python
{
    "book_stock": 100,
    "physical_stock": 96,
    "variance": 4,
    "tolerance": 5.000,
    "excess_bags": 0,
    "recovery_amount": 0.00,
    "manufacturer_id": "MFG-001",
    "dealer_id": "DLR-101",
    "product_id": "UREA-46",
    "period": "2026-11",
    "recovery_required": False,
    "rule_ids": ["BR-08"]
}
```

Book stock = opening + acknowledged receipts − accepted sales − outgoing
transfers + incoming transfers. Tolerance = 0.5% of monthly throughput. Exactly
0.5% is tolerated. Recovery starts only when variance is greater than tolerance.
Recovery = excess bags × subsidy per bag, using `Decimal` and rounded to paise.

For the claims module (Dan): call `reconcile_stock()` and read
`recovery_amount`, `excess_bags`, `dealer_id`, `product_id`, `manufacturer_id`,
`period` and `recovery_required`. Pass the subsidy rate from the claims engine
with `subsidy_per_bag=` so subsidy logic is not duplicated here.

## Integration rules

- Do not change `business_rules.py`, `transaction_engine.py` or `main.py`.
- Stock is deducted only for accepted POS sales, through `deduct_stock()`
  (`record_sale()` is an alias).
- Unacknowledged receipts never increase available book stock.
- Use `get_engine()` if the other modules need the shared instance, or
  `use_engine(engine)` to install one.
- `to_jsonable(result)` converts Decimal values for JSON output.

## Optional stretch goal

Inter-district transfers are implemented. A transfer whose districts differ
stays `in_transit`: the source is debited at once and the destination is
credited only by `receive_transfer(transfer_id)`.

## Demo CSV formats

`data/dispatches.csv`

```
dispatch_id,manufacturer_id,dealer_id,product_id,quantity,mode,dispatch_date
DSP-1001,MFG-001,DLR-101,UREA-46,600,rake,2026-11-03
```

`mode` is `rake` or `truck`. `data/opening_stock.csv` uses
`dealer_id,product_id,quantity`. `data/physical_counts.csv` uses
`period,dealer_id,product_id,physical_stock`.

## Create the GitHub repository

The GitHub CLI is installed, but this computer is not signed in to GitHub yet.
After a sign-in, run the setup script from the project folder:

```powershell
gh auth login
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/create_github_repo.ps1
```

The script creates the public `Capstone` repository, pushes `main`, invites
`dan-jose2006` with **admin** (the highest role GitHub offers, so the leader
can manage the repo and the team) and invites `chrisderick4626e` with write
access. Every member must accept the email invitation.

## Team

| Member | Role |
| --- | --- |
| dan-jose2006 | Admin / leader |
| chrisderick4626e | Collaborator |
| christpb | Owner |
