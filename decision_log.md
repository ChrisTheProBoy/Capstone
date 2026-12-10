# Decision Log — PS-200 Transaction & Integration Engine

Module 3 owner: transaction loading, orchestration, diversion, claims, reports,
CLI and final integration.

## 1. Scope and constraints

- Command-line Python only. No frontend, dashboard or database.
- Standard library only, so the application runs on any machine with Python 3.9+.
- The assignment sample CSVs were not available in the workspace. The loaders
  are configurable, the schema is documented in `README.md`, and `data/` holds a
  synthetic demo dataset that exercises every rule.

## 2. Interface agreement with the other modules

The engine depends on `src/business_rules.py` and `src/inventory.py`. To avoid
duplicated logic, the engine only calls these exported functions:

- `BusinessRules(config)`, `season_for_date`, `seasonal_allowance`,
  `per_transaction_cap`, `subsidy_rate`, `evaluate(context) -> RuleOutcome`
- `Inventory(config)`, `load_rows`, `available`, `deduct`, `snapshot`, `reconcile`

Both files currently contain working baseline implementations with these exact
signatures, marked `INTEGRATION NOTE`. The owners replace the bodies during
integration. The engine holds no copy of their rules.

## 3. Processing order

1. Load and validate all CSVs. Header errors stop the run with a clear message.
2. Parse sales. Malformed rows and duplicate transaction IDs become rejected
   decisions (`DATA-INVALID`, `DATA-DUPLICATE`) and do not stop the run.
3. Sort sales by `(sale_date, sale_time, transaction_id)` for deterministic
   processing.
4. For each sale: look up masters, derive the season, call the business rules,
   check stock, take the minimum, deduct only the accepted quantity, update the
   farmer's seasonal total, record the decision.
5. Run diversion detection on accepted physical sales.
6. Reconcile stock against the optional physical count.
7. Build weekly claims, then recovery, then monthly settlements and payments.
8. Write all reports and the execution summary.

## 4. Rule decisions

- **BR-01 MRP**: reject when `selling_price > mrp`. Equal price is allowed.
- **BR-02 Authentication**: reject when status is not `SUCCESS` or the type is
  not in the allowed list. A failed authentication rejects the whole sale; it is
  not accepted without subsidy. This keeps the physical ledger and the subsidy
  ledger aligned.
- **BR-03 Per-transaction cap**: reject the sale. Splitting one sale into several
  would let a dealer bypass the cap.
- **BR-04 Seasonal allowance**: partial acceptance. The remaining allowance is
  accepted and the rest is rejected.
- **BR-05 Stock**: partial acceptance. Available stock is accepted, the rest is
  rejected. Rejected bags are never deducted. A deduction that would make stock
  negative is refused by the inventory module.
- **BR-06 Season**: Kharif Jun–Oct, Rabi Nov–Mar, Zaid Apr–May, from config.
- **BR-07 Subsidy**: only accepted, authenticated bags. Per-bag subsidy is
  rounded to paise, then multiplied by the subsidy quantity.
- **BR-08 Registration**: unknown or inactive dealer, farmer or product rejects
  the sale.

## 5. Diversion decisions

- All three checks use accepted physical sales only. Rejected sales are not
  purchases and must not create flags.
- Thresholds are strict (`>`), so exactly 25 bags, exactly 50% and exactly 10
  sales/hour do not trigger. This is tested.
- Check B needs at least 21 buyers. With 20 or fewer buyers the top 20 is every
  buyer and the share is always 100%, which would flag every small dealer.
- Check A flags each dealer involved in the farmer's over-limit day.
- Check C groups by device, date and hour, then attributes the flag to the
  dealer of those sales.
- Two or more distinct checks for one dealer in one month suspend the dealer.
  Suspended sales stay in the stock ledger but their subsidy is reported as
  `held_subsidy_suspended_dealers` and is not claimed.

## 6. Claims decisions

- Weekly key: `(manufacturer_id, Monday of the ISO week)`. Claim ID is derived
  from the key, so a repeated run cannot create a second claim.
- Gross subsidy is the sum of per-sale subsidy amounts, rounded to whole rupees.
- Initial payment is 95% of gross, rounded to whole rupees. Holdback is
  `gross - initial`, so the split always adds up exactly.
- Monthly settlement sums the weekly claims of the month. The holdback is
  released minus recovery for the same manufacturer and month. Recovery above
  the holdback is reported as `unrecovered_shortage`; it is not silently lost.
- Payments: one row per weekly initial payment, one per monthly release, one
  negative row per recovery deduction.
- Duplicate protection: duplicate transaction IDs are rejected on load, the
  weekly builder keeps a registry keyed by manufacturer/week, and the monthly
  builder keys by manufacturer/month. `duplicates_prevented` is reported in the
  summary.

## 7. Financial precision

`decimal.Decimal` with `ROUND_HALF_UP` everywhere. Paise for per-bag subsidy,
whole rupees for claim and recovery totals. No float arithmetic.

## 8. Demo dataset

`data/` is synthetic. It covers: accepted sale, MRP violation, failed
authentication, per-transaction cap, seasonal partial acceptance, inactive
dealer, zero stock, diversion A and C with suspension, held claims, recovery
from a 0.25 bag shortage, and malformed plus duplicate records.

## 9. Open items for integration

- Replace the baseline bodies of `business_rules.py` and `inventory.py` with the
  owners' implementations. Keep the signatures listed in section 2.
- Confirm the real CSV column names against the assignment sample files. If a
  name differs, change the column constant in `src/transaction_engine.py` only.
- Confirm the policy thresholds (cap 20, allowance 100, subsidy rates) against
  the assignment text. They live in `config/business_rules.json`.
