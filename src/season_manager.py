"""Season management for Kharif and Rabi windows (BR-06)."""

from datetime import date, datetime
from typing import Union


def _parse_date(value: Union[date, datetime, str]) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
            try:
                return datetime.strptime(value.strip(), fmt).date()
            except ValueError:
                continue
    raise ValueError(f"Unsupported date format: {value!r}")


def get_season(sale_date: Union[date, datetime, str]) -> dict:
    """Return the agricultural season for a given sale date.

    Kharif: 1 April – 30 September.
    Rabi:   1 October – 31 March.
    """
    d = _parse_date(sale_date)
    if 4 <= d.month <= 9:
        season = "Kharif"
        season_year = f"{d.year}-Kharif"
    else:
        season = "Rabi"
        start_year = d.year if d.month >= 10 else d.year - 1
        season_year = f"{start_year}-{start_year + 1}-Rabi"

    return {
        "season": season,
        "season_year": season_year,
        "sale_date": d.isoformat(),
        "rule_id": "BR-06",
    }
