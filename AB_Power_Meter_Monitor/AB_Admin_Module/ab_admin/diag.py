#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Read-only Phase 0 diagnostics: inventory (MAC, ratios, firmware, clock),
element-offset test, web snapshot and web-vs-CSP speed benchmark.

===============================================================================
 Title          : AB Power Meter Admin - read-only diagnostics (Phase 0)
 Filename       : ab_admin/diag.py
 Version        : 0.4.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-07
 Language       : Python 3.7 - 3.12 (standard library; ``requests`` is used
                  for the web timing when installed, like the monitor)
 Requires       : ab_admin.client, ab_admin.schema_pm2
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against tests/ab_csp_emulator.py
===============================================================================

DESCRIPTION
-----------
NOTHING IN THIS MODULE WRITES TO A METER.  It only sends PCCC typed reads
(CMD 0x0F / FNC 0xA2), echo and diagnostic status, and HTTP GETs.

inventory(ips)
    One row per meter, gathered automatically - meters that are not yet
    connected show "not connected" and are picked up on the next run:
      * web header (every web page carries it): Ethernet (MAC) address,
        gateway, netmask, port, Keep Alive, Inactivity Timeout [1]
      * N11: voltage mode, PT and CT primary/secondary, oscillograph type,
        12-cycle channels A/B, buffer type, pretrigger cycles
      * N30: master FRN, card FRN, device ID, options, status bits
      * F14 time stamp -> meter clock and its skew from this PC (local time)
    The rows are merged into the registry ``<state dir>/meters.json``; a
    MAC that changes for an IP is flagged (meter swapped or IP re-used).

offset_test(client)
    Does the card honour the PCCC element offset?  Reads F14 element by
    element and as one block, and F40 with growing byte counts.  When the
    offset is ignored every single-element read returns element 1, and every
    chunked read of a table longer than one reply is WRONG - then the
    reader must use whole-table reads (all monitor tables fit in 236 B).

websnap(ips, out_dir)
    Raw HTML of pages 0 ... 10 of each meter plus a JSON with the decoded
    header and every "# | name | value" row.  Reference for the web->CSP
    mapping and the shadow comparison.

bench(ips, cycles)
    Times the monitor's way (11 web pages, serial, one keep-alive session)
    against the CSP way (the matching data tables on one session) for each
    meter; median / 95th percentile / max, errors, verdict.  CSV + JSON,
    and a Veusz .vszh5 when vszh5_writer is importable.

REFERENCES
----------
[1] Rockwell Automation, "Bulletin 1403 Ethernet Communications Card
    Installation Instructions," Pub. 1403-IN005A-EN-P, Jun. 2000.
    https://literature.rockwellautomation.com/idc/groups/literature/documents/in/1403-in005_-en-p.pdf
[2] IEEE Registration Authority, OUI 00-00-BC = Rockwell Automation.
    https://maclookup.app/macaddress/0000bc

REVISION HISTORY
----------------
0.0.2  2026-12-03  New module (Phase 0 of plan v0.0.2).
0.0.3  2026-12-03  Real-meter feedback: MAC from the index page "/" (table pages
                   carry no header); ratios from the web page-0 floats (N11
                   truncates 2399.999756 -> 2399); clock skew as d/h/min;
                   offsets maps each single read to the whole-table element
                   (votes: honoured / ignored / base +-1); reply sizes up
                   to 252 B (the PCCC size byte allows <= 255).
0.1.0  2026-12-04  wiring_check(): per-phase quadrant (1403-IN001A Fig. 4.3),
                   rebuilt I+/I-, one-CT-reversed test; part of inventory.
0.4.0  2026-12-07  Inventory: index page retried with longer timeouts; MAC falls back
                   to the last one in the registry.
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import concurrent.futures
import csv
import datetime
import html as html_lib
import json
import os
import re
import statistics
import time
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import registry, pccc, safety
from .client import MeterAdminClient
from .schema_pm2 import get_table

__version__ = "0.4.0"

# %% ===========================================================================
#    CONSTANTS
# =============================================================================
#: Rockwell Automation OUI (first three MAC bytes) [2].
ROCKWELL_OUI = "0000BC"

#: Web page index -> data table read for the same content by CSP.  Pages 6 and
#: 10 are both the diagnostic table, so N30 is read once per CSP cycle.
WEB_PAGES = list(range(11))
CSP_TABLES = ["N11", "N12", "F14", "F15", "N16", "F17", "N30", "F19", "F20", "N21"]

#: Labels of the header block every web page carries (seen on 10.16.130.51/54).
WEB_HEADER_LABELS = {"Ethernet Address": "ethernet_address", "Gateway IP address": "gateway",
                     "IP Netmask": "netmask", "Ethernet Port": "ethernet_port",
                     "Keep Alive Interval": "keep_alive", "Inactivity Timeout": "inactivity_timeout",
                     "IP address:": "ip_reported"}

#: N11 fields shown by inventory (waveform scaling and settings).
N11_KEYS = ["voltage_mode", "pt_primary", "pt_secondary", "ct_primary", "ct_secondary", "oscillograph_type",
            "oscillograph_overwrite_timeout", "ch_a_12_cycle_oscillogram", "ch_b_12_cycle_oscillogram",
            "oscillograph_buffer_type", "pretrigger_cycles_12_cycle_oscillogram"]
#: 0.0.3: page-0 rows that hold the scale factors as floats.  The N11 integer
#: table truncates them (PT primary 2399.999756 on the web reads 2399 in N11),
#: so the ratios prefer the web values when the page answers.
WEB_CFG_NAMES = {"Voltage Scale-PT Primary": "pt_primary", "Voltage Scale-PT Secondary": "pt_secondary",
                 "Current Scale-CT Primary": "ct_primary", "Current Scale-CT Secondary": "ct_secondary"}
N30_KEYS = ["master_module_frn", "smart_communication_card_frn", "device_id", "options_bit_field",
            "general_purpose_status_bits", "summary_status"]


# %% ===========================================================================
#    SMALL HELPERS
# =============================================================================
def now_local_iso() -> str:
    """Local wall-clock time of this PC, ISO 8601 with offset."""
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def format_mac(text: str) -> str:
    """'0000BC0806DB' or '00-00-bc-08-06-db' -> '00:00:BC:08:06:DB' ('' if not 12 hex)."""
    digits = re.sub(r"[^0-9A-Fa-f]", "", text or "")
    if len(digits) != 12:
        return ""
    return ":".join(digits[i:i + 2] for i in range(0, 12, 2)).upper()


def http_get(url: str, timeout: float = 8.0, session: Any = None) -> str:
    """GET ``url`` and return the text (requests session if given, else urllib)."""
    if session is not None:
        response = session.get(url, timeout=timeout)
        response.raise_for_status()
        return response.text
    with urllib.request.urlopen(url, timeout=timeout) as response:      # noqa: S310 - fixed http URL
        return response.read().decode("latin-1", errors="replace")


def html_cells(page: str) -> List[str]:
    """Visible text pieces of an HTML page in document order (tags removed)."""
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page)
    parts = re.split(r"<[^>]+>", page)
    return [html_lib.unescape(p).strip() for p in parts if p and p.strip()]


def parse_web_header(page: str) -> Dict[str, str]:
    """Header block of a 1403-NENET page: MAC, gateway, netmask, timers.

    The value is the next non-empty text piece after the label.
    """
    cells = html_cells(page)
    out: Dict[str, str] = {}
    for i, cell in enumerate(cells):
        for label, key in WEB_HEADER_LABELS.items():
            if key in out:
                continue
            if cell == label and i + 1 < len(cells):
                out[key] = cells[i + 1]
            elif label.endswith(":") and cell.startswith(label):           # "IP address: 10.16.130.51"
                out[key] = cell[len(label):].strip()
    if "ethernet_address" in out:
        out["mac"] = format_mac(out["ethernet_address"])
    return out


def fetch_web_header(ip: str, url_template: str = "http://{ip}/{page}", timeout: float = 8.0
                     ) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Header block (MAC ...) from the index page; follows FRAME / IFRAME sources.

    Returns (header, {url: html}) - the pages read, for websnap to save.
    """
    root = url_template.format(ip=ip, page="")
    pages: Dict[str, str] = {root: http_get(root, timeout=timeout)}
    head = parse_web_header(pages[root])
    if not head.get("mac"):
        base = root if root.endswith("/") else root + "/"
        for src in re.findall(r'(?is)<i?frame[^>]*\bsrc\s*=\s*["\']?([^"\'\s>]+)', pages[root])[:6]:
            url = src if src.lower().startswith("http") else base + src.lstrip("/")
            try:
                pages[url] = http_get(url, timeout=timeout)
            except Exception:                                  # noqa: BLE001 - try the next frame
                continue
            head = parse_web_header(pages[url])
            if head.get("mac"):
                break
    return head, pages


def parse_web_rows(page: str) -> List[Dict[str, str]]:
    """'# | Parameter Name | Value' rows of a table page (simple, no bs4)."""
    rows = []
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", page):
        cells = [html_lib.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                 for c in re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", tr)]
        if len(cells) >= 3 and cells[0].isdigit():
            rows.append({"index": cells[0], "name": cells[1], "value": cells[2]})
    return rows


def find_oui(data: bytes, oui: str = ROCKWELL_OUI) -> List[str]:
    """MAC candidates (OUI + 3 bytes) found in raw bytes, e.g. a diag-status reply."""
    needle = bytes.fromhex(oui)
    found = []
    start = data.find(needle)
    while start >= 0 and start + 6 <= len(data):
        found.append(format_mac(data[start:start + 6].hex()))
        start = data.find(needle, start + 1)
    return found


def _stats(values: Sequence[float]) -> Dict[str, Optional[float]]:
    """median / p95 / max / n of a list of seconds (None when empty)."""
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return {"n": 0, "median": None, "p95": None, "max": None}
    p95 = vals[min(len(vals) - 1, int(round(0.95 * (len(vals) - 1))))]
    return {"n": len(vals), "median": statistics.median(vals), "p95": p95, "max": vals[-1]}


# %% ===========================================================================
#    INVENTORY (MAC, ratios, oscillograph settings, firmware, clock)
# =============================================================================
def inventory_one(ip: str, factory: Callable[[str], MeterAdminClient], url_template: str = "http://{ip}/{page}",
                  timeout: float = 8.0) -> Dict[str, Any]:
    """Everything a later script needs to know about one meter (read only)."""
    row: Dict[str, Any] = {"ip": ip, "checked_local": now_local_iso(), "status": "ok", "errors": []}
    # --- web index page (MAC) and page 0 (exact PT/CT floats) ----------------------------
    # 0.0.3: the "Ethernet Address" block is on the INDEX page ("/") only; the
    # table pages 0 ... 10 carry no header (seen on the real 1403-NENET cards).
    # 0.4.0: the index page answered slowly on 2026-12-04 ("timed out" at 8 s): one
    # retry with a longer timeout; then the last MAC known in the registry.
    for attempt, tmo in enumerate((max(timeout, 12.0), max(timeout, 20.0))):
        try:
            row["web"], _pages = fetch_web_header(ip, url_template, tmo)
            row["mac"] = row["web"].get("mac", "")
            row["mac_source"] = "web index page" if row["mac"] else ""
            break
        except Exception as exc:                              # noqa: BLE001 - report, keep going
            if attempt == 1:
                row["errors"].append("web index: {0} (2 tries, {1:.0f} s)".format(exc, tmo))
    web_cfg: Dict[str, float] = {}
    try:
        for r in parse_web_rows(http_get(url_template.format(ip=ip, page=0), timeout=timeout)):
            key = WEB_CFG_NAMES.get(r["name"])
            if key:
                web_cfg[key] = float(r["value"])
        row["web_cfg"] = web_cfg
    except Exception as exc:                                  # noqa: BLE001
        row["errors"].append("web page 0: {0}".format(exc))
    # --- data tables over CSP --------------------------------------------------------------
    try:
        with factory(ip) as meter:
            n11 = meter.read_table("N11")
            n30 = meter.read_table("N30")
            f14 = meter.read_table("F14")
            row["n11"] = {k: n11.values[k].value for k in N11_KEYS if k in n11.values}
            row["n11_text"] = {k: n11.values[k].text for k in N11_KEYS if k in n11.values}
            row["n30"] = {k: n30.values[k].value for k in N30_KEYS if k in n30.values}
            try:                                                  # 0.1.0: wiring plausibility
                f15 = meter.read_table("F15")
                w = wiring_check({k: v.value for k, v in f14.values.items()},
                                 {k: v.value for k, v in f15.values.items()})
                row["wiring"] = w
                row["wiring_text"] = w["verdict"]
            except Exception as exc:                              # noqa: BLE001
                row["wiring_text"] = "not checked: {0}".format(exc)
            stamp = f14.values["time_stamp"].value
            row["meter_clock"] = stamp.get("iso") if isinstance(stamp, dict) else str(stamp)
            try:
                meter_dt = datetime.datetime(stamp["year"], stamp["month"], stamp["day"], stamp["hour"],
                                             stamp["minute"], stamp["second"], stamp["hundredths"] * 10000)
                row["clock_skew_s"] = round((meter_dt - datetime.datetime.now()).total_seconds(), 2)
            except Exception:                                 # noqa: BLE001 - odd stamp: no skew
                row["clock_skew_s"] = None
            if not row.get("mac"):                            # fallback: OUI in the diag-status bytes
                cands = find_oui(meter.diagnostic_status())
                if cands:
                    row["mac"], row["mac_source"] = cands[0], "diag status"
    except Exception as exc:                                  # noqa: BLE001
        row["errors"].append("csp: {0}".format(exc))
    if not row.get("mac"):                                    # 0.4.0: last known MAC (registry)
        try:
            hist = registry.load()["meters"].get(ip, {}).get("mac_history", [])
            if hist:
                row["mac"], row["mac_source"] = hist[-1]["mac"], "registry (last seen {0})".format(
                    hist[-1].get("since_local", "?"))
        except Exception:                                     # noqa: BLE001
            pass
    if row["errors"] and "n11" not in row and "web" not in row:
        row["status"] = "not connected"
    elif row["errors"]:
        row["status"] = "partial"
    for src in (row.get("web_cfg", {}), row.get("n11", {})):    # web floats first, then N11
        try:
            p, sec = float(src["pt_primary"]), float(src["pt_secondary"])
            c, csec = float(src["ct_primary"]), float(src["ct_secondary"])
        except (KeyError, TypeError, ValueError):
            continue
        row["pt_ratio"], row["ct_ratio"] = p / sec, c / csec  # full values (display rounds)
        row["ratio_source"] = "web page 0" if src is row.get("web_cfg") else "N11"
        break
    skew = row.get("clock_skew_s")
    if isinstance(skew, (int, float)):
        sign = "-" if skew < 0 else "+"
        mins = abs(skew) / 60.0
        row["clock_skew_text"] = "{0}{1:.0f} d {2:.0f} h {3:.0f} min".format(
            sign, mins // 1440, (mins % 1440) // 60, mins % 60)
    return row


def merge_registry(rows: Sequence[Dict[str, Any]], path: Optional[str] = None) -> Dict[str, Any]:
    """Merge inventory rows into ``meters.json``; flag MAC changes.  Returns the registry."""
    path = path or os.path.join(safety.state_dir(), "meters.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            reg = json.load(fh)
    except (OSError, ValueError):
        reg = {"meters": {}}
    for row in rows:
        entry = reg["meters"].setdefault(row["ip"], {"first_seen_local": row["checked_local"], "mac_history": []})
        entry["last_checked_local"] = row["checked_local"]
        entry["status"] = row["status"]
        if row["status"] != "not connected":
            entry["last_seen_local"] = row["checked_local"]
            entry["latest"] = {k: v for k, v in row.items() if k not in ("errors",)}
        mac = row.get("mac")
        if mac:
            hist = entry["mac_history"]
            if hist and hist[-1]["mac"] != mac:
                row["warning"] = "MAC CHANGED for {0}: {1} -> {2}".format(row["ip"], hist[-1]["mac"], mac)
            if not hist or hist[-1]["mac"] != mac:
                hist.append({"mac": mac, "since_local": row["checked_local"], "source": row.get("mac_source")})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(reg, fh, indent=2, default=str)
    os.replace(tmp, path)
    return reg


def inventory(ips: Sequence[str], factory: Callable[[str], MeterAdminClient], registry: Optional[str] = None,
              url_template: str = "http://{ip}/{page}", timeout: float = 8.0) -> List[Dict[str, Any]]:
    """inventory_one for every IP in parallel (one thread per meter), then merge the registry."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(ips))) as pool:
        rows = list(pool.map(lambda ip: inventory_one(ip, factory, url_template, timeout), ips))
    merge_registry(rows, registry)
    return rows


# %% ===========================================================================
#    WIRING CHECK (0.1.0) - CT/PT polarity and phasing from F14 + F15
# =============================================================================
#: Thresholds of the wiring check (see AB_GBT_051_CT_Wiring_Install_Troubleshoot).
WIRING_CURRENT_UNBALANCE_PCT = 50.0      # current unbalance above this ...
WIRING_VOLTAGE_UNBALANCE_PCT = 2.0       # ... while the voltages are balanced -> suspicious
WIRING_INVERSION_GAIN = 0.25             # inverting one CT must cut I-/I+ to below 25 % of before


def _quadrant(p: float, q: float) -> str:
    """Fig. 4.3 of 1403-IN001A: I (+P,+Q) lag, II (-P,+Q), III (-P,-Q), IV (+P,-Q)."""
    if p >= 0:
        return "I" if q >= 0 else "IV"
    return "II" if q >= 0 else "III"


def _sequence(mags: Sequence[float], phis_deg: Sequence[float], flip: int = -1) -> Tuple[float, float]:
    """I+ and I- of three currents rebuilt as I_k = |I_k| < (theta_Vk - phi_k), theta_V = 0, -120, +120.

    ``flip`` = 0, 1 or 2 inverts that phase (the "one CT reversed" test).
    """
    import cmath
    import math
    a = cmath.exp(2j * math.pi / 3)
    theta = (0.0, -120.0, 120.0)
    ph = []
    for k in range(3):
        z = cmath.rect(float(mags[k]), math.radians(theta[k] - float(phis_deg[k])))
        ph.append(-z if k == flip else z)
    pos = abs(ph[0] + a * ph[1] + a * a * ph[2]) / 3.0
    neg = abs(ph[0] + a * a * ph[1] + a * ph[2]) / 3.0
    return pos, neg


def wiring_check(f14: Dict[str, Any], f15: Dict[str, Any]) -> Dict[str, Any]:
    """Read-only plausibility check of the CT / PT wiring.

    ``f14`` / ``f15`` map field keys to numbers (TableReading.values -> .value).
    Follows 1403-IN001A Fig. 4.3 / Table 4.5 (signed P and Q per phase) and
    Fig. 2.5 (polarity).  A negative PF alone is NOT a fault (lagging).
    """
    import math
    out: Dict[str, Any] = {"phases": [], "flags": [], "verdict": "ok"}
    mags, phis, quads = [], [], []
    for k in (1, 2, 3):
        p = float(f15["l{0}_real_power".format(k)])
        q = float(f15["l{0}_reactive_power".format(k)])
        s_va = math.hypot(p, q)
        phi = math.degrees(math.atan2(q, p))
        quad = _quadrant(p, q)
        mags.append(float(f14["l{0}_current".format(k)]))
        phis.append(phi)
        quads.append(quad)
        out["phases"].append({"phase": "L{0}".format(k), "P_W": p, "Q_var": q, "phi_deg": phi, "quadrant": quad,
                              "abs_pf": abs(p) / s_va if s_va else None,
                              "lead_lag": "lag" if p * q > 0 else ("lead" if p * q < 0 else "-"),
                              "I_A": mags[-1]})
    i_unb = float(f14.get("percent_current_unbalance", 0.0))
    v_unb = float(f14.get("percent_voltage_unbalance", 0.0))
    out.update(current_unbalance_pct=i_unb, voltage_unbalance_pct=v_unb,
               phase_rotation={0: "none", 1: "ABC", 2: "ACB"}.get(int(f14.get("phase_rotation", 0)), "?"))
    if max(mags) < 0.5:                                          # no load: nothing to judge
        out["verdict"] = "no load (all currents < 0.5 A) - cannot judge"
        return out
    pos, neg = _sequence(mags, phis)
    out["rebuilt_I_pos_A"], out["rebuilt_I_neg_A"] = pos, neg
    exporting = [ph["phase"] for ph in out["phases"] if ph["P_W"] < 0]
    if exporting and len(exporting) < 3:
        out["flags"].append("phase(s) {0} show reverse power while the others import".format(", ".join(exporting)))
    if exporting and len(exporting) == 3:
        out["flags"].append("all three phases export (-kW): reverse power flow, or all CTs reversed")
    if i_unb > WIRING_CURRENT_UNBALANCE_PCT and v_unb < WIRING_VOLTAGE_UNBALANCE_PCT:
        out["flags"].append("current unbalance {0:.0f} % with balanced voltages ({1:.2f} %)".format(i_unb, v_unb))
    tests = {}
    for k in range(3):
        p2, n2 = _sequence(mags, phis, flip=k)
        tests["L{0}".format(k + 1)] = n2 / p2 if p2 else float("inf")
    out["inversion_test_neg_over_pos"] = tests
    base = neg / pos if pos else float("inf")
    best = min(tests, key=lambda kk: tests[kk])
    if out["flags"] and tests[best] < WIRING_INVERSION_GAIN * base and tests[best] < 0.2:
        out["suspect"] = "{0} CT reversed (polarity / X1-X2 swapped)".format(best)
        out["flags"].append("inverting {0} makes the currents balanced (I-/I+ {1:.0%} -> {2:.0%})".format(
            best, base, tests[best]))
    if out["flags"]:
        out["verdict"] = "CHECK WIRING: " + (out.get("suspect") or "; ".join(out["flags"]))
    return out


def wiring_one(ip: str, factory: Callable[[str], MeterAdminClient]) -> Dict[str, Any]:
    """Read F14 + F15 (read only) and run wiring_check()."""
    with factory(ip) as meter:
        f14 = {k: v.value for k, v in meter.read_table("F14").values.items()}
        f15 = {k: v.value for k, v in meter.read_table("F15").values.items()}
    res = wiring_check(f14, f15)
    res["ip"] = ip
    return res


# %% ===========================================================================
#    ELEMENT-OFFSET TEST
# =============================================================================
def offset_test(meter: MeterAdminClient) -> Dict[str, Any]:
    """Is the PCCC element offset honoured?  What reply size works?  Read only."""
    out: Dict[str, Any] = {"ip": meter.ip, "element_base": meter.element_base}
    t0 = time.perf_counter()
    whole = meter.read_raw("F14", first=1, count=29)                       # one 116-byte reply
    out["whole_read_s"] = round(time.perf_counter() - t0, 4)
    singles, times = [], []
    for el in range(1, 30):
        t1 = time.perf_counter()
        singles.append(meter.read_raw("F14", first=el, count=1)[0])
        times.append(time.perf_counter() - t1)
    out["single_read_stats_s"] = _stats(times)
    # 0.0.3: map every single-element read back to the whole-table element(s)
    # holding the same value.  Live values drift between reads, so only an
    # exact or near-exact match (relative 1e-6) counts; static elements (date,
    # rotation, slowly moving values) give unique matches.  The pattern of
    # matches tells what the card does with the offset:
    #   k -> k        honoured                 k -> 1    ignored
    #   k -> k +/- 1  element base off by one  other     reported as found
    def _same(a: float, b: float) -> bool:
        return abs(float(a) - float(b)) <= max(1e-6 * max(abs(float(a)), abs(float(b))), 1e-9)

    rows, votes = [], {"honoured": 0, "ignored": 0, "base_minus_1": 0, "base_plus_1": 0, "other": 0}
    for k, single in enumerate(singles, start=1):
        hits = [j for j, w in enumerate(whole, start=1) if _same(w, single)]
        rows.append({"element": k, "whole": whole[k - 1], "single": single, "matches": hits})
        if len(hits) != 1:
            continue                                   # live value or repeated value: no vote
        j = hits[0]
        key = ("honoured" if j == k else "ignored" if j == 1 and k != 1 else
               "base_minus_1" if j == k - 1 else "base_plus_1" if j == k + 1 else "other")
        votes[key] += 1
    out["element_map"] = rows
    out["votes"] = votes
    out["singles_equal_to_element_1"] = sum(1 for v in singles if _same(v, singles[0]))
    best = max(votes, key=lambda kk: votes[kk])
    decided = votes[best] >= 3 and votes[best] >= 2 * max(v for kk, v in votes.items() if kk != best)
    text = {"honoured": "Offset honoured: a read at element k returns element k; chunked reads are safe.",
            "ignored": "Offset IGNORED: every read starts at element 1. Use whole-table reads only.",
            "base_minus_1": "Reads land ONE ELEMENT EARLY: use --element-base 0.",
            "base_plus_1": "Reads land ONE ELEMENT LATE: element numbering differs; check the map.",
            "other": "Offset mapped in an unexpected way; see element_map."}
    out["offset_honoured"] = (True if best == "honoured" else False) if decided else None
    out["verdict"] = text[best] if decided else "Inconclusive - see element_map and votes."
    sizes: Dict[str, str] = {}
    for n_bytes in (120, 236, 240, 248, 252):                              # PCCC size byte <= 255; F40 = 376 B
        saved = meter.max_bytes
        try:
            meter.max_bytes = n_bytes
            reply = meter.link.request(pccc.build_slc_read, 40, "F", 0, n_bytes)
            sizes[str(n_bytes)] = "ok ({0} B)".format(len(reply.data))
        except Exception as exc:                                           # noqa: BLE001
            sizes[str(n_bytes)] = "refused: {0}".format(exc)
        finally:
            meter.max_bytes = saved
    out["f40_reply_sizes"] = sizes
    return out


# %% ===========================================================================
#    WEB SNAPSHOT
# =============================================================================
def websnap(ips: Sequence[str], out_dir: str, url_template: str = "http://{ip}/{page}",
            timeout: float = 8.0) -> Dict[str, Any]:
    """Save pages 0 ... 10 of every meter (raw HTML + parsed JSON).  Read only."""
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    root = os.path.join(out_dir, "websnap_" + stamp)
    summary: Dict[str, Any] = {"folder": root, "meters": {}}

    def one(ip: str) -> Dict[str, Any]:
        folder = os.path.join(root, ip.replace(".", "_"))
        os.makedirs(folder, exist_ok=True)
        parsed: Dict[str, Any] = {"ip": ip, "saved_local": now_local_iso(), "pages": {}}
        try:                                                               # 0.0.3: index page (MAC)
            parsed["header"], pages = fetch_web_header(ip, url_template, timeout)
            for n, text in enumerate(pages.values()):
                name = "index.html" if n == 0 else "index_frame_{0}.html".format(n)
                with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
                    fh.write(text)
        except Exception as exc:                                           # noqa: BLE001
            parsed["header"] = {"error": str(exc)}
        for page in WEB_PAGES:                                             # serial, like the monitor
            try:
                text = http_get(url_template.format(ip=ip, page=page), timeout=timeout)
                with open(os.path.join(folder, "page_{0:02d}.html".format(page)), "w", encoding="utf-8") as fh:
                    fh.write(text)
                parsed["pages"][str(page)] = parse_web_rows(text)
            except Exception as exc:                                       # noqa: BLE001
                parsed["pages"][str(page)] = {"error": str(exc)}
        with open(os.path.join(folder, "parsed.json"), "w", encoding="utf-8") as fh:
            json.dump(parsed, fh, indent=2)
        return {"pages_ok": sum(1 for v in parsed["pages"].values() if isinstance(v, list)),
                "mac": parsed.get("header", {}).get("mac", "")}

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(ips))) as pool:
        for ip, res in zip(ips, pool.map(one, ips)):
            summary["meters"][ip] = res
    return summary


# %% ===========================================================================
#    BENCHMARK: web pages vs. CSP tables
# =============================================================================
def _web_cycle(ip: str, url_template: str, timeout: float) -> Dict[str, Any]:
    """One monitor-style web cycle: pages 0 ... 10 serially on one session."""
    try:
        import requests                                                    # same library as the monitor
        session_cm: Any = requests.Session()
    except ImportError:                                                    # pragma: no cover
        session_cm = None
    per, errors = [], 0
    t0 = time.perf_counter()
    try:
        for page in WEB_PAGES:
            t1 = time.perf_counter()
            try:
                http_get(url_template.format(ip=ip, page=page), timeout=timeout, session=session_cm)
                per.append(time.perf_counter() - t1)
            except Exception:                                              # noqa: BLE001
                errors += 1
                per.append(None)
    finally:
        if session_cm is not None:
            session_cm.close()
    return {"total": time.perf_counter() - t0, "per_item": per, "errors": errors}


def _csp_cycle(meter: MeterAdminClient, tables: Sequence[str]) -> Dict[str, Any]:
    """One CSP cycle: each table as ONE whole read (no chunking) on an open session."""
    per, errors = [], 0
    t0 = time.perf_counter()
    for key in tables:
        tbl = get_table(key)
        t1 = time.perf_counter()
        try:
            meter.read_raw(tbl, first=1, count=tbl.n_elements)
            per.append(time.perf_counter() - t1)
        except Exception:                                                  # noqa: BLE001
            errors += 1
            per.append(None)
    return {"total": time.perf_counter() - t0, "per_item": per, "errors": errors}


def bench(ips: Sequence[str], factory: Callable[[str], MeterAdminClient], cycles: int = 5, pause_s: float = 2.0,
          url_template: str = "http://{ip}/{page}", timeout: float = 8.0, out_dir: Optional[str] = None,
          tables: Sequence[str] = tuple(CSP_TABLES)) -> Dict[str, Any]:
    """Time web vs. CSP for each meter (meters in parallel, methods alternated).  Read only.

    The CSP session is opened once per meter (as a monitor would keep it);
    its connect time is reported separately.
    """
    def one(ip: str) -> Dict[str, Any]:
        res: Dict[str, Any] = {"ip": ip, "web": [], "csp": [], "csp_connect_s": None}
        t0 = time.perf_counter()
        try:
            meter = factory(ip)
            meter.max_bytes = max(meter.max_bytes, 236)                    # whole-table reads
            meter.connect()
            res["csp_connect_s"] = time.perf_counter() - t0
        except Exception as exc:                                           # noqa: BLE001
            meter = None
            res["csp_error"] = str(exc)
        try:
            for _ in range(cycles):
                res["web"].append(_web_cycle(ip, url_template, timeout))
                time.sleep(pause_s)
                if meter is not None:
                    res["csp"].append(_csp_cycle(meter, tables))
                    time.sleep(pause_s)
        finally:
            if meter is not None:
                meter.close()
        web_ok = [c["total"] for c in res["web"] if c["errors"] == 0]
        csp_ok = [c["total"] for c in res["csp"] if c["errors"] == 0]
        res["web_stats_s"], res["csp_stats_s"] = _stats(web_ok), _stats(csp_ok)
        res["web_errors"] = sum(c["errors"] for c in res["web"])
        res["csp_errors"] = sum(c["errors"] for c in res["csp"])
        wm, cm = res["web_stats_s"]["median"], res["csp_stats_s"]["median"]
        if wm and cm:
            res["speed_ratio_web_over_csp"] = round(wm / cm, 3)
            res["verdict"] = "CSP faster" if cm < wm else "web faster"
        else:
            res["verdict"] = "no comparison (errors)"
        return res

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(ips))) as pool:
        results = {ip: r for ip, r in zip(ips, pool.map(one, ips))}
    summary = {"run_local": now_local_iso(), "cycles": cycles, "tables": list(tables), "meters": results}
    if out_dir:
        summary["files"] = save_bench(summary, out_dir)
    return summary


def save_bench(summary: Dict[str, Any], out_dir: str) -> List[str]:
    """CSV (one row per cycle and item), JSON, and a .vszh5 when the writer is available."""
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.join(out_dir, "bench_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    files = [stem + ".json", stem + ".csv"]
    with open(files[0], "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, default=str)
    with open(files[1], "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ip", "method", "cycle", "item", "seconds"])
        for ip, res in summary["meters"].items():
            for method, names in (("web", ["page_{0}".format(p) for p in WEB_PAGES]), ("csp", summary["tables"])):
                for n, cyc in enumerate(res[method]):
                    w.writerow([ip, method, n, "TOTAL", repr(cyc["total"])])  # repr: never rounded
                    for name, sec in zip(names, cyc["per_item"]):
                        w.writerow([ip, method, n, name, "" if sec is None else repr(sec)])
    try:                                                                   # optional Veusz output
        import numpy as np
        import vszh5_writer as vw                                          # copy in the module folder
        doc = vw.VszDoc(generator="ab_admin.diag {0}".format(__version__))
        traces = []
        with vw.VeuszWriter(stem + ".vszh5", compress=True) as wr:
            for ip, res in summary["meters"].items():
                tag = ip.replace(".", "_")
                for method in ("web", "csp"):
                    tot = [c["total"] for c in res[method]]
                    if tot:
                        wr.dataset_1d("cycle_{0}_{1}".format(tag, method), np.arange(len(tot), dtype=float))
                        wr.dataset_1d("t_{0}_{1}".format(tag, method), np.asarray(tot, dtype=float))
                        traces.append(vw.Trace("cycle_{0}_{1}".format(tag, method), "t_{0}_{1}".format(tag, method),
                                               label="{0} {1}".format(ip, method), marker="circle"))
            vw.xy_page(doc, "bench", traces, title="Web pages vs. CSP tables - cycle time",
                       xlabel="Cycle", ylabel="Seconds per meter cycle")
            wr.finish(doc.text())
        files.append(stem + ".vszh5")
    except Exception:                                                      # noqa: BLE001 - CSV/JSON suffice
        pass
    return files


# %% ===========================================================================
#    SELF TEST (Spyder: run this cell; offline)
# =============================================================================
if __name__ == "__main__":
    SAMPLE = ("<h3>IP address: 10.16.130.51</h3><table><tr><td>Ethernet Address</td>"
              "<td>0000BC0806DB</td></tr><tr><td>Gateway IP address</td><td>10.16.130.1</td></tr></table>")
    print(parse_web_header(SAMPLE))
    print(find_oui(b"\x01\x02\x00\x00\xbc\x08\x06\xdb\x03"))
