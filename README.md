# PS-200 Transaction & Integration Engine

Command-line Python application for the AI-005-PS-200 assignment. It reads POS
sales CSV files, applies the subsidy business rules, detects diversion, builds
manufacturer claims and writes ten output reports.

No frontend, dashboard or database. Python 3.9+ standard library only.

## How to run

```bash
python main.py --data-dir data --output-dir outputs
```

Optional policy overrides:

```bash
python main.py --data-dir data --output-dir outputs --config config/business_rules.json
```

Run the tests:

```bash
python -m unittest discover -s tests -t .
```

The program prints an execution summary and writes `outputs/execution_summary.txt`.
Exit code 0 means success. Exit code 2 means an input file is missing or a
required column is absent; the message names the file and the missing columns.

## Input files

All files are UTF-8 CSV with a header row. Column names are matched
case-insensitively and surrounding spaces are ignored. Blank lines are skipped.
The `data/` folder contains a small synthetic demo dataset that shows every
rule; replace it with the real files.

### Required

`pos_sales.csv`

| Column | Meaning |
| --- | --- |
| transaction_id | Unique POS transaction ID |
| dealer_id | Dealer that made the sale |
| farmer_id | Farmer that bought |
| product_id | Product sold |
| manufacturer_id | Manufacturer; may be blank, then taken from the product master |
| pos_device_id | POS device used |
| sale_date | `YYYY-MM-DD` (also accepts `DD/MM/YYYY`) |
| sale_time | `HH:MM:SS` (also accepts `HH:MM`) |
| quantity | Bags sold, decimal allowed |
| selling_price | Price per bag in INR |
| authentication_type | `AADHAAR`, `BIOMETRIC`, `OTP` |
| authentication_status | `SUCCESS` or anything else |

`farmers.csv`: `farmer_id, farmer_name, district, state, status, seasonal_allowance_bags`
(`seasonal_allowance_bags` is optional; blank means the policy default).

`dealers.csv`: `dealer_id, dealer_name, district, state, status`

`products.csv`: `product_id, product_name, manufacturer_id, mrp, subsidy_per_bag, unit`

### Optional

- `manufacturers.csv`: `manufacturer_id, manufacturer_name, status`
- `pos_devices.csv`: `pos_device_id, dealer_id, location`
- `inventory.csv`: `dealer_id, product_id, opening_stock_bags`
- `stock_reconciliation.csv`: `dealer_id, product_id, physical_count_bags, counted_on`

If `inventory.csv` is absent, every dealer/product starts at zero stock and all
physical sales are rejected for stock. If `stock_reconciliation.csv` is absent,
reconciliation is skipped and no recovery is raised.

## Business rules

| ID | Rule | Effect |
| --- | --- | --- |
| BR-01 | Selling price must not exceed product MRP | Reject the transaction |
| BR-02 | Authentication status must be `SUCCESS` and the type must be allowed | Reject the transaction |
| BR-03 | Per-transaction cap (default 20 bags) | Reject the transaction |
| BR-04 | Farmer seasonal allowance (default 100 bags per season) | Accept the remaining allowance, reject the rest |
| BR-05 | Available stock | Accept the available stock, reject the rest |
| BR-06 | Season from sale date: Kharif Jun-Oct, Rabi Nov-Mar, Zaid Apr-May | Recorded on every decision |
| BR-07 | Subsidy only on accepted, authenticated bags | Subsidy quantity and amount |
| BR-08 | Dealer, farmer and product must exist and be `ACTIVE` | Reject the transaction |
| BR-09 | Diversion checks A, B, C | Flags and dealer suspension |
| BR-10 | Weekly claims, 95% / 5% split, monthly settlement, recovery | Claim and payment reports |

Accepted quantity = min(requested, rule allowance, remaining seasonal allowance,
available stock). Rejected bags are never deducted from stock.

Diversion (BR-09), all on accepted physical sales:

- **A**: one farmer buys more than 25 bags in one day. Exactly 25 does not trigger.
- **B**: the top 20 buyers hold more than 50% of a dealer's monthly bags. Exactly
  50% does not trigger. The check needs at least 21 buyers, because with 20 or
  fewer the top 20 is every buyer.
- **C**: one POS device records more than 10 sales in one hour. Exactly 10 does
  not trigger.
- Two or more flags for one dealer in one month suspend that dealer's subsidy
  claims pending inspection. Those sales stay in the ledger but their subsidy is
  reported as held, not claimed.

Claims (BR-10):

- Weekly claims group authenticated sales by manufacturer and ISO week (Monday
  start). Gross subsidy is rounded to whole rupees.
- Initial payment is 95% of gross, holdback is the remainder, so the two always
  add up to gross.
- Monthly settlement sums the weekly claims of that month. The holdback is
  released minus stock-reconciliation recovery. Any recovery above the holdback
  is reported as `unrecovered_shortage`.
- Claims are keyed by manufacturer and week (or month), so a repeated run cannot
  create a duplicate claim. Duplicate transaction IDs are rejected on load.

## Output files

| File | Content |
| --- | --- |
| `sale_decisions.csv` | One row per transaction: quantities, status, rule IDs, reason |
| `rejected_transactions.csv` | Rejected and partially rejected transactions with the blocking rule |
| `weekly_manufacturer_claims.csv` | Weekly claims with 95% / 5% split and held subsidy |
| `monthly_manufacturer_claims.csv` | Monthly settlement with recovery and released holdback |
| `manufacturer_payments.csv` | Weekly initial payments, monthly releases, recovery deductions |
| `dealer_reconciliation.csv` | Opening stock, issued bags, expected closing, physical count |
| `subsidy_recovery.csv` | Shortage quantity and recovery amount per dealer/product |
| `diversion_flags.csv` | Every BR-09 flag with metric, threshold and subject |
| `suspended_dealers.csv` | Dealers with two or more flags in one month |
| `execution_summary.txt` | Run summary, counts, amounts, warnings |

## Financial precision

All money and quantity values use `decimal.Decimal` with `ROUND_HALF_UP`.
Per-bag subsidy is rounded to paise. Claim gross, initial payment, holdback and
recovery are rounded to whole rupees. No float arithmetic is used.

## Integration

The engine imports two modules owned by other team members:

- `src/business_rules.py` — `BusinessRules(config)`, `season_for_date`,
  `seasonal_allowance`, `per_transaction_cap`, `subsidy_rate`, `evaluate(context)`
  returning `RuleOutcome`.
- `src/inventory.py` — `Inventory(config)`, `load_rows`, `available`, `deduct`,
  `snapshot`, `reconcile`.

Both files currently hold working baseline implementations with the agreed
interface. Replace the bodies during integration and keep the signatures. The
engine contains no copy of their logic.

## Assumptions and limitations

- The real assignment sample files were not available. The loaders are
  configurable and the expected schema is documented above.
- A failed authentication rejects the whole sale. It is not accepted without
  subsidy.
- The per-transaction cap rejects the sale; it is not split into several sales.
- The month of a weekly claim is the month of its Monday start.
- Recovery is taken from the holdback of the same manufacturer and month.
- The demo dataset in `data/` is synthetic and only for demonstration.
