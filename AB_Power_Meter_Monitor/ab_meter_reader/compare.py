#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
"""Web rows vs. CSP rows: the shadow-mode and map-verification comparison.

===============================================================================
 Title          : AB Meter Reader - row comparison
 Filename       : ab_meter_reader/compare.py
 Version        : 0.0.1 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Created        : 2026-12-04
 Modified       : 2026-12-04
 Language       : Python 3.7 - 3.12 (standard library only)
 Licence        : GPL-3.0-or-later
===============================================================================

A web value is printed text ("53.012157", "120", "12/30/2022").  A CSP value
matches when it is the same text, or the same number within the web's last
printed digit (half a unit of the 6th decimal for %f, 0.5 for integers) or
within ``live_rel`` for live readings that moved between the two reads.

verdicts:  same      identical within print resolution
           live      differs by less than live_rel (value moved between reads)
           DIFFERENT outside both - wrong map entry, wrong codec, or a firmware quirk
           missing   row on one side only

REVISION HISTORY
----------------
0.0.1  2026-12-04  First version.
===============================================================================
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

__version__ = "0.0.1"


def _resolution(text: str) -> float:
    """Half a unit of the last printed digit of a number's web text."""
    if "." in text:
        return 0.5 * 10.0 ** -(len(text.split(".", 1)[1]))
    return 0.5


def compare_rows(web: Sequence[Tuple[str, str, str]], csp: Sequence[Tuple[str, str, Any]],
                 live_rel: float = 0.02) -> List[Dict[str, Any]]:
    """Row-by-row verdicts.  ``web`` holds the RAW cell text; ``csp`` the CSP values."""
    by_index = {r[0]: r for r in csp}
    out: List[Dict[str, Any]] = []
    seen = set()
    for index, name, text in web:
        row: Dict[str, Any] = {"index": index, "name": name, "web": text}
        c = by_index.get(index)
        seen.add(index)
        if c is None:
            row.update(csp=None, verdict="missing")
            out.append(row)
            continue
        row["csp"] = c[2]
        row["name_ok"] = (c[1] == name)
        try:
            w = float(text)
            v = float(c[2])
        except (TypeError, ValueError):
            row["verdict"] = "same" if str(c[2]) == text else "DIFFERENT"
            out.append(row)
            continue
        diff = abs(w - v)
        row["diff"] = diff
        if diff <= _resolution(text) * 1.0001 or (math.isfinite(w) and diff <= 1e-6 * abs(w)):
            row["verdict"] = "same"
        elif diff <= live_rel * max(abs(w), abs(v)):
            row["verdict"] = "live"
        else:
            row["verdict"] = "DIFFERENT"
        out.append(row)
    for c in csp:
        if c[0] not in seen:
            out.append({"index": c[0], "name": c[1], "web": None, "csp": c[2], "verdict": "missing"})
    return out


def summary(rows: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    """Count of each verdict."""
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    return counts
