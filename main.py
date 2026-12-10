"""PS-200 Transaction & Integration Engine - command line entry point.

Usage:
    python main.py --data-dir data --output-dir outputs
    python main.py --data-dir data --output-dir outputs --config config/business_rules.json
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Optional

from src.business_rules import BusinessRules
from src.claims import ClaimsCalculator
from src.common import (
    STATUS_ACCEPTED,
    STATUS_PARTIAL,
    STATUS_REJECTED,
    DataError,
    RecordError,
    fmt_money,
    fmt_qty,
    load_config,
    rupees,
)
from src.diversion import DiversionDetector
from src.inventory import Inventory
from src.report_generator import ReportGenerator, build_reconciliation_rows
from src.transaction_engine import InputBundle, TransactionEngine


def run_pipeline(
    data_dir: Path,
    output_dir: Path,
    config_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run the full pipeline and return a summary dictionary."""
    data_dir = Path(data_dir)
    output_dir = Path(output_dir)
    config = load_config(config_path)

    bundle = InputBundle.load(data_dir)
    rules = BusinessRules(config)
    inventory = Inventory(config)
    inventory.load_rows(bundle.inventory_rows)

    engine = TransactionEngine(rules, inventory, bundle)
    engine.process_all()
    decisions = engine.all_decisions()

    detector = DiversionDetector(config)
    flags, suspensions = detector.detect(engine.accepted_decisions())
    suspended = DiversionDetector.suspended_keys(suspensions)

    reconciliation = inventory.reconcile(bundle.physical_rows)
    reconciliation_rows = build_reconciliation_rows(inventory.snapshot(), reconciliation)

    sale_dates = [d.sale_date for d in engine.accepted_decisions() if d.sale_date]
    default_month = max(sale_dates)[:7] if sale_dates else date.today().isoformat()[:7]

    claims = ClaimsCalculator(config)
    weekly = claims.build_weekly(engine.accepted_decisions(), suspended)
    recoveries = claims.build_recoveries(reconciliation, bundle.products, default_month)
    monthly = claims.build_monthly(recoveries)
    payments = claims.payments()

    requested_qty = sum((d.requested_quantity for d in decisions), Decimal("0"))
    accepted_qty = sum((d.accepted_quantity for d in decisions), Decimal("0"))
    rejected_qty = sum((d.rejected_quantity for d in decisions), Decimal("0"))
    subsidy_qty = sum((d.subsidy_quantity for d in decisions), Decimal("0"))
    subsidy_amount = sum((d.subsidy_amount for d in decisions), Decimal("0"))

    rejection_reasons: Counter = Counter()
    for decision in decisions:
        if decision.status == STATUS_ACCEPTED:
            continue
        rule_id = decision.primary_rule_id or (
            decision.rule_ids[-1] if decision.rule_ids else "UNKNOWN"
        )
        rejection_reasons[rule_id] += 1

    gross_subsidy = rupees(sum((c.gross_subsidy for c in weekly), Decimal("0")))
    initial_payment = rupees(sum((c.initial_payment for c in weekly), Decimal("0")))
    holdback = rupees(sum((c.holdback for c in weekly), Decimal("0")))
    recovered = rupees(sum((r.recovery_amount for r in recoveries), Decimal("0")))
    holdback_released = rupees(sum((c.holdback_released for c in monthly), Decimal("0")))
    held_subsidy = rupees(sum((c.held_subsidy for c in weekly), Decimal("0")))
    shortage_qty = sum(
        (Decimal(row["shortage_bags"]) for row in reconciliation), Decimal("0")
    )

    summary: Dict[str, Any] = {
        "run_timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "data_dir": str(data_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
        "policy_year": config.get("policy_year", ""),
        "files_loaded": bundle.files_loaded,
        "warnings": bundle.warnings,
        "sales_read": len(bundle.sales),
        "invalid_records": len(bundle.invalid_sales),
        "processed": len(decisions),
        "accepted": sum(1 for d in decisions if d.status == STATUS_ACCEPTED),
        "partial": sum(1 for d in decisions if d.status == STATUS_PARTIAL),
        "rejected": sum(1 for d in decisions if d.status == STATUS_REJECTED),
        "requested_qty": requested_qty,
        "accepted_qty": accepted_qty,
        "rejected_qty": rejected_qty,
        "subsidy_qty": subsidy_qty,
        "subsidy_amount": subsidy_amount,
        "rejection_reasons": rejection_reasons,
        "flag_count": len(flags),
        "suspension_count": len(suspensions),
        "held_subsidy": held_subsidy,
        "weekly_claim_count": len(weekly),
        "monthly_claim_count": len(monthly),
        "gross_subsidy": gross_subsidy,
        "initial_payment": initial_payment,
        "holdback": holdback,
        "recovered": recovered,
        "holdback_released": holdback_released,
        "duplicates_prevented": claims.duplicates_prevented,
        "stock_positions": len(inventory.snapshot()),
        "physical_counts": len(reconciliation),
        "shortage_qty": shortage_qty,
    }

    generator = ReportGenerator(output_dir)
    counts = generator.write_all(
        decisions=decisions,
        rejected_rows=engine.rejected_rows(),
        weekly=weekly,
        monthly=monthly,
        payments=payments,
        reconciliation=reconciliation_rows,
        recoveries=recoveries,
        flags=flags,
        suspensions=suspensions,
        summary=summary,
    )
    summary["output_counts"] = counts
    summary["output_files"] = sorted(counts)
    return summary


def print_summary(summary: Dict[str, Any]) -> None:
    print("PS-200 Transaction & Integration Engine")
    print("=" * 42)
    print(f"Sales read        : {summary['sales_read']}")
    print(f"Processed         : {summary['processed']}")
    print(f"  accepted        : {summary['accepted']}")
    print(f"  partial         : {summary['partial']}")
    print(f"  rejected        : {summary['rejected']}")
    print(f"Accepted quantity : {fmt_qty(summary['accepted_qty'])} bags")
    print(f"Subsidy value     : {fmt_money(summary['subsidy_amount'])} INR")
    print(f"Diversion flags   : {summary['flag_count']}")
    print(f"Suspended dealers : {summary['suspension_count']}")
    print(f"Weekly claims     : {summary['weekly_claim_count']}")
    print(f"Monthly claims    : {summary['monthly_claim_count']}")
    print(f"Gross subsidy     : {fmt_money(summary['gross_subsidy'])} INR")
    print(f"Recovered         : {fmt_money(summary['recovered'])} INR")
    print(f"Output directory  : {summary['output_dir']}")
    print("Output files:")
    for name in summary["output_files"]:
        print(f"  - {name}")
    if summary["warnings"]:
        print("Warnings:")
        for warning in summary["warnings"]:
            print(f"  ! {warning}")
    print("Status: COMPLETED")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="PS-200 transaction, diversion, claims and reporting engine.",
    )
    parser.add_argument("--data-dir", default="data", help="Directory with input CSV files (default: data)")
    parser.add_argument("--output-dir", default="outputs", help="Directory for output files (default: outputs)")
    parser.add_argument(
        "--config",
        default=None,
        help="Optional JSON policy config (default: built-in policy thresholds)",
    )
    return parser


def main(argv: Optional[list] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        summary = run_pipeline(
            Path(args.data_dir),
            Path(args.output_dir),
            Path(args.config) if args.config else None,
        )
    except DataError as exc:
        print(f"INPUT ERROR: {exc}", file=sys.stderr)
        print(
            "Check the data directory and the CSV headers. "
            "See README.md for the expected schema.",
            file=sys.stderr,
        )
        return 2
    except RecordError as exc:
        print(f"DATA ERROR: {exc}", file=sys.stderr)
        return 2
    print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
