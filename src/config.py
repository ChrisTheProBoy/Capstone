"""Shared settings for the PS-200 Inventory & Reconciliation Engine.

Values can be overridden with environment variables so the claims module
and the deployment can set the subsidy rate without code changes.
"""

from __future__ import annotations

import os
from decimal import Decimal

# BR-07: stock gate
BR_STOCK_GATE = "BR-07"
# BR-08: reconciliation and recovery
BR_RECONCILIATION = "BR-08"

# 0.5% of monthly throughput is tolerated. Exactly 0.5% is tolerated.
TOLERANCE_RATE = Decimal("0.005")

# Subsidy recoverable per excess bag. The claims engine may pass its own
# rate to reconcile_stock(); this default keeps the module standalone.
DEFAULT_SUBSIDY_PER_BAG = Decimal(os.environ.get("SUBSIDY_PER_BAG", "450"))

# Receipt modes accepted from manufacturers.
DISPATCH_MODES = ("rake", "truck")

# Transfer states.
TRANSFER_COMPLETED = "completed"
TRANSFER_IN_TRANSIT = "in_transit"
TRANSFER_RECEIVED = "received"
TRANSFER_REJECTED = "rejected"
