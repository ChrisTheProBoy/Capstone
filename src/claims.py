"""Manufacturer claims (BR-10) and subsidy recovery for PS-200.

Weekly claims are built from authenticated retail sales. Each claim pays 95%
immediately and holds back 5%. The monthly settlement releases the holdback,
minus stock-reconciliation recovery. Weekly and monthly figures come from the
same per-sale subsidy amounts, so no subsidy is counted twice.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .common import (
    RULE_CLAIMS,
    SaleDecision,
    fmt_money,
    fmt_qty,
    money,
    qty,
    rupees,
    to_decimal,
)


def week_start(day: date) -> date:
    """Monday of the ISO week that contains `day`."""
    return day - timedelta(days=day.weekday())


@dataclass
class WeeklyClaim:
    claim_id: str
    manufacturer_id: str
    week_start: str
    week_end: str
    month: str
    sales_count: int = 0
    accepted_quantity: Decimal = Decimal("0")
    subsidy_quantity: Decimal = Decimal("0")
    gross_subsidy: Decimal = Decimal("0")
    initial_payment: Decimal = Decimal("0")
    holdback: Decimal = Decimal("0")
    held_subsidy: Decimal = Decimal("0")
    held_sales_count: int = 0
    transaction_ids: List[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.gross_subsidy <= 0:
            return "HELD"
        return "INITIAL_PAID_HOLDBACK_HELD"

    def to_row(self) -> Dict[str, str]:
        return {
            "claim_id": self.claim_id,
            "manufacturer_id": self.manufacturer_id,
            "week_start": self.week_start,
            "week_end": self.week_end,
            "month": self.month,
            "sales_count": str(self.sales_count),
            "accepted_quantity": fmt_qty(self.accepted_quantity),
            "subsidy_quantity": fmt_qty(self.subsidy_quantity),
            "gross_subsidy": fmt_money(self.gross_subsidy),
            "initial_payment_95": fmt_money(self.initial_payment),
            "holdback_5": fmt_money(self.holdback),
            "held_subsidy_suspended_dealers": fmt_money(self.held_subsidy),
            "held_sales_count": str(self.held_sales_count),
            "status": self.status,
            "rule_id": RULE_CLAIMS,
        }


@dataclass
class MonthlyClaim:
    claim_id: str
    manufacturer_id: str
    month: str
    week_count: int = 0
    sales_count: int = 0
    accepted_quantity: Decimal = Decimal("0")
    subsidy_quantity: Decimal = Decimal("0")
    gross_subsidy: Decimal = Decimal("0")
    initial_payment: Decimal = Decimal("0")
    holdback: Decimal = Decimal("0")
    recovered: Decimal = Decimal("0")
    holdback_released: Decimal = Decimal("0")
    unrecovered_shortage: Decimal = Decimal("0")
    held_subsidy: Decimal = Decimal("0")
    weekly_claim_ids: List[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.gross_subsidy <= 0:
            return "HELD"
        if self.recovered >= self.holdback:
            return "SETTLED_FULLY_RECOVERED"
        return "SETTLED"

    def to_row(self) -> Dict[str, str]:
        return {
            "claim_id": self.claim_id,
            "manufacturer_id": self.manufacturer_id,
            "month": self.month,
            "week_count": str(self.week_count),
            "sales_count": str(self.sales_count),
            "accepted_quantity": fmt_qty(self.accepted_quantity),
            "subsidy_quantity": fmt_qty(self.subsidy_quantity),
            "gross_subsidy": fmt_money(self.gross_subsidy),
            "initial_payment_95": fmt_money(self.initial_payment),
            "holdback_5": fmt_money(self.holdback),
            "recovered_amount": fmt_money(self.recovered),
            "holdback_released": fmt_money(self.holdback_released),
            "unrecovered_shortage": fmt_money(self.unrecovered_shortage),
            "held_subsidy_suspended_dealers": fmt_money(self.held_subsidy),
            "weekly_claim_ids": ";".join(self.weekly_claim_ids),
            "status": self.status,
            "rule_id": RULE_CLAIMS,
        }


@dataclass
class Recovery:
    recovery_id: str
    dealer_id: str
    manufacturer_id: str
    product_id: str
    month: str
    shortage_quantity: Decimal
    subsidy_per_bag: Decimal
    recovery_amount: Decimal
    source: str = "STOCK_RECONCILIATION"

    def to_row(self) -> Dict[str, str]:
        return {
            "recovery_id": self.recovery_id,
            "dealer_id": self.dealer_id,
            "manufacturer_id": self.manufacturer_id,
            "product_id": self.product_id,
            "month": self.month,
            "shortage_quantity": fmt_qty(self.shortage_quantity),
            "subsidy_per_bag": fmt_money(self.subsidy_per_bag),
            "recovery_amount": fmt_money(self.recovery_amount),
            "source": self.source,
            "rule_id": RULE_CLAIMS,
            "status": "RECOVERED_FROM_HOLDBACK",
        }


class ClaimsCalculator:
    """Builds weekly claims, monthly settlements, payments and recoveries."""

    def __init__(self, config: Mapping[str, Any]):
        claims_config = dict(config.get("claims", {}))
        self.initial_share = to_decimal(claims_config.get("initial_payment_share", "0.95"), "initial_payment_share")
        self.holdback_share = to_decimal(claims_config.get("holdback_share", "0.05"), "holdback_share")
        self._weekly: Dict[Tuple[str, str], WeeklyClaim] = {}
        self._monthly: Dict[Tuple[str, str], MonthlyClaim] = {}
        self._recoveries: List[Recovery] = []
        self.duplicates_prevented = 0

    # -- weekly -----------------------------------------------------------
    def build_weekly(
        self,
        decisions: Iterable[SaleDecision],
        suspended: Optional[Set[Tuple[str, str]]] = None,
    ) -> List[WeeklyClaim]:
        suspended = suspended or set()
        buckets: Dict[Tuple[str, str], WeeklyClaim] = {}
        seen_transactions: Set[str] = set()

        for decision in decisions:
            if decision.accepted_quantity <= 0 or decision.subsidy_quantity <= 0:
                continue
            if decision.transaction_id in seen_transactions:
                self.duplicates_prevented += 1
                continue
            seen_transactions.add(decision.transaction_id)

            day = date.fromisoformat(decision.sale_date)
            start = week_start(day)
            key = (decision.manufacturer_id, start.isoformat())
            claim = buckets.get(key)
            if claim is None:
                claim = WeeklyClaim(
                    claim_id=f"WCLM-{decision.manufacturer_id}-{start.isoformat()}",
                    manufacturer_id=decision.manufacturer_id,
                    week_start=start.isoformat(),
                    week_end=(start + timedelta(days=6)).isoformat(),
                    month=start.isoformat()[:7],
                )
                buckets[key] = claim

            amount = money(decision.subsidy_amount)
            if (decision.dealer_id, decision.month_key) in suspended:
                claim.held_subsidy += amount
                claim.held_sales_count += 1
                continue

            claim.sales_count += 1
            claim.accepted_quantity += decision.accepted_quantity
            claim.subsidy_quantity += decision.subsidy_quantity
            claim.gross_subsidy += amount
            claim.transaction_ids.append(decision.transaction_id)

        for key, claim in buckets.items():
            claim.gross_subsidy = rupees(claim.gross_subsidy)
            claim.initial_payment = rupees(claim.gross_subsidy * self.initial_share)
            claim.holdback = claim.gross_subsidy - claim.initial_payment
            claim.held_subsidy = rupees(claim.held_subsidy)
            claim.accepted_quantity = qty(claim.accepted_quantity)
            claim.subsidy_quantity = qty(claim.subsidy_quantity)
            if key in self._weekly:
                self.duplicates_prevented += 1
                continue  # idempotent: never add the same manufacturer/week twice
            self._weekly[key] = claim

        return self.weekly_claims()

    def weekly_claims(self) -> List[WeeklyClaim]:
        return [self._weekly[key] for key in sorted(self._weekly)]

    # -- recovery ---------------------------------------------------------
    def build_recoveries(
        self,
        reconciliation_rows: Iterable[Mapping[str, str]],
        products: Mapping[str, Any],
        default_month: str,
    ) -> List[Recovery]:
        recoveries: List[Recovery] = []
        for row in reconciliation_rows:
            shortage = qty(to_decimal(row.get("shortage_bags", "0"), "shortage_bags"))
            if shortage <= 0:
                continue
            product_id = row.get("product_id", "")
            product = products.get(product_id)
            if product is None:
                continue
            rate = money(product.subsidy_per_bag)
            amount = rupees(shortage * rate)
            if amount <= 0:
                continue
            month = str(row.get("counted_on", "") or default_month)[:7]
            recoveries.append(
                Recovery(
                    recovery_id=f"REC-{len(recoveries) + 1:05d}",
                    dealer_id=row.get("dealer_id", ""),
                    manufacturer_id=product.manufacturer_id,
                    product_id=product_id,
                    month=month,
                    shortage_quantity=shortage,
                    subsidy_per_bag=rate,
                    recovery_amount=amount,
                )
            )
        self._recoveries = recoveries
        return recoveries

    def recoveries(self) -> List[Recovery]:
        return list(self._recoveries)

    # -- monthly ----------------------------------------------------------
    def build_monthly(self, recoveries: Optional[Iterable[Recovery]] = None) -> List[MonthlyClaim]:
        if recoveries is not None:
            self._recoveries = list(recoveries)
        recovery_by_key: Dict[Tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
        for recovery in self._recoveries:
            recovery_by_key[(recovery.manufacturer_id, recovery.month)] += recovery.recovery_amount

        buckets: Dict[Tuple[str, str], MonthlyClaim] = {}
        for claim in self.weekly_claims():
            key = (claim.manufacturer_id, claim.month)
            monthly = buckets.get(key)
            if monthly is None:
                monthly = MonthlyClaim(
                    claim_id=f"MCLM-{claim.manufacturer_id}-{claim.month}",
                    manufacturer_id=claim.manufacturer_id,
                    month=claim.month,
                )
                buckets[key] = monthly
            monthly.week_count += 1
            monthly.sales_count += claim.sales_count
            monthly.accepted_quantity += claim.accepted_quantity
            monthly.subsidy_quantity += claim.subsidy_quantity
            monthly.gross_subsidy += claim.gross_subsidy
            monthly.initial_payment += claim.initial_payment
            monthly.holdback += claim.holdback
            monthly.held_subsidy += claim.held_subsidy
            monthly.weekly_claim_ids.append(claim.claim_id)

        for key, monthly in buckets.items():
            monthly.gross_subsidy = rupees(monthly.gross_subsidy)
            monthly.initial_payment = rupees(monthly.initial_payment)
            monthly.holdback = monthly.gross_subsidy - monthly.initial_payment
            monthly.held_subsidy = rupees(monthly.held_subsidy)
            monthly.accepted_quantity = qty(monthly.accepted_quantity)
            monthly.subsidy_quantity = qty(monthly.subsidy_quantity)
            recovered = rupees(recovery_by_key.get(key, Decimal("0")))
            monthly.recovered = recovered
            monthly.holdback_released = max(Decimal("0"), monthly.holdback - recovered)
            monthly.unrecovered_shortage = max(Decimal("0"), recovered - monthly.holdback)
            if key in self._monthly:
                self.duplicates_prevented += 1
                continue
            self._monthly[key] = monthly

        return self.monthly_claims()

    def monthly_claims(self) -> List[MonthlyClaim]:
        return [self._monthly[key] for key in sorted(self._monthly)]

    # -- payments ---------------------------------------------------------
    def payments(self) -> List[Dict[str, str]]:
        rows: List[Dict[str, str]] = []
        for claim in self.weekly_claims():
            if claim.initial_payment <= 0:
                continue
            rows.append(
                {
                    "payment_id": f"PAY-W-{claim.claim_id}",
                    "claim_id": claim.claim_id,
                    "manufacturer_id": claim.manufacturer_id,
                    "period": f"{claim.week_start}..{claim.week_end}",
                    "payment_type": "WEEKLY_INITIAL_95",
                    "gross_amount": fmt_money(claim.gross_subsidy),
                    "amount": fmt_money(claim.initial_payment),
                    "status": "PAID",
                    "rule_id": RULE_CLAIMS,
                }
            )
        for claim in self.monthly_claims():
            if claim.holdback_released <= 0:
                continue
            rows.append(
                {
                    "payment_id": f"PAY-M-{claim.claim_id}",
                    "claim_id": claim.claim_id,
                    "manufacturer_id": claim.manufacturer_id,
                    "period": claim.month,
                    "payment_type": "MONTHLY_HOLDBACK_RELEASE",
                    "gross_amount": fmt_money(claim.holdback),
                    "amount": fmt_money(claim.holdback_released),
                    "status": "PAID",
                    "rule_id": RULE_CLAIMS,
                }
            )
        for recovery in self._recoveries:
            rows.append(
                {
                    "payment_id": f"PAY-R-{recovery.recovery_id}",
                    "claim_id": f"MCLM-{recovery.manufacturer_id}-{recovery.month}",
                    "manufacturer_id": recovery.manufacturer_id,
                    "period": recovery.month,
                    "payment_type": "RECOVERY_DEDUCTION",
                    "gross_amount": fmt_money(recovery.recovery_amount),
                    "amount": fmt_money(-recovery.recovery_amount),
                    "status": "RECOVERED",
                    "rule_id": RULE_CLAIMS,
                }
            )
        return rows
