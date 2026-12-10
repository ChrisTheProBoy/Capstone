"""Business rules module (BR-01 .. BR-08) for PS-200.

INTEGRATION NOTE
----------------
This file is owned by the business-rules member. The implementation below is a
working baseline that keeps the interface stable for the integration layer.
Replace the bodies, keep the exported names and signatures:

    BusinessRules(config)
    BusinessRules.season_for_date(day) -> str
    BusinessRules.seasonal_allowance(farmer) -> Decimal
    BusinessRules.per_transaction_cap() -> Decimal
    BusinessRules.subsidy_rate(product) -> Decimal
    BusinessRules.evaluate(context) -> RuleOutcome

`context` keys: sale, dealer, farmer, product, season,
remaining_seasonal_allowance (Decimal).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Mapping, Optional

from .common import (
    RULE_AUTH,
    RULE_MRP,
    RULE_REGISTRATION,
    RULE_SEASON,
    RULE_SEASONAL_CAP,
    RULE_TRANSACTION_CAP,
    Dealer,
    Farmer,
    PosSale,
    Product,
    money,
    qty,
    to_decimal,
)


@dataclass
class RuleOutcome:
    """Result of the business-rule evaluation for one transaction."""

    allowed_quantity: Decimal
    season: str
    subsidy_eligible: bool = True
    blocking_rule: Optional[str] = None
    rule_ids: List[str] = field(default_factory=list)
    messages: List[str] = field(default_factory=list)
    seasonal_remaining: Decimal = Decimal("0")

    @property
    def rejected(self) -> bool:
        return self.blocking_rule is not None or self.allowed_quantity <= 0


class BusinessRules:
    """Stateless rule engine. All thresholds come from the config."""

    def __init__(self, config: Mapping[str, Any]):
        self.config = config
        self._cap = qty(to_decimal(config.get("per_transaction_cap_bags", "20"), "per_transaction_cap_bags"))
        self._allowance = qty(
            to_decimal(config.get("seasonal_allowance_bags", "100"), "seasonal_allowance_bags")
        )
        self._auth_types = {
            str(t).strip().upper() for t in config.get("allowed_authentication_types", [])
        }
        self._seasons = list(config.get("seasons", []))

    # -- season -----------------------------------------------------------
    def season_for_date(self, day: date) -> str:
        """Map a sale date to a season using the configured month windows."""
        for season in self._seasons:
            start = int(season["start_month"])
            end = int(season["end_month"])
            if start <= end:
                if start <= day.month <= end:
                    return str(season["name"])
            else:  # window wraps the new year, e.g. RABI Nov..Mar
                if day.month >= start or day.month <= end:
                    return str(season["name"])
        return "OFF-SEASON"

    # -- limits -----------------------------------------------------------
    def per_transaction_cap(self) -> Decimal:
        return self._cap

    def seasonal_allowance(self, farmer: Optional[Farmer]) -> Decimal:
        if farmer is not None and farmer.seasonal_allowance is not None:
            return qty(farmer.seasonal_allowance)
        return self._allowance

    def subsidy_rate(self, product: Product) -> Decimal:
        return money(product.subsidy_per_bag)

    # -- individual checks -------------------------------------------------
    def check_registration(
        self, dealer: Optional[Dealer], farmer: Optional[Farmer], product: Optional[Product]
    ) -> Optional[str]:
        problems = []
        if dealer is None:
            problems.append("dealer not registered")
        elif dealer.status != "ACTIVE":
            problems.append(f"dealer status {dealer.status or 'UNKNOWN'}")
        if farmer is None:
            problems.append("farmer not registered")
        elif farmer.status != "ACTIVE":
            problems.append(f"farmer status {farmer.status or 'UNKNOWN'}")
        if product is None:
            problems.append("product not registered")
        return "; ".join(problems) if problems else None

    def check_mrp(self, product: Product, selling_price: Decimal) -> Optional[str]:
        if selling_price > product.mrp:
            return (
                f"selling price {selling_price} exceeds MRP {product.mrp} "
                f"for product {product.product_id}"
            )
        return None

    def check_authentication(self, sale: PosSale) -> Optional[str]:
        auth_type = sale.authentication_type.strip().upper()
        auth_status = sale.authentication_status.strip().upper()
        if auth_status != "SUCCESS":
            return f"authentication status {auth_status or 'MISSING'} is not SUCCESS"
        if self._auth_types and auth_type not in self._auth_types:
            return f"authentication type {auth_type or 'MISSING'} is not accepted"
        return None

    def check_transaction_cap(self, requested: Decimal) -> Optional[str]:
        if requested > self._cap:
            return f"requested {qty(requested)} bags exceeds per-transaction cap {self._cap}"
        return None

    def check_seasonal_allowance(self, remaining: Decimal, requested: Decimal) -> Optional[str]:
        if remaining <= 0:
            return "farmer seasonal allowance is exhausted"
        if requested > remaining:
            return f"requested {qty(requested)} bags exceeds remaining seasonal allowance {qty(remaining)}"
        return None

    # -- composite evaluation ---------------------------------------------
    def evaluate(self, context: Mapping[str, Any]) -> RuleOutcome:
        """Run BR-01..BR-04 and return the allowed quantity.

        Inventory (BR-05) is applied by the transaction engine, because stock is
        stateful. The engine takes the minimum of this allowance, the remaining
        seasonal cap and the available stock.
        """
        sale: PosSale = context["sale"]
        dealer: Optional[Dealer] = context.get("dealer")
        farmer: Optional[Farmer] = context.get("farmer")
        product: Optional[Product] = context.get("product")
        season: str = context.get("season") or self.season_for_date(sale.sale_date)
        remaining: Decimal = qty(
            to_decimal(context.get("remaining_seasonal_allowance", "0"), "remaining_seasonal_allowance")
        )

        outcome = RuleOutcome(
            allowed_quantity=Decimal("0"),
            season=season,
            seasonal_remaining=remaining,
            rule_ids=[RULE_SEASON],
        )

        registration = self.check_registration(dealer, farmer, product)
        if registration:
            outcome.blocking_rule = RULE_REGISTRATION
            outcome.rule_ids.append(RULE_REGISTRATION)
            outcome.messages.append(registration)
            return outcome

        assert product is not None  # guarded by check_registration
        mrp_problem = self.check_mrp(product, sale.selling_price)
        if mrp_problem:
            outcome.blocking_rule = RULE_MRP
            outcome.rule_ids.append(RULE_MRP)
            outcome.messages.append(mrp_problem)
            return outcome

        auth_problem = self.check_authentication(sale)
        if auth_problem:
            outcome.blocking_rule = RULE_AUTH
            outcome.rule_ids.append(RULE_AUTH)
            outcome.subsidy_eligible = False
            outcome.messages.append(auth_problem)
            return outcome

        cap_problem = self.check_transaction_cap(sale.quantity)
        if cap_problem:
            outcome.blocking_rule = RULE_TRANSACTION_CAP
            outcome.rule_ids.append(RULE_TRANSACTION_CAP)
            outcome.messages.append(cap_problem)
            return outcome

        seasonal_problem = self.check_seasonal_allowance(remaining, sale.quantity)
        allowed = sale.quantity
        if seasonal_problem:
            outcome.rule_ids.append(RULE_SEASONAL_CAP)
            outcome.messages.append(seasonal_problem)
            allowed = min(sale.quantity, remaining)
        if allowed <= 0:
            outcome.blocking_rule = RULE_SEASONAL_CAP
            outcome.allowed_quantity = Decimal("0")
            return outcome

        outcome.allowed_quantity = qty(allowed)
        return outcome
