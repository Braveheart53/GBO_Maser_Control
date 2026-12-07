#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Per-meter settings shared by the CLI, the GUI and the scheduled clock sync.

===============================================================================
 Title          : AB Power Meter Admin - meter registry
 Filename       : ab_admin/registry.py
 Version        : 0.4.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Created        : 2026-12-07
 Modified       : 2026-12-07
 Language       : Python 3.7 - 3.13 (standard library only)
 Licence        : GPL-3.0-or-later
 Status         : Internal draft
===============================================================================

DESCRIPTION
-----------
``<state dir>/meters.json`` already holds the inventory rows (diag.merge_registry).
This module adds the per-meter SETTINGS the tools need, under
``meters[ip]["settings"]``:

    element_base           0 / 1, measured by MeterAdminClient.detect_element_base()
    element_base_checked   local time of that measurement
    clock_sync             False -> clocksync never writes this meter (2026-12-06: .54)
    clock_trim_s           added to the time written by set_time (measured residual)
    name                   display name (default: SITE_METERS)

The 1403-NENET cards on site (FRN 202) number data-table elements from 1:
PCCC offset p returns manual element p, offset 0 is clamped to element 1
(offsets test 2026-12-04 on .51 and .54).  So element_base 0 is correct, and
whole-table reads from offset 0 happen to work under either setting, while
partial reads and the N30 write-status read were one element off with base 1.

No password is ever stored here.

REVISION HISTORY
----------------
0.4.0  2026-12-07  First version.
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import json
import os
import threading
from typing import Any, Dict, Optional

from . import safety

__version__ = "0.4.0"

#: Names of the five site meters (same list as the monitor's IP_LIST).
SITE_METERS: Dict[str, str] = {"10.16.130.50": "East Feeder and 40ft", "10.16.130.51": "GBT",
                               "10.16.130.52": "20m and 85-1 and Interferometer", "10.16.130.53": "140ft",
                               "10.16.130.54": "Main Site Feeder"}
#: Element base of the site 1403-NENET cards (see DESCRIPTION).
DEFAULT_ELEMENT_BASE = 0

_LOCK = threading.Lock()


def path() -> str:
    """Location of meters.json."""
    return os.path.join(safety.state_dir(), "meters.json")


def load() -> Dict[str, Any]:
    """Whole registry ({'meters': {...}}); empty if missing or unreadable."""
    try:
        with open(path(), "r", encoding="utf-8") as fh:
            reg = json.load(fh)
        if isinstance(reg, dict) and isinstance(reg.get("meters"), dict):
            return reg
    except (OSError, ValueError):
        pass
    return {"meters": {}}


def settings(ip: str) -> Dict[str, Any]:
    """Settings of one meter (empty dict if none)."""
    return dict(load()["meters"].get(ip, {}).get("settings", {}))


def get(ip: str, key: str, default: Any = None) -> Any:
    """One setting of one meter."""
    return settings(ip).get(key, default)


def update(ip: str, **values: Any) -> Dict[str, Any]:
    """Merge settings of one meter (atomic replace of meters.json); returns them."""
    for k in values:
        if "password" in k.lower():
            raise ValueError("passwords are never stored")
    with _LOCK:
        reg = load()
        entry = reg["meters"].setdefault(ip, {})
        entry.setdefault("settings", {}).update(values)
        os.makedirs(os.path.dirname(path()), exist_ok=True)
        tmp = path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(reg, fh, indent=2, default=str)
        os.replace(tmp, path())
        return dict(entry["settings"])


def name(ip: str) -> str:
    """Display name: registry setting, else SITE_METERS, else ''."""
    return str(get(ip, "name") or SITE_METERS.get(ip, ""))


def label(ip: str) -> str:
    """'10.16.130.51 GBT' style label."""
    n = name(ip)
    return "{0} {1}".format(ip, n).strip()


def element_base(ip: str, fallback: Optional[int] = None) -> int:
    """Measured element base of ``ip``, else ``fallback``, else DEFAULT_ELEMENT_BASE."""
    value = get(ip, "element_base")
    if value in (0, 1):
        return int(value)
    return DEFAULT_ELEMENT_BASE if fallback is None else int(fallback)


def clock_sync_allowed(ip: str) -> bool:
    """False when the operator excluded this meter from clock setting."""
    return bool(get(ip, "clock_sync", True))


def clock_trim_s(ip: str) -> float:
    """Seconds added to the time written by set_time (0 if not calibrated)."""
    try:
        return float(get(ip, "clock_trim_s", 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def short_name(ip: str) -> str:
    """Name usable inside a dataset name: 'Main_Site_Feeder', or the last IP octet."""
    import re
    text = re.sub(r"[^A-Za-z0-9]+", "_", name(ip)).strip("_")
    return text or "m" + str(ip).split(".")[-1]
