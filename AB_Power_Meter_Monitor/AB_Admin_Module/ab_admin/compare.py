#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Cross-checks: direct table reads vs. web pages, and element-base plausibility.

===============================================================================
 Title          : AB Power Meter Admin - compare and probe checks
 Filename       : ab_admin/compare.py
 Version        : 0.0.2 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-03
 Language       : Python 3.7 - 3.12 (standard library only; the web compare
                  imports the UNCHANGED ab_power_meter_monitor.py if found)
 Requires       : ab_admin.client; optionally ab_power_meter_monitor >= 1.6.5
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against both emulators
===============================================================================

DESCRIPTION
-----------
1. ELEMENT-BASE PLAUSIBILITY (no web needed).  F14 has fixed anchors:
       element 1  year             1998 ... 2097
       element 26 last-cycle freq  45 ... 65 Hz (50/60 Hz systems)
       element 27 phase rotation   0, 1 or 2
   Reading F14 with element_base 1 and 0 and scoring the anchors tells which
   numbering the card uses (schema_pm2 "ELEMENT NUMBERING").

2. WEB COMPARE.  The monitor's own parser (fetch_table_html / parse_html_table)
   reads the web page; parameter names are matched fuzzily to the schema
   names (difflib ratio on normalised names) and the values compared with a
   relative tolerance - live values move between the two reads, so a few
   per cent difference on measurements is normal.

REVISION HISTORY
----------------
0.0.1  2026-12-03  First internal draft.
0.0.2  2026-12-03  detect_element_base flags ties ('ambiguous'); load_monitor also
                   searches $AB_MONITOR_DIR, the parent folder and sibling monitors.
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import difflib
import importlib
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

from .client import MeterAdminClient, TableReading
from .schema_pm2 import WEB_PAGE_TO_TABLE, get_table

__version__ = "0.0.2"


# %% ===========================================================================
#    ELEMENT-BASE PLAUSIBILITY
# =============================================================================
def score_f14(raw: List[float]) -> Tuple[int, List[str]]:
    """Score 0...3 of how well a raw F14 read fits the documented anchors."""
    notes: List[str] = []
    score = 0
    year = raw[0] if raw else None
    if year is not None and 1998 <= year <= 2097:
        score += 1
        notes.append("el.1 year {0:g} OK".format(year))
    else:
        notes.append("el.1 = {0!r} is not a year".format(year))
    freq = raw[25] if len(raw) > 25 else None
    if freq is not None and 45.0 <= freq <= 65.0:
        score += 1
        notes.append("el.26 frequency {0:.3f} Hz OK".format(freq))
    else:
        notes.append("el.26 = {0!r} is not a mains frequency".format(freq))
    rot = raw[26] if len(raw) > 26 else None
    if rot is not None and float(rot).is_integer() and int(rot) in (0, 1, 2):
        score += 1
        notes.append("el.27 phase rotation {0:g} OK".format(rot))
    else:
        notes.append("el.27 = {0!r} is not 0/1/2".format(rot))
    return score, notes


def detect_element_base(client: MeterAdminClient) -> Dict[str, Any]:
    """Read F14 with element_base 1 and 0; report scores and the best base.

    The client's element_base is restored afterwards.  Read only.
    """
    original = client.element_base
    results: Dict[str, Any] = {}
    try:
        for base in (1, 0):
            client.element_base = base
            try:
                # Elements 1 ... 28 hold every anchor (1, 26, 27) and stay inside
                # the 29-element file under BOTH hypotheses (base 0 shifts by one).
                raw = client.read_raw("F14", first=1, count=28)
                score, notes = score_f14(raw)
                results[str(base)] = {"score": score, "notes": notes}
            except Exception as exc:                     # noqa: BLE001 - report, do not stop the probe
                results[str(base)] = {"score": -1, "notes": ["read failed: {0}".format(exc)]}
    finally:
        client.element_base = original
    best = max((1, 0), key=lambda b: results[str(b)]["score"])
    results["best"] = best if results[str(best)]["score"] >= 2 else None
    # 0.0.2: a tie is reported, not silently resolved.  Equal scores with
    # identical anchors under both bases mean the card most likely IGNORES the
    # element offset (seen on 10.16.130.51) - run "offsets" to confirm.
    results["ambiguous"] = results["1"]["score"] == results["0"]["score"]
    if results["ambiguous"]:
        results["note"] = ("tie between element base 1 and 0 - the card may ignore the PCCC element "
                           "offset; run 'ab_admin_cli.py --ip <ip> offsets' (read only)")
    return results


# %% ===========================================================================
#    NAME NORMALISATION AND MATCHING
# =============================================================================
_SYNONYMS = [(r"\bpos(itive)?\.?\s*seq(uence)?\.?", "positive sequence"),
             (r"\bneg(ative)?\.?\s*seq(uence)?\.?", "negative sequence"),
             (r"\b3[\s-]*phase\b", "3phase"), (r"\bavg\b", "average"), (r"\bto\b", "-"),
             (r"\bkw\s*hours?\b", "kw hour"), (r"\bkvar\s*hours?\b", "kvar hour")]


def normalise(name: str) -> str:
    """Lower-case, unify abbreviations, keep letters and digits only."""
    text = name.lower()
    for pattern, repl in _SYNONYMS:
        text = re.sub(pattern, repl, text)
    return re.sub(r"[^a-z0-9]+", "", text)


def match_names(web_names: List[str], admin_names: List[str], cutoff: float = 0.82) -> Dict[str, str]:
    """Greedy one-to-one fuzzy matching web name -> admin name."""
    pairs = []
    norm_admin = {n: normalise(n) for n in admin_names}
    for web in web_names:
        nw = normalise(web)
        for admin, na in norm_admin.items():
            ratio = difflib.SequenceMatcher(None, nw, na).ratio()
            if ratio >= cutoff:
                pairs.append((ratio, web, admin))
    pairs.sort(reverse=True)
    used_web, used_admin, out = set(), set(), {}
    for _ratio, web, admin in pairs:
        if web in used_web or admin in used_admin:
            continue
        out[web] = admin
        used_web.add(web)
        used_admin.add(admin)
    return out


# %% ===========================================================================
#    WEB COMPARE
# =============================================================================
def load_monitor(monitor_dir: Optional[str] = None) -> Any:
    """Import the (unchanged) ab_power_meter_monitor module.

    ``monitor_dir`` is added to sys.path first; default: the sibling folder
    $AB_MONITOR_DIR, the parent folder (repo layout), sibling
    AB_Power_Meter_Monitor_* folders (newest first), then the normal path.
    """
    candidates = [monitor_dir] if monitor_dir else []
    if os.environ.get("AB_MONITOR_DIR"):
        candidates.append(os.environ["AB_MONITOR_DIR"])
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # .../AB_Admin_Module
    parent = os.path.dirname(here)
    # 0.0.2: repo layout (AB_Power_Meter_Monitor_1.7.x/AB_Admin_Module) -> the parent
    # folder itself; local layout -> a sibling monitor folder (newest version first).
    candidates.append(parent)
    try:
        siblings = sorted((d for d in os.listdir(parent) if d.startswith("AB_Power_Meter_Monitor_")), reverse=True)
    except OSError:
        siblings = []
    candidates.extend(os.path.join(parent, d) for d in siblings)
    for folder in candidates:
        if folder and os.path.isfile(os.path.join(folder, "ab_power_meter_monitor.py")) and folder not in sys.path:
            sys.path.insert(0, folder)
    return importlib.import_module("ab_power_meter_monitor")


def web_table(abm: Any, ip: str, page: int, timeout: float = 10.0) -> Dict[str, Any]:
    """{parameter name: value} of one web page, via the monitor's own parser."""
    html = abm.fetch_table_html(ip, page, timeout=timeout, retries=1)
    parsed = abm.parse_html_table(html, abm.TABLE_NAMES[page], ip, page)
    out: Dict[str, Any] = {}
    for key, name in parsed.items():
        if key.startswith("#") and not key.endswith(("_value", "_unit")):
            out[str(name)] = parsed.get(key + "_value")
    return out


def compare_reading(web: Dict[str, Any], reading: TableReading, rel_tol: float = 0.05) -> List[Dict[str, Any]]:
    """Rows {web_name, admin_name, web, admin, rel_diff, verdict} for matched names."""
    admin_by_name = {v.field.name: v for v in reading.values.values()}
    mapping = match_names(list(web), list(admin_by_name))
    rows: List[Dict[str, Any]] = []
    for web_name, admin_name in mapping.items():
        w = web[web_name]
        a = admin_by_name[admin_name].value
        row: Dict[str, Any] = {"web_name": web_name, "admin_name": admin_name, "web": w, "admin": a,
                               "rel_diff": None, "verdict": "text"}
        if isinstance(w, (int, float)) and isinstance(a, (int, float)):
            scale = max(abs(w), abs(a))
            rel = 0.0 if scale == 0 else abs(w - a) / scale
            row["rel_diff"] = rel
            row["verdict"] = "match" if rel <= rel_tol else "DIFFERENT"
        rows.append(row)
    return rows


def compare_with_web(client: MeterAdminClient, pages: Optional[List[int]] = None, monitor_dir: Optional[str] = None,
                     rel_tol: float = 0.05) -> Dict[int, Dict[str, Any]]:
    """Compare web pages with the matching data tables (read only).

    Returns {page: {"table": key, "rows": [...], "unmatched_web": [...], "error": str?}}.
    """
    abm = load_monitor(monitor_dir)
    out: Dict[int, Dict[str, Any]] = {}
    for page in pages if pages is not None else [2, 3, 4, 5]:
        key = WEB_PAGE_TO_TABLE.get(page)
        entry: Dict[str, Any] = {"table": key, "rows": [], "unmatched_web": []}
        try:
            web = web_table(abm, client.ip, page)
            reading = client.read_table(get_table(key)) if key else None
            if reading is not None:
                entry["rows"] = compare_reading(web, reading, rel_tol)
                matched = {r["web_name"] for r in entry["rows"]}
                entry["unmatched_web"] = [n for n in web if n not in matched]
        except Exception as exc:                          # noqa: BLE001 - report per page
            entry["error"] = "{0}: {1}".format(type(exc).__name__, exc)
        out[page] = entry
    return out


# %% ===========================================================================
#    SELF TEST (Spyder: run this cell; offline)
# =============================================================================
if __name__ == "__main__":
    print(match_names(["Pos. Seq. Voltage", "3 Phase Average Current", "L1-L2 Voltage"],
                      ["Positive Sequence Voltage", "3-Phase Average Current", "L1 to L2 Voltage"]))
    print(score_f14([2026.0] + [0.0] * 24 + [60.01, 1.0, 0.0, 0.0]))
    print("compare.py", __version__, "self-test done")
