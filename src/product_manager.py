"""Product management: load fertiliser products from CSV."""

import csv
from decimal import Decimal
from pathlib import Path
from typing import Dict, Union


def load_products(path: Union[str, Path]) -> Dict[str, dict]:
    """Load product CSV into a dictionary keyed by product_id.

    Supports N, P, K, S percentages, bag_size (kg), mrp, manufacturer_id,
    product_type (e.g. 'Urea', 'DAP', 'MOP', 'NPK'), and fixed_subsidy_per_tonne.
    """
    products: Dict[str, dict] = {}
    with open(path, mode="r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            pid = (row.get("product_id") or row.get("id") or "").strip()
            if not pid:
                continue
            products[pid] = {
                "product_id": pid,
                "name": (row.get("name") or row.get("product_name") or pid).strip(),
                "product_type": (row.get("product_type") or row.get("type") or "").strip(),
                "manufacturer_id": (row.get("manufacturer_id") or "").strip(),
                "bag_size_kg": Decimal(str(row.get("bag_size_kg") or row.get("bag_size") or "50")),
                "mrp": Decimal(str(row.get("mrp") or "0")),
                "n_pct": Decimal(str(row.get("n_pct") or row.get("N") or "0")),
                "p_pct": Decimal(str(row.get("p_pct") or row.get("P") or "0")),
                "k_pct": Decimal(str(row.get("k_pct") or row.get("K") or "0")),
                "s_pct": Decimal(str(row.get("s_pct") or row.get("S") or "0")),
                "fixed_subsidy_per_tonne": Decimal(
                    str(row.get("fixed_subsidy_per_tonne") or "0")
                ),
            }
    return products
