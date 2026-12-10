"""Diversion detection (BR-09) for PS-200.

Three checks, all evaluated on accepted physical sales:

A. One farmer buys more than 25 bags in one day.
B. The top 20 buyers account for more than 50% of a dealer's monthly sales.
C. One POS device records more than 10 sales in one hour.

Thresholds are strict: exactly 25 bags, exactly 50% and exactly 10 sales/hour
do not trigger. Two or more flags for one dealer in one month suspend that
dealer's subsidy claims pending inspection.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .common import (
    RULE_DIVERSION,
    SaleDecision,
    fmt_qty,
    qty,
    to_decimal,
)

CHECK_A = "A"
CHECK_B = "B"
CHECK_C = "C"


@dataclass
class DiversionFlag:
    flag_id: str
    dealer_id: str
    month: str
    check_code: str
    subject: str
    metric: str
    threshold: str
    detail: str
    transaction_count: int = 0
    quantity: Decimal = Decimal("0")

    @property
    def check_name(self) -> str:
        return {
            CHECK_A: "FARMER_DAILY_VOLUME",
            CHECK_B: "TOP20_BUYER_CONCENTRATION",
            CHECK_C: "POS_HOURLY_VELOCITY",
        }[self.check_code]

    def to_row(self) -> Dict[str, str]:
        return {
            "flag_id": self.flag_id,
            "dealer_id": self.dealer_id,
            "month": self.month,
            "check_code": self.check_code,
            "check_name": self.check_name,
            "subject": self.subject,
            "metric": self.metric,
            "threshold": self.threshold,
            "detail": self.detail,
            "transaction_count": str(self.transaction_count),
            "quantity_bags": fmt_qty(self.quantity),
            "rule_id": RULE_DIVERSION,
            "status": "OPEN",
        }


@dataclass
class Suspension:
    dealer_id: str
    month: str
    flag_count: int
    checks: List[str] = field(default_factory=list)
    flag_ids: List[str] = field(default_factory=list)

    def to_row(self) -> Dict[str, str]:
        return {
            "dealer_id": self.dealer_id,
            "month": self.month,
            "flag_count": str(self.flag_count),
            "checks": ";".join(self.checks),
            "flag_ids": ";".join(self.flag_ids),
            "rule_id": RULE_DIVERSION,
            "status": "SUSPENDED",
            "action": "SUBSIDY_CLAIMS_HELD_PENDING_INSPECTION",
        }


class DiversionDetector:
    def __init__(self, config: Mapping[str, Any]):
        diversion = dict(config.get("diversion", {}))
        self.day_limit = qty(to_decimal(diversion.get("single_day_bag_limit", "25"), "single_day_bag_limit"))
        self.share_limit = to_decimal(
            diversion.get("concentration_share_limit", "0.50"), "concentration_share_limit"
        )
        self.top_n = int(diversion.get("concentration_top_n", 20))
        self.min_buyers = int(diversion.get("concentration_min_buyers", self.top_n + 1))
        self.hour_limit = int(diversion.get("sales_per_hour_limit", 10))
        self.flags_for_suspension = int(diversion.get("flags_for_suspension", 2))

    # -- checks -----------------------------------------------------------
    def _check_a(self, decisions: Sequence[SaleDecision]) -> List[DiversionFlag]:
        daily: Dict[Tuple[str, str], List[SaleDecision]] = defaultdict(list)
        for decision in decisions:
            daily[(decision.farmer_id, decision.sale_date)].append(decision)
        flags: List[DiversionFlag] = []
        for (farmer_id, sale_date), sales in sorted(daily.items()):
            total = qty(sum((s.accepted_quantity for s in sales), Decimal("0")))
            if total <= self.day_limit:
                continue
            dealers = sorted({s.dealer_id for s in sales})
            for dealer_id in dealers:
                dealer_sales = [s for s in sales if s.dealer_id == dealer_id]
                flags.append(
                    DiversionFlag(
                        flag_id="",
                        dealer_id=dealer_id,
                        month=sale_date[:7],
                        check_code=CHECK_A,
                        subject=farmer_id,
                        metric=fmt_qty(total),
                        threshold=fmt_qty(self.day_limit),
                        detail=(
                            f"farmer {farmer_id} bought {fmt_qty(total)} bags on {sale_date} "
                            f"({len(sales)} sales, limit {fmt_qty(self.day_limit)})"
                        ),
                        transaction_count=len(dealer_sales),
                        quantity=total,
                    )
                )
        return flags

    def _check_b(self, decisions: Sequence[SaleDecision]) -> List[DiversionFlag]:
        monthly: Dict[Tuple[str, str], Dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: Decimal("0")))
        sale_counts: Dict[Tuple[str, str], int] = defaultdict(int)
        for decision in decisions:
            monthly[(decision.dealer_id, decision.month_key)][decision.farmer_id] += decision.accepted_quantity
            sale_counts[(decision.dealer_id, decision.month_key)] += 1
        flags: List[DiversionFlag] = []
        for (dealer_id, month), buyers in sorted(monthly.items()):
            if len(buyers) < self.min_buyers:
                continue  # top-N would include every buyer; the check is not meaningful
            total = sum(buyers.values(), Decimal("0"))
            if total <= 0:
                continue
            ranked = sorted(buyers.items(), key=lambda item: (-item[1], item[0]))
            top = ranked[: self.top_n]
            top_qty = sum((value for _, value in top), Decimal("0"))
            share = top_qty / total
            if share <= self.share_limit:
                continue
            flags.append(
                DiversionFlag(
                    flag_id="",
                    dealer_id=dealer_id,
                    month=month,
                    check_code=CHECK_B,
                    subject=f"TOP{self.top_n}",
                    metric=f"{share:.4f}",
                    threshold=f"{self.share_limit:.4f}",
                    detail=(
                        f"top {self.top_n} of {len(buyers)} buyers hold {share * 100:.2f}% "
                        f"of {fmt_qty(total)} bags in {month}"
                    ),
                    transaction_count=sale_counts[(dealer_id, month)],
                    quantity=qty(top_qty),
                )
            )
        return flags

    def _check_c(self, decisions: Sequence[SaleDecision]) -> List[DiversionFlag]:
        hourly: Dict[Tuple[str, str], List[SaleDecision]] = defaultdict(list)
        for decision in decisions:
            if not decision.pos_device_id:
                continue
            hour = decision.sale_time[:2]
            hourly[(decision.pos_device_id, f"{decision.sale_date}T{hour}")].append(decision)
        flags: List[DiversionFlag] = []
        for (device_id, hour_key), sales in sorted(hourly.items()):
            if len(sales) <= self.hour_limit:
                continue
            dealers = sorted({s.dealer_id for s in sales})
            for dealer_id in dealers:
                dealer_sales = [s for s in sales if s.dealer_id == dealer_id]
                if len(dealer_sales) <= self.hour_limit:
                    continue
                flags.append(
                    DiversionFlag(
                        flag_id="",
                        dealer_id=dealer_id,
                        month=hour_key[:7],
                        check_code=CHECK_C,
                        subject=device_id,
                        metric=str(len(dealer_sales)),
                        threshold=str(self.hour_limit),
                        detail=(
                            f"POS device {device_id} recorded {len(dealer_sales)} sales in hour "
                            f"{hour_key} (limit {self.hour_limit})"
                        ),
                        transaction_count=len(dealer_sales),
                        quantity=qty(sum((s.accepted_quantity for s in dealer_sales), Decimal("0"))),
                    )
                )
        return flags

    # -- orchestration ----------------------------------------------------
    def detect(self, decisions: Iterable[SaleDecision]) -> Tuple[List[DiversionFlag], List[Suspension]]:
        accepted = [d for d in decisions if d.accepted_quantity > 0]
        flags = self._check_a(accepted) + self._check_b(accepted) + self._check_c(accepted)
        flags.sort(key=lambda f: (f.month, f.dealer_id, f.check_code, f.subject))
        for index, flag in enumerate(flags, start=1):
            flag.flag_id = f"FLG-{index:05d}"

        grouped: Dict[Tuple[str, str], List[DiversionFlag]] = defaultdict(list)
        for flag in flags:
            grouped[(flag.dealer_id, flag.month)].append(flag)

        suspensions: List[Suspension] = []
        for (dealer_id, month), dealer_flags in sorted(grouped.items()):
            checks = sorted({f.check_code for f in dealer_flags})
            if len(checks) < self.flags_for_suspension:
                continue
            suspensions.append(
                Suspension(
                    dealer_id=dealer_id,
                    month=month,
                    flag_count=len(dealer_flags),
                    checks=checks,
                    flag_ids=[f.flag_id for f in dealer_flags],
                )
            )
        return flags, suspensions

    @staticmethod
    def suspended_keys(suspensions: Iterable[Suspension]) -> Set[Tuple[str, str]]:
        return {(s.dealer_id, s.month) for s in suspensions}
