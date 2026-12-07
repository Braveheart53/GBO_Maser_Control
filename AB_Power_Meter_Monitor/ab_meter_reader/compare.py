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
           truncated web shows a fraction, the table holds the whole number (energy
                     counters: the N16 words carry no fraction; |difference| < 1)
           known     a documented difference (map entry "known_diff"), e.g. Fiber Loop
                     Back: web 64, table -3 on both site cards (FRN 202)
           live      differs by less than live_rel (value moved between reads);
                     times (hh:mm:ss) within 2 s also count as live
           DIFFERENT outside both - wrong map entry, wrong codec, or a firmware quirk
           missing   row on one side only

REVISION HISTORY
----------------
0.0.1  2026-12-04  First version.
0.0.2  2026-12-07  'truncated' and 'known' verdicts, time rows within 2 s are 'live',
                   live_rel per page (real-time pages move by 10-30 % between the reads).
===============================================================================
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

__version__ = "0.0.2"

#: Pages whose values are real-time readings (they move between the web and table reads).
LIVE_PAGES_REL = {2: 0.35, 3: 0.35, 5: 0.35, 7: 0.35, 8: 0.35}


def _seconds(text: str) -> Any:
    """'14:25:19' -> seconds of the day, else None."""
    parts = str(text).strip().strip("'").split(":")
    if len(parts) != 3 or not all(p.strip().isdigit() for p in parts):
        return None
    h, m, sec = (int(p) for p in parts)
    return h * 3600 + m * 60 + sec


def _resolution(text: str) -> float:
    """Half a unit of the last printed digit of a number's web text."""
    if "." in text:
        return 0.5 * 10.0 ** -(len(text.split(".", 1)[1]))
    return 0.5


def compare_rows(web: Sequence[Tuple[str, str, str]], csp: Sequence[Tuple[str, str, Any]],
                 live_rel: float = 0.02, known: Any = None) -> List[Dict[str, Any]]:
    """Row-by-row verdicts.  ``web`` holds the RAW cell text; ``csp`` the CSP values.

    ``known`` = {index: note} of documented differences (map "known_diff").
    """
    known = known or {}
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
        if index in known:
            row["verdict"], row["note"] = "known", known[index]
            out.append(row)
            continue
        tw, tc = _seconds(text), _seconds(str(c[2]))
        if tw is not None and tc is not None:
            d = abs(tw - tc)
            d = min(d, 86400 - d)
            row["verdict"] = "same" if d == 0 else ("live" if d <= 2 else "DIFFERENT")
            out.append(row)
            continue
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
        elif float(v).is_integer() and diff < 1.0 and math.trunc(w) == v:
            row["verdict"] = "truncated"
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
