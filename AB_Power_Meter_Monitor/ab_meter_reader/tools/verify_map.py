#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Verify csp_web_map.json on real meters: every web row vs. its CSP value (READ ONLY).

===============================================================================
 Title          : AB Meter Reader - map verification (read only)
 Filename       : ab_meter_reader/tools/verify_map.py
 Version        : 0.0.1 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Created        : 2026-12-04
 Modified       : 2026-12-04
 Language       : Python 3.7 - 3.12 (standard library only)
 Licence        : GPL-3.0-or-later
===============================================================================

For each meter and page: GET the web page, then immediately read the same
data table over CSP (read only), and compare row by row (compare.py).  Run
it 3 or more cycles: static rows must be "same" every time; live rows may
be "live".  A row that is DIFFERENT in every cycle has a wrong map entry.

    python -m ab_meter_reader.tools.verify_map --ips 10.16.130.51,10.16.130.54 --cycles 3 --out verify

Writes verify/verify_<time>.json and .csv (raw texts and full values) and
prints a per-page verdict count.  Nothing is written to any meter.

REVISION HISTORY
----------------
0.0.1  2026-12-04  First version.
===============================================================================
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import datetime
import html as html_lib
import json
import os
import re
import sys
import time
import urllib.request
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from ab_meter_reader.compare import LIVE_PAGES_REL, compare_rows, summary  # noqa: E402
from ab_meter_reader.source_csp import MeterReader  # noqa: E402

__version__ = "0.0.1"


def web_rows(ip: str, page: int, timeout: float = 8.0, template: str = "http://{ip}/{page}"
             ) -> List[Tuple[str, str, str]]:
    """(index, name, raw text) rows of one web page."""
    with urllib.request.urlopen(template.format(ip=ip, page=page), timeout=timeout) as resp:  # noqa: S310
        text = resp.read().decode("latin-1", errors="replace")
    rows = []
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", text):
        cells = [html_lib.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                 for c in re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", tr)]
        if len(cells) >= 3 and cells[0].isdigit():
            rows.append((cells[0], cells[1], cells[2]))
    return rows


def verify(ip: str, cycles: int, template: str, interval: float, map_path: str = None) -> Dict[str, Any]:
    """All pages of one meter, ``cycles`` times."""
    reader = MeterReader(ip, min_interval_s=interval, map_path=map_path)
    out: Dict[str, Any] = {"ip": ip, "cycles": []}
    try:
        for _ in range(cycles):
            reader.begin_poll()
            cyc: Dict[str, Any] = {}
            for page in reader.pages():
                try:
                    w = web_rows(ip, page, template=template)
                    c = reader.page_rows(page)
                    spec = reader.map["pages"][str(page)] if hasattr(reader, "map") else {"rows": []}
                    known = {e["index"]: e["known_diff"] for e in spec.get("rows", []) if e.get("known_diff")}
                    rows = compare_rows(w, c, LIVE_PAGES_REL.get(int(page), 0.02), known)
                    cyc[str(page)] = {"rows": rows, "summary": summary(rows)}
                except Exception as exc:                          # noqa: BLE001
                    cyc[str(page)] = {"error": "{0}: {1}".format(type(exc).__name__, exc)}
            out["cycles"].append(cyc)
            time.sleep(1.0)
    finally:
        reader.close()
    return out


def main(argv: List[str] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ips", required=True)
    ap.add_argument("--cycles", type=int, default=3)
    ap.add_argument("--out", default="verify")
    ap.add_argument("--interval", type=float, default=0.1, help="CSP request pacing, s")
    ap.add_argument("--url-template", default="http://{ip}/{page}")
    ap.add_argument("--map", default=None, help="map JSON (default: packaged csp_web_map.json)")
    args = ap.parse_args(argv)
    ips = [i.strip() for i in args.ips.split(",") if i.strip()]
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(ips)) as pool:
        results = list(pool.map(lambda ip: verify(ip, args.cycles, args.url_template, args.interval, args.map), ips))
    os.makedirs(args.out, exist_ok=True)
    stem = os.path.join(args.out, "verify_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    with open(stem + ".json", "w") as fh:
        json.dump(results, fh, indent=1, default=str)
    with open(stem + ".csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ip", "cycle", "page", "index", "name", "web_text", "csp_value", "verdict"])
        for res in results:
            for n, cyc in enumerate(res["cycles"]):
                for page, pr in cyc.items():
                    for r in pr.get("rows", []):
                        w.writerow([res["ip"], n, page, r["index"], r["name"], r["web"], repr(r.get("csp")),
                                    r["verdict"]])
    bad = 0
    for res in results:
        print("==", res["ip"])
        for page in sorted(res["cycles"][0], key=int):
            per = [c[page] for c in res["cycles"]]
            errs = [p["error"] for p in per if "error" in p]
            if errs:
                print("  page {0:>2}: ERROR {1}".format(page, errs[0]))
                bad += 1
                continue
            always_diff = set.intersection(*[{r["index"] for r in p["rows"] if r["verdict"] in ("DIFFERENT", "missing")}
                                             for p in per])
            print("  page {0:>2}: {1}  always different: {2}".format(page, per[-1]["summary"],
                                                                    sorted(always_diff, key=int) or "-"))
            bad += len(always_diff)
    print("saved:", stem + ".json", stem + ".csv")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
