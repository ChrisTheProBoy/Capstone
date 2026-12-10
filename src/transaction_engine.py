"""POS transaction loading and orchestration (Module 3).

The engine reads POS sales, applies the business rules, checks stock, decides
the accepted quantity and records every decision with its rule IDs.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from .business_rules import BusinessRules, RuleOutcome
from .common import (
    RULE_DATA_DUPLICATE,
    RULE_DATA_INVALID,
    RULE_INVENTORY,
    RULE_SEASON,
    RULE_SEASONAL_CAP,
    RULE_SUBSIDY,
    SALE_DECISION_COLUMNS,
    STATUS_ACCEPTED,
    STATUS_PARTIAL,
    STATUS_REJECTED,
    DataError,
    Dealer,
    Farmer,
    Manufacturer,
    PosDevice,
    PosSale,
    Product,
    RecordError,
    SaleDecision,
    fmt_qty,
    money,
    parse_date,
    parse_status,
    parse_time,
    qty,
    read_csv,
    to_decimal,
)
from .inventory import Inventory

SALES_COLUMNS = [
    "transaction_id",
    "dealer_id",
    "farmer_id",
    "product_id",
    "manufacturer_id",
    "pos_device_id",
    "sale_date",
    "sale_time",
    "quantity",
    "selling_price",
    "authentication_type",
    "authentication_status",
]

FARMER_COLUMNS = ["farmer_id", "farmer_name", "district", "state", "status"]
DEALER_COLUMNS = ["dealer_id", "dealer_name", "district", "state", "status"]
PRODUCT_COLUMNS = ["product_id", "product_name", "manufacturer_id", "mrp", "subsidy_per_bag"]
MANUFACTURER_COLUMNS = ["manufacturer_id", "manufacturer_name"]
DEVICE_COLUMNS = ["pos_device_id", "dealer_id"]
INVENTORY_COLUMNS = ["dealer_id", "product_id", "opening_stock_bags"]
RECONCILIATION_COLUMNS = ["dealer_id", "product_id", "physical_count_bags"]


@dataclass
class InputBundle:
    """All input data, already parsed and indexed."""

    farmers: Dict[str, Farmer] = field(default_factory=dict)
    dealers: Dict[str, Dealer] = field(default_factory=dict)
    products: Dict[str, Product] = field(default_factory=dict)
    manufacturers: Dict[str, Manufacturer] = field(default_factory=dict)
    devices: Dict[str, PosDevice] = field(default_factory=dict)
    sales: List[PosSale] = field(default_factory=list)
    invalid_sales: List[Tuple[Mapping[str, str], str]] = field(default_factory=list)
    inventory_rows: List[Mapping[str, str]] = field(default_factory=list)
    physical_rows: List[Mapping[str, str]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    files_loaded: List[str] = field(default_factory=list)

    @classmethod
    def load(cls, data_dir: Path) -> "InputBundle":
        data_dir = Path(data_dir)
        if not data_dir.exists():
            raise DataError(f"Data directory not found: {data_dir}")
        if not data_dir.is_dir():
            raise DataError(f"Data path is not a directory: {data_dir}")

        bundle = cls()
        bundle._load_farmers(data_dir)
        bundle._load_dealers(data_dir)
        bundle._load_products(data_dir)
        bundle._load_manufacturers(data_dir)
        bundle._load_devices(data_dir)
        bundle._load_inventory(data_dir)
        bundle._load_reconciliation(data_dir)
        bundle._load_sales(data_dir)
        return bundle

    # -- masters ----------------------------------------------------------
    def _load_farmers(self, data_dir: Path) -> None:
        rows = read_csv(data_dir / "farmers.csv", FARMER_COLUMNS, "farmers")
        for row in rows:
            farmer_id = row["farmer_id"]
            if not farmer_id:
                self.warnings.append(f"farmers.csv line {row['__line__']}: blank farmer_id skipped")
                continue
            allowance = None
            raw_allowance = row.get("seasonal_allowance_bags", "")
            if raw_allowance:
                try:
                    allowance = qty(to_decimal(raw_allowance, "seasonal_allowance_bags"))
                except RecordError as exc:
                    self.warnings.append(f"farmers.csv line {row['__line__']}: {exc}; using policy default")
            self.farmers[farmer_id] = Farmer(
                farmer_id=farmer_id,
                name=row.get("farmer_name", ""),
                district=row.get("district", ""),
                state=row.get("state", ""),
                status=parse_status(row.get("status", "")) or "ACTIVE",
                seasonal_allowance=allowance,
            )
        self.files_loaded.append("farmers.csv")

    def _load_dealers(self, data_dir: Path) -> None:
        rows = read_csv(data_dir / "dealers.csv", DEALER_COLUMNS, "dealers")
        for row in rows:
            dealer_id = row["dealer_id"]
            if not dealer_id:
                self.warnings.append(f"dealers.csv line {row['__line__']}: blank dealer_id skipped")
                continue
            self.dealers[dealer_id] = Dealer(
                dealer_id=dealer_id,
                name=row.get("dealer_name", ""),
                district=row.get("district", ""),
                state=row.get("state", ""),
                status=parse_status(row.get("status", "")) or "ACTIVE",
            )
        self.files_loaded.append("dealers.csv")

    def _load_products(self, data_dir: Path) -> None:
        rows = read_csv(data_dir / "products.csv", PRODUCT_COLUMNS, "products")
        for row in rows:
            product_id = row["product_id"]
            if not product_id:
                self.warnings.append(f"products.csv line {row['__line__']}: blank product_id skipped")
                continue
            try:
                mrp = money(to_decimal(row["mrp"], "mrp"))
                subsidy = money(to_decimal(row["subsidy_per_bag"], "subsidy_per_bag"))
            except RecordError as exc:
                raise DataError(f"products.csv line {row['__line__']}: {exc}") from exc
            self.products[product_id] = Product(
                product_id=product_id,
                name=row.get("product_name", ""),
                manufacturer_id=row.get("manufacturer_id", ""),
                mrp=mrp,
                subsidy_per_bag=subsidy,
                unit=row.get("unit", "BAG") or "BAG",
            )
        self.files_loaded.append("products.csv")

    def _load_manufacturers(self, data_dir: Path) -> None:
        path = data_dir / "manufacturers.csv"
        if not path.exists():
            self.warnings.append(
                "manufacturers.csv not found; manufacturer names default to their IDs"
            )
            return
        rows = read_csv(path, MANUFACTURER_COLUMNS, "manufacturers")
        for row in rows:
            manufacturer_id = row["manufacturer_id"]
            if not manufacturer_id:
                continue
            self.manufacturers[manufacturer_id] = Manufacturer(
                manufacturer_id=manufacturer_id,
                name=row.get("manufacturer_name", "") or manufacturer_id,
                status=parse_status(row.get("status", "")) or "ACTIVE",
            )
        self.files_loaded.append("manufacturers.csv")

    def _load_devices(self, data_dir: Path) -> None:
        path = data_dir / "pos_devices.csv"
        if not path.exists():
            self.warnings.append(
                "pos_devices.csv not found; POS devices are taken from the sales file"
            )
            return
        rows = read_csv(path, DEVICE_COLUMNS, "pos_devices")
        for row in rows:
            device_id = row["pos_device_id"]
            if not device_id:
                continue
            self.devices[device_id] = PosDevice(
                pos_device_id=device_id,
                dealer_id=row.get("dealer_id", ""),
                location=row.get("location", ""),
            )
        self.files_loaded.append("pos_devices.csv")

    def _load_inventory(self, data_dir: Path) -> None:
        path = data_dir / "inventory.csv"
        if not path.exists():
            self.warnings.append(
                "inventory.csv not found; every dealer/product starts with zero stock"
            )
            return
        self.inventory_rows = read_csv(path, INVENTORY_COLUMNS, "inventory")
        self.files_loaded.append("inventory.csv")

    def _load_reconciliation(self, data_dir: Path) -> None:
        path = data_dir / "stock_reconciliation.csv"
        if not path.exists():
            self.warnings.append(
                "stock_reconciliation.csv not found; physical stock reconciliation skipped"
            )
            return
        self.physical_rows = read_csv(path, RECONCILIATION_COLUMNS, "stock_reconciliation")
        self.files_loaded.append("stock_reconciliation.csv")

    # -- sales ------------------------------------------------------------
    def _load_sales(self, data_dir: Path) -> None:
        rows = read_csv(data_dir / "pos_sales.csv", SALES_COLUMNS, "pos_sales")
        seen: Dict[str, int] = {}
        for row in rows:
            line = row.get("__line__", "?")
            transaction_id = row.get("transaction_id", "").strip()
            if not transaction_id:
                self.invalid_sales.append((row, "transaction_id is blank"))
                continue
            if transaction_id in seen:
                self.invalid_sales.append(
                    (row, f"duplicate transaction_id (first seen on line {seen[transaction_id]})")
                )
                continue
            try:
                sale = self._parse_sale(row)
            except RecordError as exc:
                self.invalid_sales.append((row, str(exc)))
                continue
            seen[transaction_id] = int(line) if str(line).isdigit() else 0
            self.sales.append(sale)
        self.sales.sort(key=lambda s: s.sort_key())
        self.files_loaded.append("pos_sales.csv")

    def _parse_sale(self, row: Mapping[str, str]) -> PosSale:
        sale_date = parse_date(row.get("sale_date"), "sale_date")
        sale_time = parse_time(row.get("sale_time"), "sale_time")
        quantity = qty(to_decimal(row.get("quantity"), "quantity"))
        if quantity <= 0:
            raise RecordError("quantity must be greater than zero")
        selling_price = money(to_decimal(row.get("selling_price"), "selling_price"))
        if selling_price < 0:
            raise RecordError("selling_price must not be negative")
        product_id = row.get("product_id", "").strip()
        product = self.products.get(product_id)
        manufacturer_id = row.get("manufacturer_id", "").strip()
        if product is not None:
            if not manufacturer_id:
                manufacturer_id = product.manufacturer_id
            elif manufacturer_id != product.manufacturer_id:
                raise RecordError(
                    f"manufacturer_id {manufacturer_id} does not match product master "
                    f"({product.manufacturer_id})"
                )
        return PosSale(
            transaction_id=row.get("transaction_id", "").strip(),
            dealer_id=row.get("dealer_id", "").strip(),
            farmer_id=row.get("farmer_id", "").strip(),
            product_id=product_id,
            manufacturer_id=manufacturer_id,
            pos_device_id=row.get("pos_device_id", "").strip(),
            sale_date=sale_date,
            sale_time=sale_time,
            quantity=quantity,
            selling_price=selling_price,
            authentication_type=row.get("authentication_type", "").strip().upper(),
            authentication_status=row.get("authentication_status", "").strip().upper(),
            source_line=int(row.get("__line__", 0) or 0),
            raw=row,
        )


class TransactionEngine:
    """Processes POS sales in deterministic order and records decisions."""

    def __init__(self, rules: BusinessRules, inventory: Inventory, bundle: InputBundle):
        self.rules = rules
        self.inventory = inventory
        self.bundle = bundle
        self.decisions: List[SaleDecision] = []
        self.invalid_decisions: List[SaleDecision] = []
        self.seasonal_used: Dict[Tuple[str, str], Decimal] = defaultdict(lambda: Decimal("0"))
        self.stock_moves: List[Dict[str, str]] = []
        self._decision_counter = 0

    # -- helpers ----------------------------------------------------------
    def _next_decision_id(self) -> str:
        self._decision_counter += 1
        return f"DEC-{self._decision_counter:06d}"

    def remaining_allowance(self, farmer_id: str, season: str) -> Decimal:
        farmer = self.bundle.farmers.get(farmer_id)
        allowance = self.rules.seasonal_allowance(farmer)
        used = self.seasonal_used.get((farmer_id, season), Decimal("0"))
        return qty(max(Decimal("0"), allowance - used))

    def _base_decision(self, sale: PosSale, season: str, product: Optional[Product]) -> SaleDecision:
        return SaleDecision(
            decision_id=self._next_decision_id(),
            transaction_id=sale.transaction_id,
            dealer_id=sale.dealer_id,
            farmer_id=sale.farmer_id,
            product_id=sale.product_id,
            manufacturer_id=sale.manufacturer_id,
            pos_device_id=sale.pos_device_id,
            sale_date=sale.sale_date.isoformat(),
            sale_time=sale.sale_time.strftime("%H:%M:%S"),
            season=season,
            requested_quantity=sale.quantity,
            accepted_quantity=Decimal("0"),
            rejected_quantity=sale.quantity,
            subsidy_quantity=Decimal("0"),
            selling_price=sale.selling_price,
            mrp=product.mrp if product else Decimal("0"),
            subsidy_per_bag=product.subsidy_per_bag if product else Decimal("0"),
            status=STATUS_REJECTED,
            source_line=sale.source_line,
        )

    def _invalid_decision(self, row: Mapping[str, str], reason: str, rule_id: str) -> SaleDecision:
        """Build a rejected decision for a record that could not be parsed."""
        sale_date = row.get("sale_date", "")
        sale_time = row.get("sale_time", "")
        try:
            sale_date = parse_date(sale_date).isoformat()
        except RecordError:
            pass
        try:
            sale_time = parse_time(sale_time).strftime("%H:%M:%S")
        except RecordError:
            pass
        try:
            requested = qty(to_decimal(row.get("quantity", "0"), "quantity"))
        except RecordError:
            requested = Decimal("0")
        product = self.bundle.products.get(row.get("product_id", "").strip())
        return SaleDecision(
            decision_id=self._next_decision_id(),
            transaction_id=row.get("transaction_id", "").strip(),
            dealer_id=row.get("dealer_id", "").strip(),
            farmer_id=row.get("farmer_id", "").strip(),
            product_id=row.get("product_id", "").strip(),
            manufacturer_id=row.get("manufacturer_id", "").strip(),
            pos_device_id=row.get("pos_device_id", "").strip(),
            sale_date=str(sale_date),
            sale_time=str(sale_time),
            season="UNKNOWN",
            requested_quantity=requested,
            accepted_quantity=Decimal("0"),
            rejected_quantity=requested,
            subsidy_quantity=Decimal("0"),
            selling_price=Decimal("0"),
            mrp=product.mrp if product else Decimal("0"),
            subsidy_per_bag=product.subsidy_per_bag if product else Decimal("0"),
            status=STATUS_REJECTED,
            rule_ids=[rule_id],
            reason=reason,
            source_line=int(row.get("__line__", 0) or 0),
            primary_rule_id=rule_id,
        )

    # -- main loop --------------------------------------------------------
    def process_all(self) -> List[SaleDecision]:
        for row, reason in self.bundle.invalid_sales:
            rule_id = RULE_DATA_DUPLICATE if "duplicate" in reason else RULE_DATA_INVALID
            self.invalid_decisions.append(self._invalid_decision(row, reason, rule_id))
        for sale in self.bundle.sales:
            self.decisions.append(self.process_sale(sale))
        return self.decisions

    def process_sale(self, sale: PosSale) -> SaleDecision:
        dealer = self.bundle.dealers.get(sale.dealer_id)
        farmer = self.bundle.farmers.get(sale.farmer_id)
        product = self.bundle.products.get(sale.product_id)
        season = self.rules.season_for_date(sale.sale_date)
        decision = self._base_decision(sale, season, product)

        remaining = self.remaining_allowance(sale.farmer_id, season)
        context = {
            "sale": sale,
            "dealer": dealer,
            "farmer": farmer,
            "product": product,
            "season": season,
            "remaining_seasonal_allowance": remaining,
        }
        outcome: RuleOutcome = self.rules.evaluate(context)
        decision.rule_ids = list(dict.fromkeys(outcome.rule_ids))
        if outcome.messages:
            decision.reason = "; ".join(outcome.messages)

        if outcome.blocking_rule is not None or outcome.allowed_quantity <= 0:
            if not decision.reason:
                decision.reason = "no quantity allowed by business rules"
            decision.primary_rule_id = outcome.blocking_rule or (
                decision.rule_ids[0] if decision.rule_ids else ""
            )
            return decision

        # BR-05: stock can only reduce the allowed quantity.
        available = self.inventory.available(sale.dealer_id, sale.product_id)
        accepted = min(outcome.allowed_quantity, available)
        accepted = qty(accepted)
        if accepted < outcome.allowed_quantity:
            decision.rule_ids.append(RULE_INVENTORY)
            decision.reason = (
                f"stock shortage: available {fmt_qty(available)} bags, "
                f"allowed {fmt_qty(outcome.allowed_quantity)} bags"
            )
        if accepted <= 0:
            decision.reason = (
                f"insufficient stock: available {fmt_qty(available)} bags for "
                f"{sale.dealer_id}/{sale.product_id}"
            )
            decision.primary_rule_id = RULE_INVENTORY
            return decision

        # BR-05: deduct only the accepted physical quantity.
        if not self.inventory.deduct(sale.dealer_id, sale.product_id, accepted):
            decision.rule_ids.append(RULE_INVENTORY)
            decision.reason = "stock deduction failed; sale rejected"
            decision.primary_rule_id = RULE_INVENTORY
            return decision

        decision.accepted_quantity = accepted
        decision.rejected_quantity = qty(sale.quantity - accepted)
        decision.status = STATUS_ACCEPTED if accepted == sale.quantity else STATUS_PARTIAL
        if decision.status == STATUS_PARTIAL:
            decision.primary_rule_id = (
                RULE_SEASONAL_CAP if RULE_SEASONAL_CAP in decision.rule_ids else RULE_INVENTORY
            )

        # BR-07: subsidy only on accepted, authenticated quantity.
        if outcome.subsidy_eligible:
            decision.subsidy_quantity = accepted
            decision.rule_ids.append(RULE_SUBSIDY)
        else:
            decision.subsidy_quantity = Decimal("0")

        self.seasonal_used[(sale.farmer_id, season)] += accepted
        self.stock_moves.append(
            {
                "transaction_id": sale.transaction_id,
                "dealer_id": sale.dealer_id,
                "product_id": sale.product_id,
                "quantity": fmt_qty(accepted),
                "sale_date": sale.sale_date.isoformat(),
            }
        )
        decision.rule_ids = list(dict.fromkeys(decision.rule_ids))
        return decision

    # -- reporting helpers ------------------------------------------------
    def all_decisions(self) -> List[SaleDecision]:
        return self.decisions + self.invalid_decisions

    def accepted_decisions(self) -> List[SaleDecision]:
        return [d for d in self.decisions if d.accepted_quantity > 0]

    def rejected_rows(self) -> List[Dict[str, str]]:
        rows = []
        for decision in self.all_decisions():
            if decision.status == STATUS_ACCEPTED:
                continue
            rule_id = decision.primary_rule_id or (
                decision.rule_ids[-1] if decision.rule_ids else RULE_DATA_INVALID
            )
            rows.append(
                {
                    "transaction_id": decision.transaction_id,
                    "decision_id": decision.decision_id,
                    "dealer_id": decision.dealer_id,
                    "farmer_id": decision.farmer_id,
                    "product_id": decision.product_id,
                    "sale_date": decision.sale_date,
                    "sale_time": decision.sale_time,
                    "requested_quantity": fmt_qty(decision.requested_quantity),
                    "accepted_quantity": fmt_qty(decision.accepted_quantity),
                    "rejected_quantity": fmt_qty(decision.rejected_quantity),
                    "status": decision.status,
                    "rule_id": rule_id,
                    "reason": decision.reason,
                }
            )
        return rows
