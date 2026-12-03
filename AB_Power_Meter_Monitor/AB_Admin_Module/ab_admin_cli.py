#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Command-line front end of the AB Power Meter Admin module.

===============================================================================
 Title          : AB Power Meter Admin - command line
 Filename       : ab_admin_cli.py
 Version        : 0.0.2 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-03
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : ab_admin package (same folder)
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against tests/ab_csp_emulator.py
===============================================================================

DESCRIPTION
-----------
Direct access to the Powermonitor II data tables over CSPv4 (TCP 2222), as a
higher-access companion of the AB Power Meter Monitor (which keeps reading
the web pages and is not changed).

READ-ONLY COMMANDS (safe, default)
    probe                   ports, CSP session, echo, device identity, element
                            numbering check - RUN THIS FIRST on one meter
    tables / schema T       list tables / fields of table T
    read T [T ...]          read and decode tables (--json, --raw, --reserved)
    dump [--out F]          every readable table to JSON
    watch T                 repeated reads (--every s, --count n)
    meters --ips A,B,...    F14 + N30 of several meters in parallel
    compare                 direct reads vs. the monitor's web-page parser
    backup T [T ...]        save tables to JSON backups (no write)
    audit                   show the audit log
    commands                list the named commands and their tiers
    inventory [--ips ...]   (0.0.2) MAC, PT/CT ratios, oscillograph type,
                            firmware, device ID, meter clock + skew of every
                            meter; saved to <state dir>/meters.json.  Meters
                            not yet connected are listed and picked up later.
    offsets                 (0.0.2) does the card honour the element offset?
    websnap [--ips ...]     (0.0.2) save web pages 0-10 (HTML + JSON)
    bench [--ips ...]       (0.0.2) web pages vs. CSP tables timing

WRITE COMMANDS (dry run unless --execute; need --tier, password, confirmation)
    set T key=value ...     change configuration fields (N11, N12, N31)
    cmd NAME [ARG]          run one N13 command (set_time, sync_demand, ...)
    log KIND                select and read a log (event, minmax, snapshot, power)
    restore BACKUP.json     write a backup back (only differing fields)

SAFETY
    * Nothing is written without --execute; without it the plan is printed.
    * --tier sets the highest tier this run may write (default 0 = read only):
      1 operational, 2 configuration, 3 critical (also needs the environment
      variable AB_ADMIN_ALLOW_CRITICAL=1).
    * The unit password comes from AB_ADMIN_PASSWORD or a hidden prompt -
      there is deliberately NO password option on the command line.
    * You must type the meter IP to confirm (or pass --confirm <ip> in scripts).

EXAMPLES
    python ab_admin_cli.py --ip 10.16.130.50 probe
    python ab_admin_cli.py --ip 10.16.130.50 read F14 F15 N16
    python ab_admin_cli.py --ip 10.16.130.50 set N11 demand_period_length=15
    python ab_admin_cli.py --ip 10.16.130.50 --tier 1 cmd set_time --execute
    python ab_admin_cli.py --ip 10.16.130.50 --tier 1 log event --count 20

REVISION HISTORY
----------------
0.0.1  2026-12-03  First internal draft.
0.0.2  2026-12-03  Phase 0 (plan v0.0.2): read-only inventory / offsets / websnap /
                   bench; default --max-bytes 236 (whole-table reads); Python 3.7.
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import time  # noqa: E402
from typing import Any, Dict, List, Optional, Sequence  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ab_admin import __version__ as PKG_VERSION  # noqa: E402
from ab_admin import commands, compare, diag, safety  # noqa: E402
from ab_admin.client import MeterAdminClient, TableReading, read_meters  # noqa: E402
from ab_admin.schema_pm2 import TABLES, TIER_NAMES, get_table  # noqa: E402
from ab_admin.transport_csp import CspError, CspTransport, probe_ports  # noqa: E402
from ab_admin.pccc import PcccError  # noqa: E402

__version__ = "0.0.2"

#: The five site meters (names as used in the Grafana dashboard).
SITE_METERS: Dict[str, str] = {"10.16.130.50": "East Feeder and 40ft", "10.16.130.51": "GBT",
                               "10.16.130.52": "20m and 85-1 and Interferometer", "10.16.130.53": "140ft",
                               "10.16.130.54": "Main Site Feeder"}


# %% ===========================================================================
#    OUTPUT HELPERS
# =============================================================================
def _table_text(rows: Sequence[Sequence[Any]], header: Sequence[str]) -> str:
    """Plain-text (also Markdown) table."""
    text = [[str(h) for h in header]] + [[str(c) for c in r] for r in rows]
    widths = [max(len(r[i]) for r in text) for i in range(len(header))]
    lines = ["| " + " | ".join(c.ljust(w) for c, w in zip(r, widths)) + " |" for r in text]
    lines.insert(1, "|" + "|".join("-" * (w + 2) for w in widths) + "|")
    return "\n".join(lines)


def _print_reading(reading: TableReading, raw: bool = False) -> None:
    """Print one table reading as a text table."""
    tbl = reading.table
    print("\n{0} - {1} ({2})  meter {3}  read {4}  {5:.2f} s".format(
        tbl.key, tbl.title, tbl.ref, reading.ip, reading.read_utc, reading.duration_s))
    rows = []
    for value in reading.values.values():
        row = [value.field.param, value.field.name, value.text, value.unit,
               TIER_NAMES[value.field.tier] if value.field.tier else ""]
        if raw:
            row.append(value.raw)
        rows.append(row)
    print(_table_text(rows, ["Param", "Name", "Value", "Unit", "Write tier"] + (["Raw"] if raw else [])))


def _client(args: argparse.Namespace, ip: Optional[str] = None) -> MeterAdminClient:
    """MeterAdminClient from the global options."""
    target = ip or args.ip
    if not target:
        raise SystemExit("--ip is required for this command")
    return MeterAdminClient(target, args.port, element_base=args.element_base, max_bytes=args.max_bytes,
                            timeout=args.timeout, lsap_control=args.lsap_control, min_interval_s=args.interval)


def _confirm(args: argparse.Namespace, plan: safety.WritePlan) -> bool:
    """Operator confirmation: type the IP (or --confirm <ip>)."""
    if args.confirm:
        return args.confirm.strip() == plan.ip
    if not sys.stdin.isatty():
        print("Not a terminal: pass --confirm {0} to execute.".format(plan.ip))
        return False
    answer = input("Type the meter IP ({0}) to execute, anything else to cancel: ".format(plan.ip))
    return answer.strip() == plan.ip


def _run_plan(args: argparse.Namespace, meter: MeterAdminClient, plan: safety.WritePlan) -> int:
    """Print a plan; execute it if --execute, the tier and the confirmation allow."""
    print(plan.summary())
    if not args.execute:
        print("\nDRY RUN - nothing was sent.  Add --execute (and --tier {0}) to write.".format(plan.tier))
        return 0
    policy = safety.SafetyPolicy(args.tier)
    try:
        policy.check(plan.tier)
    except safety.SafetyError as exc:
        print("REFUSED:", exc)
        return 2
    if not _confirm(args, plan):
        print("Cancelled - nothing was sent.")
        safety.audit("write-cancelled", ip=plan.ip, table=plan.table_key, description=plan.description)
        return 1
    password = safety.get_password() if get_table(plan.table_key).password_element else None
    result = meter.execute(plan, policy, password)
    password = None                                     # noqa: F841 - drop the reference
    print(("OK: " if result.ok else "FAILED: ") + result.message)
    if result.backup_path:
        print("Backup:", result.backup_path)
    return 0 if result.ok else 3


def _parse_assignments(items: Sequence[str]) -> Dict[str, Any]:
    """key=value pairs -> dict (values stay text; the client parses them)."""
    out: Dict[str, Any] = {}
    for item in items:
        if "=" not in item:
            raise SystemExit("expected key=value, got '{0}'".format(item))
        key, value = item.split("=", 1)
        out[key.strip()] = value.strip()
    return out


# %% ===========================================================================
#    READ-ONLY COMMANDS
# =============================================================================
def cmd_probe(args: argparse.Namespace) -> int:
    """Read-only discovery of one meter (see module docstring)."""
    ip = args.ip
    print("AB Admin probe {0} - read only, nothing is written".format(ip))
    ports = probe_ports(ip, (args.port, 44818, 80), timeout=min(args.timeout, 5.0))
    for port, err in ports.items():
        print("  TCP {0:<6} {1}".format(port, "open" if err is None else "closed/filtered ({0})".format(err)))
    if ports.get(args.port) is not None:
        print("CSP port not reachable - check the IP, firewalls, or try --port.")
        return 2
    session_ok = None
    for control in (args.lsap_control, 0x00 if args.lsap_control != 0x00 else 0x05):
        link = CspTransport(ip, args.port, connect_timeout=args.timeout, reply_timeout=args.timeout,
                            lsap_control=control, min_interval_s=args.interval)
        try:
            link.connect()
            meter = MeterAdminClient(ip, element_base=args.element_base, max_bytes=args.max_bytes, transport=link)
            echo = meter.echo()
            print("  CSP session OK (conn id 0x{0:08X}, LSAP control 0x{1:02X}), echo {2}".format(
                link.conn_id, control, "OK" if echo else "MISMATCH"))
            session_ok = meter
            break
        except (CspError, PcccError, OSError) as exc:
            print("  CSP with LSAP control 0x{0:02X}: {1}".format(control, exc))
            link.close()
    if session_ok is None:
        print("No CSP session - the card may not speak CSPv4, or register/LSAP differ. Stop here.")
        return 2
    meter = session_ok
    try:
        try:
            print("  Diagnostic status (raw hex): {0}".format(meter.diagnostic_status().hex()))
        except (CspError, PcccError) as exc:
            print("  Diagnostic status not supported: {0}".format(exc))
        bases = compare.detect_element_base(meter)
        for base in ("1", "0"):
            print("  element_base {0}: score {1}/3 - {2}".format(base, bases[base]["score"], "; ".join(bases[base]["notes"])))
        best = bases["best"]
        if best is None:
            print("  ELEMENT NUMBERING UNCLEAR - do not write; send this output for analysis.")
            return 2
        meter.element_base = best
        print("  -> use --element-base {0}".format(best))
        diag = meter.read_table("N30").values
        for key in ("bulletin_number", "master_module_frn", "options_bit_field", "smart_communication_card_type",
                    "smart_communication_card_frn", "device_id", "block_write_error_block_size_id",
                    "block_write_error_parameter_number"):
            print("  {0:<38} {1}".format(diag[key].field.name, diag[key].text))
        frn = diag["master_module_frn"].value
        print("  Firmware {0} -> FRN >= 3.00 features (2nd oscillograph, snapshot types) {1}".format(
            frn, "available" if isinstance(frn, int) and frn >= 300 else "NOT available / check"))
        vi = meter.read_table("F14").values
        print("  F14 sample: L1-N {0} V, L1 {1} A, {2} Hz, rotation {3}".format(
            vi["l1_n_voltage"].text, vi["l1_current"].text, vi["last_cycle_frequency"].text, vi["phase_rotation"].text))
        print("Probe complete.  Compare these values with the web page / Display Module before any write.")
        safety.audit("probe", ip=ip, element_base=best, frn=frn, ports={str(k): v is None for k, v in ports.items()})
        return 0
    finally:
        meter.close()


def cmd_tables(args: argparse.Namespace) -> int:
    rows = [(t.key, t.title, t.access, t.n_elements, t.ref, "yes" if t.password_element else "")
            for t in TABLES.values()]
    print(_table_text(rows, ["File", "Title", "Access", "Elements", "Manual", "Password"]))
    return 0


def cmd_schema(args: argparse.Namespace) -> int:
    tbl = get_table(args.table)
    rows = [(f.param, f.key, f.name, ",".join(str(e) for e in f.elements), f.kind, f.unit,
             TIER_NAMES[f.tier] if f.tier else "", f.note) for f in tbl.fields if f.kind != "reserved"]
    print("{0} - {1} ({2}); {3}".format(tbl.key, tbl.title, tbl.ref, tbl.note))
    print(_table_text(rows, ["Param", "Key", "Name", "Elements", "Kind", "Unit", "Write tier", "Note"]))
    return 0


def cmd_read(args: argparse.Namespace) -> int:
    with _client(args) as meter:
        out = {}
        for key in args.tables:
            reading = meter.read_table(key, include_reserved=args.reserved)
            if args.json:
                out[reading.table.key] = reading.as_dict()
            else:
                _print_reading(reading, args.raw)
        if args.json:
            print(json.dumps({"ip": meter.ip, "tables": out}, indent=2, default=str))
    return 0


def cmd_dump(args: argparse.Namespace) -> int:
    with _client(args) as meter:
        results = meter.read_tables([k for k, t in TABLES.items() if t.readable])
    payload = {"ip": args.ip, "utc": safety.utc_iso(), "tool": "ab_admin " + PKG_VERSION, "tables": {}}
    for key, value in results.items():
        payload["tables"][key] = {"error": str(value)} if isinstance(value, Exception) else value.as_dict()
    text = json.dumps(payload, indent=2, default=str)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text)
        print("written:", args.out)
    else:
        print(text)
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    """Repeated reads; one line per read (no growing in-memory history)."""
    with _client(args) as meter:
        n = 0
        while args.count == 0 or n < args.count:
            reading = meter.read_table(args.table)
            parts = ["{0}={1}{2}".format(k, v.text, v.unit) for k, v in reading.values.items()
                     if v.field.kind in ("float", "me", "energy5")][:args.fields]
            print(reading.read_utc, " ".join(parts), flush=True)
            n += 1
            time.sleep(args.every)
    return 0


def cmd_meters(args: argparse.Namespace) -> int:
    ips = [ip.strip() for ip in (args.ips or ",".join(SITE_METERS)).split(",") if ip.strip()]
    results = read_meters(ips, ["F14", "N30"], factory=lambda ip: _client(args, ip))
    rows = []
    for ip in ips:
        per = results[ip]
        f14, n30 = per.get("F14"), per.get("N30")
        if isinstance(f14, Exception) or isinstance(n30, Exception):
            rows.append((ip, SITE_METERS.get(ip, ""), "ERROR", str(f14 if isinstance(f14, Exception) else n30)[:60],
                         "", ""))
            continue
        rows.append((ip, SITE_METERS.get(ip, ""), f14.values["l1_n_voltage"].text, f14.values["l1_current"].text,
                     f14.values["last_cycle_frequency"].text, n30.values["master_module_frn"].text))
    print(_table_text(rows, ["IP", "Name", "L1-N V", "L1 A", "Hz", "FRN"]))
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    pages = [int(p) for p in args.pages.split(",")]
    with _client(args) as meter:
        out = compare.compare_with_web(meter, pages, args.monitor_dir, args.tolerance)
    for page, entry in out.items():
        print("\nWeb page {0} <-> {1}".format(page, entry["table"]))
        if entry.get("error"):
            print("  ERROR:", entry["error"])
            continue
        rows = [(r["web_name"], r["admin_name"], r["web"], r["admin"],
                 "" if r["rel_diff"] is None else "{0:.2%}".format(r["rel_diff"]), r["verdict"]) for r in entry["rows"]]
        print(_table_text(rows, ["Web name", "Table name", "Web", "Direct", "Diff", "Verdict"]))
        if entry["unmatched_web"]:
            print("  Unmatched web rows:", ", ".join(entry["unmatched_web"]))
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    with _client(args) as meter:
        for key in args.tables:
            reading = meter.read_table(key)
            path = safety.write_backup(meter.ip, reading.table.key, reading.raw,
                                       {k: v.text for k, v in reading.values.items()})
            print("backup:", path)
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    for record in safety.read_audit(args.limit):
        print(json.dumps(record, default=str))
    return 0


def cmd_commands(args: argparse.Namespace) -> int:
    print(_table_text(commands.command_help(), ["Command", "Tier", "Description"]))
    return 0


# %% ===========================================================================
#    WRITE COMMANDS (dry run unless --execute)
# =============================================================================
def cmd_set(args: argparse.Namespace) -> int:
    with _client(args) as meter:
        plan = meter.plan_table_write(args.table, _parse_assignments(args.assignments))
        return _run_plan(args, meter, plan)


def cmd_cmd(args: argparse.Namespace) -> int:
    with _client(args) as meter:
        plan = commands.plan_command(meter, args.name, args.argument)
        return _run_plan(args, meter, plan)


def cmd_restore(args: argparse.Namespace) -> int:
    backup = safety.read_backup(args.file)
    with _client(args, backup["ip"]) as meter:
        return _run_plan(args, meter, meter.plan_restore(backup))


def cmd_log(args: argparse.Namespace) -> int:
    log_id = {"event": 23, "minmax": 24, "snapshot": 54, "power": 59}[args.kind]
    with _client(args) as meter:
        plan = commands.plan_log_selection(meter, log_id, args.count, not args.reverse, args.first_param)
        print(plan.summary())
        if args.tier < 1:
            print("Selecting a log writes N22 (tier 1): rerun with --tier 1.")
            return 2
        result, records = commands.read_log(meter, safety.SafetyPolicy(args.tier), log_id, args.count,
                                            not args.reverse, args.first_param)
        if not result.ok:
            print("FAILED:", result.message)
            return 3
        for record in records:
            if args.json:
                print(json.dumps(record.as_dict(), default=str))
            else:
                _print_reading(record)
    return 0


# %% ===========================================================================
#    ARGUMENT PARSER
# =============================================================================

# %% ===========================================================================
#    PHASE 0 READ-ONLY DIAGNOSTICS (0.0.2)
# =============================================================================
def _ips(args: argparse.Namespace) -> List[str]:
    """--ips, else --ip, else the five site meters."""
    text = getattr(args, "ips", None) or args.ip or ",".join(SITE_METERS)
    return [ip.strip() for ip in text.split(",") if ip.strip()]


def cmd_inventory(args: argparse.Namespace) -> int:
    """MAC, PT/CT ratios, oscillograph settings, firmware and clock of every meter (read only)."""
    rows = diag.inventory(_ips(args), factory=lambda ip: _client(args, ip), registry=args.registry,
                          timeout=args.http_timeout)
    if args.json:
        print(json.dumps(rows, indent=2, default=str))
        return 0
    table = []
    for r in rows:
        n11, n30 = r.get("n11", {}), r.get("n30", {})
        table.append((r["ip"], SITE_METERS.get(r["ip"], ""), r["status"], r.get("mac", ""),
                      r.get("pt_ratio", ""), r.get("ct_ratio", ""), r.get("n11_text", {}).get("oscillograph_type", ""),
                      n30.get("master_module_frn", ""), n30.get("device_id", ""), r.get("meter_clock", ""),
                      r.get("clock_skew_s", "")))
        for msg in r.get("errors", []) + ([r["warning"]] if r.get("warning") else []):
            print("  {0}: {1}".format(r["ip"], msg))
    print(_table_text(table, ["IP", "Name", "Status", "MAC", "PT ratio", "CT ratio", "Oscillograph type",
                              "FRN", "Dev ID", "Meter clock", "Skew s"]))
    print("Registry: {0}".format(args.registry or os.path.join(safety.state_dir(), "meters.json")))
    return 0 if any(r["status"] != "not connected" for r in rows) else 1


def cmd_offsets(args: argparse.Namespace) -> int:
    """Element-offset and reply-size test of one meter (read only)."""
    with _client(args) as meter:
        res = diag.offset_test(meter)
    print(json.dumps(res, indent=2, default=str) if args.json else
          "{0}\n  offset honoured: {1}\n  {2}\n  F40 reply sizes: {3}\n  single-element read: {4}".format(
              res["ip"], res["offset_honoured"], res["verdict"], res["f40_reply_sizes"], res["single_read_stats_s"]))
    return 0


def cmd_websnap(args: argparse.Namespace) -> int:
    """Save web pages 0-10 (HTML + parsed JSON) of every meter (read only)."""
    res = diag.websnap(_ips(args), args.out, timeout=args.http_timeout)
    print(json.dumps(res, indent=2))
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    """Web pages vs. CSP tables timing per meter (read only)."""
    res = diag.bench(_ips(args), factory=lambda ip: _client(args, ip), cycles=args.cycles, pause_s=args.pause,
                     timeout=args.http_timeout, out_dir=args.out)
    rows = []
    for ip, r in res["meters"].items():
        w, c = r["web_stats_s"], r["csp_stats_s"]
        fmt = lambda v: "" if v is None else "{0:.3f}".format(v)  # noqa: E731 - display only; files keep full values
        rows.append((ip, fmt(w["median"]), fmt(w["p95"]), r["web_errors"], fmt(c["median"]), fmt(c["p95"]),
                     r["csp_errors"], fmt(r.get("csp_connect_s")), r.get("verdict", "")))
    print(_table_text(rows, ["IP", "Web median s", "Web p95 s", "Web err", "CSP median s", "CSP p95 s", "CSP err",
                             "CSP connect s", "Verdict"]))
    for f in res.get("files", []):
        print("saved: " + f)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AB Power Meter Admin {0} - direct Powermonitor II data-table "
                                     "access (CSPv4 / PCCC)".format(__version__),
                                     formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split(
                                         "DESCRIPTION")[1].split("REVISION HISTORY")[0])
    parser.add_argument("--ip", help="meter IP address (site meters: {0})".format(", ".join(SITE_METERS)))
    parser.add_argument("--port", type=int, default=2222, help="CSP TCP port (default 2222)")
    parser.add_argument("--element-base", type=int, default=1, choices=(0, 1),
                        help="manual element that maps to PCCC element 0 (probe tells; default 1)")
    parser.add_argument("--max-bytes", type=int, default=236,
                        help="largest read reply, bytes (default 236 = whole-table reads; 0.0.2 - the card "
                             "may ignore element offsets, so chunked reads are avoided)")
    parser.add_argument("--timeout", type=float, default=10.0, help="reply timeout, s (default 10)")
    parser.add_argument("--lsap-control", type=lambda s: int(s, 0), default=0x05, help="CSP LSAP control byte (0x05)")
    parser.add_argument("--interval", type=float, default=0.1, help="minimum spacing between requests, s")
    parser.add_argument("--tier", type=int, default=0, choices=(0, 1, 2, 3),
                        help="highest write tier allowed this run (default 0 = read only)")
    parser.add_argument("--execute", action="store_true", help="really write (default: dry run)")
    parser.add_argument("--confirm", help="non-interactive confirmation: the meter IP")
    parser.add_argument("--json", action="store_true", help="JSON output where supported")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)
    # Write options are also accepted AFTER the sub-command (default SUPPRESS
    # keeps the global value when they are not repeated there).
    write_opts = argparse.ArgumentParser(add_help=False)
    write_opts.add_argument("--tier", type=int, choices=(0, 1, 2, 3), default=argparse.SUPPRESS)
    write_opts.add_argument("--execute", action="store_true", default=argparse.SUPPRESS)
    write_opts.add_argument("--confirm", default=argparse.SUPPRESS)

    sub.add_parser("probe", help="read-only discovery of one meter").set_defaults(func=cmd_probe)
    sub.add_parser("tables", help="list the data tables").set_defaults(func=cmd_tables)
    p = sub.add_parser("schema", help="fields of one table")
    p.add_argument("table")
    p.set_defaults(func=cmd_schema)
    p = sub.add_parser("read", help="read and decode tables")
    p.add_argument("tables", nargs="+")
    p.add_argument("--raw", action="store_true", help="also show raw element values")
    p.add_argument("--reserved", action="store_true", help="include reserved words")
    p.set_defaults(func=cmd_read)
    p = sub.add_parser("dump", help="all readable tables to JSON")
    p.add_argument("--out", help="output file (default: stdout)")
    p.set_defaults(func=cmd_dump)
    p = sub.add_parser("watch", help="repeated reads of one table")
    p.add_argument("table")
    p.add_argument("--every", type=float, default=5.0)
    p.add_argument("--count", type=int, default=0, help="0 = until Ctrl+C")
    p.add_argument("--fields", type=int, default=8, help="values per line")
    p.set_defaults(func=cmd_watch)
    p = sub.add_parser("meters", help="F14 + N30 of several meters in parallel")
    p.add_argument("--ips", help="comma-separated (default: the five site meters)")
    p.set_defaults(func=cmd_meters)
    # --- 0.0.2 Phase 0 read-only diagnostics -------------------------------------------------
    p = sub.add_parser("inventory", help="MAC, PT/CT, oscillograph type, FRN, clock of all meters (read only)")
    p.add_argument("--ips", help="comma-separated (default: --ip, else the five site meters)")
    p.add_argument("--registry", help="registry JSON (default <state dir>/meters.json)")
    p.add_argument("--http-timeout", type=float, default=8.0)
    p.set_defaults(func=cmd_inventory)
    p = sub.add_parser("offsets", help="is the PCCC element offset honoured? (read only)")
    p.set_defaults(func=cmd_offsets)
    p = sub.add_parser("websnap", help="save web pages 0-10 of every meter (read only)")
    p.add_argument("--ips")
    p.add_argument("--out", default="websnap")
    p.add_argument("--http-timeout", type=float, default=8.0)
    p.set_defaults(func=cmd_websnap)
    p = sub.add_parser("bench", help="web pages vs. CSP tables timing (read only)")
    p.add_argument("--ips")
    p.add_argument("--cycles", type=int, default=5)
    p.add_argument("--pause", type=float, default=2.0, help="s between cycles")
    p.add_argument("--out", default="bench", help="folder for CSV/JSON/vszh5")
    p.add_argument("--http-timeout", type=float, default=8.0)
    p.set_defaults(func=cmd_bench)
    p = sub.add_parser("compare", help="direct reads vs. the monitor's web pages")
    p.add_argument("--pages", default="2,3,4,5")
    p.add_argument("--monitor-dir", help="folder of ab_power_meter_monitor.py")
    p.add_argument("--tolerance", type=float, default=0.05)
    p.set_defaults(func=cmd_compare)
    p = sub.add_parser("backup", help="save tables to JSON backups (no write)")
    p.add_argument("tables", nargs="+")
    p.set_defaults(func=cmd_backup)
    p = sub.add_parser("audit", help="show the audit log")
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(func=cmd_audit)
    sub.add_parser("commands", help="list named commands").set_defaults(func=cmd_commands)
    p = sub.add_parser("set", parents=[write_opts], help="change configuration fields (dry run unless --execute)")
    p.add_argument("table", choices=["N11", "N12", "N31", "n11", "n12", "n31"])
    p.add_argument("assignments", nargs="+", metavar="key=value")
    p.set_defaults(func=cmd_set)
    p = sub.add_parser("cmd", parents=[write_opts], help="run one named command (dry run unless --execute)")
    p.add_argument("name", choices=sorted(commands.COMMANDS))
    p.add_argument("argument", nargs="?", help="command data (channel, ISO time, kWh, relay action ...)")
    p.set_defaults(func=cmd_cmd)
    p = sub.add_parser("log", parents=[write_opts], help="select and read a log (writes N22, tier 1)")
    p.add_argument("kind", choices=["event", "minmax", "snapshot", "power"])
    p.add_argument("--count", type=int, default=10)
    p.add_argument("--reverse", action="store_true", help="newest first")
    p.add_argument("--first-param", type=int, default=1, help="Min/Max: first parameter id (Table B.22)")
    p.set_defaults(func=cmd_log)
    p = sub.add_parser("restore", parents=[write_opts], help="write a backup back (dry run unless --execute)")
    p.add_argument("file")
    p.set_defaults(func=cmd_restore)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        return int(args.func(args) or 0)
    except BrokenPipeError:                 # output piped into head/less that closed early
        sys.stderr.close()
        return 0
    except (CspError, PcccError, OSError) as exc:
        print("COMMUNICATION ERROR:", exc)
        return 4
    except (ValueError, KeyError, safety.SafetyError) as exc:
        print("ERROR:", exc)
        return 2
    except KeyboardInterrupt:
        return 130


# %% ===========================================================================
#    ENTRY POINT (Spyder: run with arguments, e.g. runfile(..., args="--ip x probe"))
# =============================================================================
if __name__ == "__main__":
    sys.exit(main())
