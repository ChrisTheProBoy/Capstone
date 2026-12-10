"""Report generation for PS-200.

Writes the ten required output files. Every report is deterministic: rows are
sorted by stable keys and amounts are formatted with Decimal.
"""

from __future__ import annotations

import csv
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence

from .claims import MonthlyClaim, Recovery, WeeklyClaim
from .common import (
    SALE_DECISION_COLUMNS,
    STATUS_ACCEPTED,
    STATUS_PARTIAL,
    STATUS_REJECTED,
    SaleDecision,
    fmt_money,
    fmt_qty,
    rupees,
)
from .diversion import DiversionFlag, Suspension

RECONCILIATION_COLUMNS = [
    "dealer_id",
    "product_id",
    "opening_stock_bags",
    "issued_bags",
    "closing_expected_bags",
    "physical_count_bags",
    "shortage_bags",
    "surplus_bags",
    "status",
]

WEEKLY_CLAIM_COLUMNS = [
    "claim_id",
    "manufacturer_id",
    "week_start",
    "week_end",
    "month",
    "sales_count",
    "accepted_quantity",
    "subsidy_quantity",
    "gross_subsidy",
    "initial_payment_95",
    "holdback_5",
    "held_subsidy_suspended_dealers",
    "held_sales_count",
    "status",
    "rule_id",
]

MONTHLY_CLAIM_COLUMNS = [
    "claim_id",
    "manufacturer_id",
    "month",
    "week_count",
    "sales_count",
    "accepted_quantity",
    "subsidy_quantity",
    "gross_subsidy",
    "initial_payment_95",
    "holdback_5",
    "recovered_amount",
    "holdback_released",
    "unrecovered_shortage",
    "held_subsidy_suspended_dealers",
    "weekly_claim_ids",
    "status",
    "rule_id",
]

PAYMENT_COLUMNS = [
    "payment_id",
    "claim_id",
    "manufacturer_id",
    "period",
    "payment_type",
    "gross_amount",
    "amount",
    "status",
    "rule_id",
]

RECOVERY_COLUMNS = [
    "recovery_id",
    "dealer_id",
    "manufacturer_id",
    "product_id",
    "month",
    "shortage_quantity",
    "subsidy_per_bag",
    "recovery_amount",
    "source",
    "rule_id",
    "status",
]

FLAG_COLUMNS = [
    "flag_id",
    "dealer_id",
    "month",
    "check_code",
    "check_name",
    "subject",
    "metric",
    "threshold",
    "detail",
    "transaction_count",
    "quantity_bags",
    "rule_id",
    "status",
]

SUSPENSION_COLUMNS = [
    "dealer_id",
    "month",
    "flag_count",
    "checks",
    "flag_ids",
    "rule_id",
    "status",
    "action",
]

REJECTED_COLUMNS = [
    "transaction_id",
    "decision_id",
    "dealer_id",
    "farmer_id",
    "product_id",
    "sale_date",
    "sale_time",
    "requested_quantity",
    "accepted_quantity",
    "rejected_quantity",
    "status",
    "rule_id",
    "reason",
]


def write_csv(path: Path, columns: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})
            count += 1
    return count


def build_reconciliation_rows(
    inventory_rows: Sequence[Mapping[str, str]],
    reconciliation_rows: Sequence[Mapping[str, str]],
) -> List[Dict[str, str]]:
    """Merge the stock ledger with physical counts (counts are optional)."""
    counted = {(row["dealer_id"], row["product_id"]): row for row in reconciliation_rows}
    rows: List[Dict[str, str]] = []
    seen = set()
    for row in inventory_rows:
        key = (row["dealer_id"], row["product_id"])
        seen.add(key)
        physical = counted.get(key)
        merged = dict(row)
        if physical is None:
            merged.update(
                {
                    "physical_count_bags": "",
                    "shortage_bags": "0.000",
                    "surplus_bags": "0.000",
                    "status": "NOT_COUNTED",
                }
            )
        else:
            merged.update(
                {
                    "physical_count_bags": physical.get("physical_count_bags", ""),
                    "shortage_bags": physical.get("shortage_bags", "0.000"),
                    "surplus_bags": physical.get("surplus_bags", "0.000"),
                    "status": physical.get("status", ""),
                }
            )
        rows.append(merged)
    for key, physical in sorted(counted.items()):
        if key in seen:
            continue
        rows.append(dict(physical))
    return rows


class ReportGenerator:
    def __init__(self, output_dir: Path):
        self.output_dir = Path(output_dir)

    def write_all(
        self,
        decisions: Sequence[SaleDecision],
        rejected_rows: Sequence[Mapping[str, str]],
        weekly: Sequence[WeeklyClaim],
        monthly: Sequence[MonthlyClaim],
        payments: Sequence[Mapping[str, str]],
        reconciliation: Sequence[Mapping[str, str]],
        recoveries: Sequence[Recovery],
        flags: Sequence[DiversionFlag],
        suspensions: Sequence[Suspension],
        summary: Mapping[str, Any],
    ) -> Dict[str, int]:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        counts: Dict[str, int] = {}
        counts["sale_decisions.csv"] = write_csv(
            self.output_dir / "sale_decisions.csv",
            SALE_DECISION_COLUMNS,
            [d.to_row() for d in decisions],
        )
        counts["rejected_transactions.csv"] = write_csv(
            self.output_dir / "rejected_transactions.csv", REJECTED_COLUMNS, rejected_rows
        )
        counts["weekly_manufacturer_claims.csv"] = write_csv(
            self.output_dir / "weekly_manufacturer_claims.csv",
            WEEKLY_CLAIM_COLUMNS,
            [c.to_row() for c in weekly],
        )
        counts["monthly_manufacturer_claims.csv"] = write_csv(
            self.output_dir / "monthly_manufacturer_claims.csv",
            MONTHLY_CLAIM_COLUMNS,
            [c.to_row() for c in monthly],
        )
        counts["manufacturer_payments.csv"] = write_csv(
            self.output_dir / "manufacturer_payments.csv", PAYMENT_COLUMNS, payments
        )
        counts["dealer_reconciliation.csv"] = write_csv(
            self.output_dir / "dealer_reconciliation.csv", RECONCILIATION_COLUMNS, reconciliation
        )
        counts["subsidy_recovery.csv"] = write_csv(
            self.output_dir / "subsidy_recovery.csv",
            RECOVERY_COLUMNS,
            [r.to_row() for r in recoveries],
        )
        counts["diversion_flags.csv"] = write_csv(
            self.output_dir / "diversion_flags.csv", FLAG_COLUMNS, [f.to_row() for f in flags]
        )
        counts["suspended_dealers.csv"] = write_csv(
            self.output_dir / "suspended_dealers.csv",
            SUSPENSION_COLUMNS,
            [s.to_row() for s in suspensions],
        )
        text = self.render_summary(summary, counts)
        (self.output_dir / "execution_summary.txt").write_text(text, encoding="utf-8")
        counts["execution_summary.txt"] = 1
        return counts

    # -- summary ----------------------------------------------------------
    def render_summary(self, summary: Mapping[str, Any], counts: Mapping[str, int]) -> str:
        lines: List[str] = []
        add = lines.append
        add("PS-200 TRANSACTION & INTEGRATION ENGINE - EXECUTION SUMMARY")
        add("=" * 62)
        add(f"Run timestamp          : {summary.get('run_timestamp', '')}")
        add(f"Data directory         : {summary.get('data_dir', '')}")
        add(f"Output directory       : {summary.get('output_dir', '')}")
        add(f"Policy year            : {summary.get('policy_year', '')}")
        add("")
        add("INPUT")
        add("-" * 62)
        add(f"Input files loaded     : {', '.join(summary.get('files_loaded', [])) or '(none)'}")
        add(f"POS sales read         : {summary.get('sales_read', 0)}")
        add(f"Malformed/duplicate    : {summary.get('invalid_records', 0)}")
        add("")
        add("TRANSACTION DECISIONS")
        add("-" * 62)
        add(f"Transactions processed : {summary.get('processed', 0)}")
        add(f"Accepted in full       : {summary.get('accepted', 0)}")
        add(f"Partially accepted     : {summary.get('partial', 0)}")
        add(f"Rejected               : {summary.get('rejected', 0)}")
        add(f"Requested quantity     : {fmt_qty(summary.get('requested_qty', Decimal('0')))} bags")
        add(f"Accepted quantity      : {fmt_qty(summary.get('accepted_qty', Decimal('0')))} bags")
        add(f"Rejected quantity      : {fmt_qty(summary.get('rejected_qty', Decimal('0')))} bags")
        add(f"Subsidy quantity       : {fmt_qty(summary.get('subsidy_qty', Decimal('0')))} bags")
        add(f"Subsidy value          : {fmt_money(summary.get('subsidy_amount', Decimal('0')))} INR")
        add("")
        add("REJECTION REASONS")
        add("-" * 62)
        reasons: Counter = summary.get("rejection_reasons", Counter())
        if reasons:
            for rule_id, count in sorted(reasons.items()):
                add(f"{rule_id:<22}: {count}")
        else:
            add("(none)")
        add("")
        add("DIVERSION (BR-09)")
        add("-" * 62)
        add(f"Flags raised           : {summary.get('flag_count', 0)}")
        add(f"Suspended dealers      : {summary.get('suspension_count', 0)}")
        add(f"Held subsidy (susp.)   : {fmt_money(summary.get('held_subsidy', Decimal('0')))} INR")
        add("")
        add("MANUFACTURER CLAIMS (BR-10)")
        add("-" * 62)
        add(f"Weekly claims          : {summary.get('weekly_claim_count', 0)}")
        add(f"Monthly settlements    : {summary.get('monthly_claim_count', 0)}")
        add(f"Gross subsidy          : {fmt_money(summary.get('gross_subsidy', Decimal('0')))} INR")
        add(f"Initial payment (95%)  : {fmt_money(summary.get('initial_payment', Decimal('0')))} INR")
        add(f"Holdback (5%)          : {fmt_money(summary.get('holdback', Decimal('0')))} INR")
        add(f"Recovered              : {fmt_money(summary.get('recovered', Decimal('0')))} INR")
        add(f"Holdback released      : {fmt_money(summary.get('holdback_released', Decimal('0')))} INR")
        add(f"Duplicate claims blocked: {summary.get('duplicates_prevented', 0)}")
        add("")
        add("STOCK")
        add("-" * 62)
        add(f"Stock positions        : {summary.get('stock_positions', 0)}")
        add(f"Physical counts        : {summary.get('physical_counts', 0)}")
        add(f"Shortage quantity      : {fmt_qty(summary.get('shortage_qty', Decimal('0')))} bags")
        add("")
        add("OUTPUT FILES")
        add("-" * 62)
        for name in sorted(counts):
            add(f"{name:<34}: {counts[name]} row(s)")
        warnings = summary.get("warnings", [])
        if warnings:
            add("")
            add("WARNINGS")
            add("-" * 62)
            for warning in warnings:
                add(f"- {warning}")
        add("")
        add("STATUS: COMPLETED")
        return "\n".join(lines) + "\n"
