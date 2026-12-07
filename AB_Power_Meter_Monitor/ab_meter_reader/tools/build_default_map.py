#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Build csp_web_map.json: monitor web row "#N" -> data-table element(s).

===============================================================================
 Title          : AB Meter Reader - default web->CSP map builder (dev tool)
 Filename       : ab_meter_reader/tools/build_default_map.py
 Version        : 0.0.1 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Created        : 2026-12-04
 Modified       : 2026-12-04
 Language       : Python 3.8 - 3.12 (dev tool; the map it writes is used on 3.7)
 Requires       : a websnap parsed.json (ab_admin websnap) and ab_admin.schema_pm2
 Licence        : GPL-3.0-or-later
===============================================================================

DESCRIPTION
-----------
The 1403-NENET web pages print the data tables in ELEMENT ORDER, but number
and label the rows in their own way (card firmware FRN 202):

* pages 0 and 1 (N11, N12): row "#k" is parameter 1.k / 2.k of the manual;
  page 1 rows 5-8 are the gateway bytes (elements 5-8, "reserved" in the
  Ethernet manual's Table B.2 copy of N12);
* every other page: rows "#1"/"#2" are Date and Time of the table's first
  time stamp; the remaining rows follow the table's data fields IN ORDER.
  Page 5 (F17) carries one label fewer than values - the web shifts the
  labels ("Demand Apparent Power" shows the reactive demand ...) and drops
  the last value; sequential mapping reproduces exactly what the web shows.

The web text decides the Python type the monitor stores ("4" -> int,
"2399.999756" -> float, "12/30/2022" -> text), so the map records it and the
CSP source casts to the same type: the monitor dict keeps its exact shape.

Usage:  python build_default_map.py <websnap parsed.json> <ab_admin dir> <out.json>

REVISION HISTORY
----------------
0.0.1  2026-12-04  First version (websnap 2026-12-03 17:23 of 10.16.130.51).
===============================================================================
"""
import json
import sys

PAGE_TABLE = {0: "N11", 1: "N12", 2: "F14", 3: "F15", 4: "N16", 5: "F17", 6: "N30", 7: "F19", 8: "F20",
              9: "N21", 10: "N30"}
FILE_INFO = {"N11": (11, "N", 44), "N12": (12, "N", 30), "F14": (14, "F", 29), "F15": (15, "F", 29),
             "N16": (16, "N", 45), "F17": (17, "F", 23), "N30": (30, "N", 39), "F19": (19, "F", 32),
             "F20": (20, "F", 34), "N21": (21, "N", 24)}
KIND_TO_CODEC = {"float": "float", "int": "int", "enum": "int", "bits": "int", "me": "me", "energy5": "energy5",
                 "password": "mask", "ts4": "date"}


def web_type(text):
    """'int', 'float' or 'text' exactly as the monitor's _parse_cell_value would store it."""
    try:
        float(text)
    except ValueError:
        return "text"
    return "float" if "." in text else "int"


def build(parsed, tables):
    out = {"format": 1, "source": "websnap of {0} at {1}".format(parsed["ip"], parsed["saved_local"]),
           "verified": False, "note": "default map; verify with ab_meter_reader.tools.verify_map on real meters",
           "tables": {k: {"file": v[0], "type": v[1], "elements": v[2]} for k, v in FILE_INFO.items()},
           "pages": {}}
    for page, key in PAGE_TABLE.items():
        rows = parsed["pages"][str(page)]
        table = tables[key]
        fields = [f for f in table.fields if f.kind != "reserved"]
        entries = []
        if page in (0, 1):
            by_param = {f.param.split(".")[1]: f for f in fields}
            for r in rows:
                f = by_param.get(r["index"])
                if f is None and page == 1 and r["index"] in ("5", "6", "7", "8"):
                    entries.append({"index": r["index"], "name": r["name"], "codec": "int",
                                    "element": int(r["index"]), "type": web_type(r["value"])})
                    continue
                if f is None:
                    raise SystemExit("page {0} row {1} {2}: no field".format(page, r["index"], r["name"]))
                codec = "mask" if r["value"] == "####" else KIND_TO_CODEC[f.kind]   # passwords
                entries.append({"index": r["index"], "name": r["name"], "codec": codec, "element": f.element,
                                "type": "text" if codec == "mask" else web_type(r["value"])})
        else:
            ts = [f for f in fields if f.kind == "ts4"]
            data = [f for f in fields if f.kind != "ts4"]
            queue = list(data)
            ts_queue = list(ts)
            for r in rows:
                name = r["name"]
                if name in ("Date", "Time") or name.startswith(("Date of", "Time of")):
                    f = ts_queue[0]
                    entries.append({"index": r["index"], "name": name, "codec": "date" if name.startswith("Date")
                                    else "time", "element": f.element, "type": "text"})
                    if name.startswith("Time"):
                        ts_queue.pop(0)
                    continue
                if page == 9 and name == "Internal Identifier":          # N21 element 20 (reserved in B.20)
                    entries.append({"index": r["index"], "name": name, "codec": "int", "element": 20,
                                    "type": web_type(r["value"])})
                    continue
                f = queue.pop(0)
                if page == 9 and f.kind == "ts4":
                    raise SystemExit("unexpected ts")
                entries.append({"index": r["index"], "name": name, "codec": KIND_TO_CODEC[f.kind],
                                "element": f.element, "type": web_type(r["value"]),
                                "manual_param": f.param, "manual_name": f.name})
        out["pages"][str(page)] = {"table": key, "rows": entries}
    return out


if __name__ == "__main__":
    sys.path.insert(0, sys.argv[2])
    from ab_admin.schema_pm2 import TABLES                                   # noqa: E402
    with open(sys.argv[1]) as fh:
        parsed = json.load(fh)
    new = build(parsed, TABLES)
    try:                                   # 2026-12-07: keep hand-made notes of an existing map
        with open(sys.argv[3]) as fh:
            old = json.load(fh)
        for page, spec in new["pages"].items():
            notes = {r["index"]: r for r in old.get("pages", {}).get(page, {}).get("rows", [])}
            for r in spec["rows"]:
                for key in ("known_diff", "note"):
                    if key in notes.get(r["index"], {}):
                        r[key] = notes[r["index"]][key]
    except (OSError, ValueError):
        pass
    with open(sys.argv[3], "w") as fh:
        json.dump(new, fh, indent=1)
    print("written", sys.argv[3])
