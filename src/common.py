"""Shared utilities, data models and CSV loading for the PS-200 engine.

Module 3 integration layer. All money and quantity maths use Decimal with
ROUND_HALF_UP. No float arithmetic is used anywhere in the pipeline.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Constants and rounding helpers
# ---------------------------------------------------------------------------

PAISE = Decimal("0.01")
ONE_BAG = Decimal("0.001")
ONE_RUPEE = Decimal("1")

RULE_MRP = "BR-01"
RULE_AUTH = "BR-02"
RULE_TRANSACTION_CAP = "BR-03"
RULE_SEASONAL_CAP = "BR-04"
RULE_INVENTORY = "BR-05"
RULE_SEASON = "BR-06"
RULE_SUBSIDY = "BR-07"
RULE_REGISTRATION = "BR-08"
RULE_DIVERSION = "BR-09"
RULE_CLAIMS = "BR-10"
RULE_DATA_INVALID = "DATA-INVALID"
RULE_DATA_DUPLICATE = "DATA-DUPLICATE"

STATUS_ACCEPTED = "ACCEPTED"
STATUS_PARTIAL = "PARTIAL"
STATUS_REJECTED = "REJECTED"

DEFAULT_CONFIG: Dict[str, Any] = {
    "policy_year": "2026-27",
    "per_transaction_cap_bags": "20",
    "seasonal_allowance_bags": "100",
    "allowed_authentication_types": ["AADHAAR", "BIOMETRIC", "OTP"],
    "seasons": [
        {"name": "KHARIF", "start_month": 6, "end_month": 10},
        {"name": "RABI", "start_month": 11, "end_month": 3},
        {"name": "ZAID", "start_month": 4, "end_month": 5},
    ],
    "diversion": {
        "single_day_bag_limit": "25",
        "concentration_share_limit": "0.50",
        "concentration_top_n": 20,
        "concentration_min_buyers": 21,
        "sales_per_hour_limit": 10,
        "flags_for_suspension": 2,
    },
    "claims": {
        "initial_payment_share": "0.95",
        "holdback_share": "0.05",
        "week_starts_on": "MONDAY",
    },
}


class DataError(Exception):
    """A fatal input problem: missing file, unreadable header, bad config."""


class RecordError(Exception):
    """A single record is malformed. The pipeline rejects it, it does not stop."""


def to_decimal(value: Any, field_name: str = "value") -> Decimal:
    """Parse a decimal from CSV text. Rejects blanks and junk."""
    if isinstance(value, Decimal):
        return value
    if value is None:
        raise RecordError(f"{field_name}: missing")
    text = str(value).strip().replace(",", "").replace("\u20b9", "").replace("Rs.", "")
    if text == "":
        raise RecordError(f"{field_name}: missing")
    try:
        number = Decimal(text)
    except InvalidOperation as exc:
        raise RecordError(f"{field_name}: '{value}' is not a number") from exc
    if not number.is_finite():
        raise RecordError(f"{field_name}: '{value}' is not a finite number")
    return number


def money(value: Decimal) -> Decimal:
    """Round an amount to paise (0.01) with ROUND_HALF_UP."""
    return Decimal(value).quantize(PAISE, rounding=ROUND_HALF_UP)


def rupees(value: Decimal) -> Decimal:
    """Round an amount to whole rupees with ROUND_HALF_UP."""
    return Decimal(value).quantize(ONE_RUPEE, rounding=ROUND_HALF_UP)


def qty(value: Decimal) -> Decimal:
    """Round a bag quantity to three decimals with ROUND_HALF_UP."""
    return Decimal(value).quantize(ONE_BAG, rounding=ROUND_HALF_UP)


def fmt_money(value: Decimal) -> str:
    return f"{money(value):.2f}"


def fmt_rupees(value: Decimal) -> str:
    return f"{rupees(value):.2f}"


def fmt_qty(value: Decimal) -> str:
    return f"{qty(value):.3f}"


DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y")
TIME_FORMATS = ("%H:%M:%S", "%H:%M", "%H:%M:%S.%f", "%I:%M %p")


def parse_date(value: Any, field_name: str = "sale_date") -> date:
    text = "" if value is None else str(value).strip()
    if not text:
        raise RecordError(f"{field_name}: missing")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise RecordError(f"{field_name}: '{text}' is not a valid date (expected YYYY-MM-DD)")


def parse_time(value: Any, field_name: str = "sale_time") -> time:
    text = "" if value is None else str(value).strip()
    if not text:
        raise RecordError(f"{field_name}: missing")
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    raise RecordError(f"{field_name}: '{text}' is not a valid time (expected HH:MM:SS)")


def parse_status(value: Any) -> str:
    return ("" if value is None else str(value)).strip().upper()


def load_config(path: Optional[Path]) -> Dict[str, Any]:
    """Load a JSON config and merge it over DEFAULT_CONFIG (one level deep)."""
    config: Dict[str, Any] = json.loads(json.dumps(DEFAULT_CONFIG))
    if path is None:
        return config
    path = Path(path)
    if not path.exists():
        raise DataError(f"Config file not found: {path}")
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            user_config = json.load(handle)
    except json.JSONDecodeError as exc:
        raise DataError(f"Config file {path} is not valid JSON: {exc}") from exc
    if not isinstance(user_config, dict):
        raise DataError(f"Config file {path} must contain a JSON object")
    for key, value in user_config.items():
        if isinstance(value, dict) and isinstance(config.get(key), dict):
            config[key].update(value)
        else:
            config[key] = value
    return config


# ---------------------------------------------------------------------------
# CSV helper
# ---------------------------------------------------------------------------


def read_csv(
    path: Path,
    required_columns: Sequence[str],
    table_name: str,
    optional_columns: Sequence[str] = (),
) -> List[Dict[str, str]]:
    """Read a CSV, check the header and return rows with normalised keys.

    Raises DataError with an actionable message when the file is missing or a
    required column is absent. Blank rows are skipped.
    """
    path = Path(path)
    if not path.exists():
        expected = ", ".join(required_columns)
        raise DataError(
            f"Missing input file '{path}' ({table_name}). Expected columns: {expected}"
        )
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise DataError(f"Input file '{path}' ({table_name}) has no header row.")
            normalised = {}
            for name in reader.fieldnames:
                if name is None:
                    continue
                normalised[name] = name.strip().lower()
            available = set(normalised.values())
            missing = [c for c in required_columns if c not in available]
            if missing:
                raise DataError(
                    f"Input file '{path}' ({table_name}) is missing column(s): "
                    f"{', '.join(missing)}. Found: {', '.join(sorted(available)) or '(none)'}"
                )
            rows: List[Dict[str, str]] = []
            for line_no, raw in enumerate(reader, start=2):
                if raw is None:
                    continue
                record: Dict[str, str] = {}
                for name, value in raw.items():
                    if name is None:
                        continue
                    record[normalised[name]] = "" if value is None else str(value).strip()
                if not any(record.values()):
                    continue  # blank line
                record["__line__"] = str(line_no)
                rows.append(record)
            return rows
    except OSError as exc:
        raise DataError(f"Cannot read input file '{path}' ({table_name}): {exc}") from exc


# ---------------------------------------------------------------------------
# Domain models
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Farmer:
    farmer_id: str
    name: str
    district: str
    state: str
    status: str
    seasonal_allowance: Optional[Decimal] = None


@dataclass(frozen=True)
class Dealer:
    dealer_id: str
    name: str
    district: str
    state: str
    status: str


@dataclass(frozen=True)
class Manufacturer:
    manufacturer_id: str
    name: str
    status: str


@dataclass(frozen=True)
class Product:
    product_id: str
    name: str
    manufacturer_id: str
    mrp: Decimal
    subsidy_per_bag: Decimal
    unit: str = "BAG"


@dataclass(frozen=True)
class PosDevice:
    pos_device_id: str
    dealer_id: str
    location: str = ""


@dataclass(frozen=True)
class PosSale:
    transaction_id: str
    dealer_id: str
    farmer_id: str
    product_id: str
    manufacturer_id: str
    pos_device_id: str
    sale_date: date
    sale_time: time
    quantity: Decimal
    selling_price: Decimal
    authentication_type: str
    authentication_status: str
    source_line: int = 0
    raw: Mapping[str, str] = field(default_factory=dict)

    @property
    def hour_key(self) -> str:
        return f"{self.sale_date.isoformat()}T{self.sale_time.hour:02d}"

    def sort_key(self) -> Tuple[date, time, str]:
        return (self.sale_date, self.sale_time, self.transaction_id)


@dataclass
class SaleDecision:
    decision_id: str
    transaction_id: str
    dealer_id: str
    farmer_id: str
    product_id: str
    manufacturer_id: str
    pos_device_id: str
    sale_date: str
    sale_time: str
    season: str
    requested_quantity: Decimal
    accepted_quantity: Decimal
    rejected_quantity: Decimal
    subsidy_quantity: Decimal
    selling_price: Decimal
    mrp: Decimal
    subsidy_per_bag: Decimal
    status: str
    rule_ids: List[str] = field(default_factory=list)
    reason: str = ""
    source_line: int = 0
    primary_rule_id: str = ""

    @property
    def subsidy_amount(self) -> Decimal:
        """Subsidy for this sale, rounded to paise (per-bag rate * bags)."""
        return money(self.subsidy_per_bag * self.subsidy_quantity)

    @property
    def month_key(self) -> str:
        return self.sale_date[:7]

    def to_row(self) -> Dict[str, str]:
        return {
            "decision_id": self.decision_id,
            "transaction_id": self.transaction_id,
            "dealer_id": self.dealer_id,
            "farmer_id": self.farmer_id,
            "product_id": self.product_id,
            "manufacturer_id": self.manufacturer_id,
            "pos_device_id": self.pos_device_id,
            "sale_date": self.sale_date,
            "sale_time": self.sale_time,
            "season": self.season,
            "requested_quantity": fmt_qty(self.requested_quantity),
            "accepted_quantity": fmt_qty(self.accepted_quantity),
            "rejected_quantity": fmt_qty(self.rejected_quantity),
            "subsidy_quantity": fmt_qty(self.subsidy_quantity),
            "selling_price": fmt_money(self.selling_price),
            "mrp": fmt_money(self.mrp),
            "subsidy_per_bag": fmt_money(self.subsidy_per_bag),
            "subsidy_amount": fmt_money(self.subsidy_amount),
            "status": self.status,
            "rule_ids": ";".join(self.rule_ids),
            "reason": self.reason,
        }


SALE_DECISION_COLUMNS = [
    "decision_id",
    "transaction_id",
    "dealer_id",
    "farmer_id",
    "product_id",
    "manufacturer_id",
    "pos_device_id",
    "sale_date",
    "sale_time",
    "season",
    "requested_quantity",
    "accepted_quantity",
    "rejected_quantity",
    "subsidy_quantity",
    "selling_price",
    "mrp",
    "subsidy_per_bag",
    "subsidy_amount",
    "status",
    "rule_ids",
    "reason",
]
