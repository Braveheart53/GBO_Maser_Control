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
 Version        : 0.5.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-07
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
    restore --session ID    (0.1.0) put N11 (or N12, tier 3) back to a session
            --undo-last     snapshot; --undo-last = newest session that wrote

MULTI-METER SESSIONS (0.1.0) - set / cmd with --ips A,B,... or --ips site
    Read only first: snapshot (N11 N12 N16 N30 F14) of every meter, web page
    vs. data table comparison, the plan.  Then ONE confirmation ("WRITE n
    METERS"), the password once, the writes (set_time: parallel burst, each
    meter its own "now", --clock local|utc), verification, session manifest.
    snapshot [--ips]        snapshot only (read only)
    sessions                list sessions
    wiring [--ips]          CT / PT polarity and phasing check (read only)

CLOCK SYNC (0.3.0) - the meters have no NTP client; this PC (on NTP) sets them
    clocksync [--ips site] [--threshold 2] [--clock local|utc]       dry run (read only)
    clocksync --tier 1 --execute                    type 'SYNC CLOCKS' to confirm
    clocksync --tier 1 --execute --unattended      scheduled task / systemd timer
    meter-settings --ips 10.16.130.54 --clock-sync off     never set this clock
    meter-settings --ips 10.16.130.51 --clock-trim 1.1     calibrated trim (s)
    Only meters off by more than the threshold are written; before / after
    skews go to <state dir>/clocksync.jsonl.  Templates: scheduling/.

WAVEFORMS (0.2.0) - tier 1 N13 commands (trigger, channel select, release)
    wave --ips A,B --channels V1,I1 --out w.vszh5            one capture now
    wave --channels all --every 15m --count 8 --start 02:00  scheduled
    wave ... --time-axis local                     pages with local date/time on x
    wave-axis w.vszh5 utc                          re-draw a recording (capture|local|utc)
    Type 0 meters record Ch-A / Ch-B 12-cycle oscillograms (V1 / I1 here);
    7 channels at up to 10.8 kHz need "set N11 oscillograph_type=1" (tier 2).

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
0.0.3  2026-12-03  Real-meter feedback: inventory MAC from the index page, ratios
                   from the web floats, clock skew in d/h/min; offsets prints
                   the element map and votes.
0.1.0  2026-12-04  Phase 1: multi-meter write sessions (snapshot, web compare
                   first, one confirmation, password once, set_time burst with
                   --clock local|utc), restore --session / --undo-last,
                   snapshot, sessions, wiring (read only, also in inventory).
0.2.0  2026-12-04  wave: oscillograph captures (manual or scheduled) of one or
                   more meters into a .vszh5 session file.
0.3.0  2026-12-04  clocksync: measure every meter's clock (read only), set only
                   those off by more than --threshold, write on the 1/100 s grid
                   at the right instant, verify; --unattended for schedulers.
0.4.0  2026-12-07  --element-base defaults to the measured value (site cards 0) and
                   every write re-checks it; --per-meter-passwords; probe uses the
                   single-element test; clocksync --trim + suggested trim;
                   meter-settings (clock sync on/off, trim, name); harmonics;
                   wave prints fs measured and the RMS check; Min/Max clamp note.
0.5.0  2026-12-07  wave --time-axis capture|local|utc; wave-axis FILE AXIS re-draws a recording;
                   wave prints the first-sample time (local and UTC).
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import datetime  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import time  # noqa: E402
from typing import Any, Dict, List, Optional, Sequence  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ab_admin import __version__ as PKG_VERSION  # noqa: E402
from ab_admin import batch, clocksync, commands, compare, diag, registry, safety, waveform  # noqa: E402
from ab_admin.client import MeterAdminClient, TableReading, read_meters  # noqa: E402
from ab_admin.schema_pm2 import TABLES, TIER_NAMES, get_table  # noqa: E402
from ab_admin.transport_csp import CspError, CspTransport, probe_ports  # noqa: E402
from ab_admin.pccc import PcccError  # noqa: E402

__version__ = "0.5.0"

#: The five site meters (names as used in the Grafana dashboard).
SITE_METERS: Dict[str, str] = registry.SITE_METERS   # 0.4.0: one list (ab_admin/registry.py)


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


def _passwords(args: argparse.Namespace, ips: Sequence[str]) -> Any:
    """One password for all meters, or a PasswordBook with --per-meter-passwords (0.4.0)."""
    return safety.get_passwords(list(ips), per_meter=bool(getattr(args, "per_meter_passwords", False)))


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
    password = _passwords(args, [plan.ip]) if get_table(plan.table_key).password_element else None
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
        best = meter.detect_element_base()             # 0.4.0: single-element test, saved per meter
        try:
            bases = compare.detect_element_base(meter)     # F14 plausibility (whole reads; may tie)
            for base in ("1", "0"):
                print("  F14 plausibility, element_base {0}: {1}/3 - {2}".format(
                    base, bases[base]["score"], "; ".join(bases[base]["notes"])))
        except Exception as exc:                          # noqa: BLE001 - informational only
            print("  F14 plausibility check failed: {0}".format(exc))
        if best is None:
            print("  ELEMENT NUMBERING UNCLEAR - writes will be refused; send this output for analysis.")
            return 2
        meter.element_base = best
        print("  -> element base {0} measured (offset 5 of N30 returned elements {1}); saved for {2}".format(
            best, "5-6" if best == 0 else "6-7", ip))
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
def _write_ips(args: argparse.Namespace) -> List[str]:
    """Targets of a write: --ips (comma list or 'site'), else --ip."""
    text = getattr(args, "ips", None) or args.ip
    if not text:
        raise SystemExit("--ip or --ips is required for a write")
    if text.strip().lower() == "site":
        return list(SITE_METERS)
    return [ip.strip() for ip in text.split(",") if ip.strip()]


def _run_session(args: argparse.Namespace, planner: Any, label: str, parallel: bool = False) -> int:
    """0.1.0 write path for one or many meters: snapshot + web compare + plan (read only),
    ONE confirmation, password once, execute, session manifest (undo with restore --undo-last)."""
    ips = _write_ips(args)
    skip = bool(getattr(args, "skip_web_compare", False))
    if skip and not getattr(args, "reason", ""):
        print("--skip-web-compare needs --reason \"...\" (it is written to the audit log).")
        return 2
    prepared = batch.prepare(ips, lambda ip: _client(args, ip), planner, label, web_compare=not skip)
    tiers = []
    for e in prepared["entries"]:
        print("=" * 78)
        print("{0} ({1})  snapshot: {2}".format(e["ip"], SITE_METERS.get(e["ip"], ""), e.get("snapshot", "-")))
        if e.get("web_compare"):
            print("  web compare: {0}".format(e["web_compare"]))
        if e.get("blocked"):
            print("  BLOCKED - not written: {0}".format(e["blocked"]))
            continue
        print(e["plan"].summary())
        tiers.append(e["plan"].tier)
    print("=" * 78)
    print("Session {0}: snapshots saved (read only) in {1}".format(prepared["session"], batch.sessions_dir()))
    if not tiers:
        print("Nothing to write.")
        return 1
    if not args.execute:
        print("DRY RUN - nothing was written.  Add --execute and --tier {0} to write.".format(max(tiers)))
        return 0
    policy = safety.SafetyPolicy(args.tier)
    try:
        policy.check(max(tiers))
    except safety.SafetyError as exc:
        print("REFUSED:", exc)
        return 2
    phrase = batch.confirmation_phrase(prepared)
    runnable = [e["ip"] for e in prepared["entries"] if not e.get("blocked")]
    if args.confirm:
        ok = args.confirm.strip() == phrase or (len(runnable) == 1 and args.confirm.strip() == runnable[0])
    elif sys.stdin.isatty():
        ok = input("Type '{0}' to write, anything else to cancel: ".format(phrase)).strip() == phrase
    else:
        print("Not a terminal: pass --confirm \"{0}\" to execute.".format(phrase))
        ok = False
    if not ok:
        print("Cancelled - nothing was written.")
        safety.audit("session-cancelled", session=prepared["session"], meters=runnable)
        return 1
    needs_pw = any(get_table(e["plan"].table_key).password_element for e in prepared["entries"] if "plan" in e)
    password = _passwords(args, [e["ip"] for e in prepared["entries"] if "plan" in e]) if needs_pw else None
    manifest = batch.execute(prepared, lambda ip: _client(args, ip), policy, password, planner, parallel=parallel,
                             continue_on_error=bool(getattr(args, "continue_on_error", False)),
                             reason=getattr(args, "reason", "") or "")
    password = None                                     # noqa: F841 - drop the reference
    for ip in [e["ip"] for e in prepared["entries"]]:
        r = manifest["results"].get(ip)
        print("{0:<15} {1}".format(ip, "not run" if r is None else ("OK  " if r["ok"] else "FAIL") + " " + r["message"]))
    if label.startswith("set_N11"):
        print("Undo: python ab_admin_cli.py restore --session {0} --tables N11 --execute --tier 2".format(
            prepared["session"]))
    elif label == "set_time":
        print("Clock written; the meter clocks before the write are in the session snapshots (F14).")
    return 0 if all(r["ok"] for r in manifest["results"].values()) and not manifest["not_run"] else 3


def cmd_set(args: argparse.Namespace) -> int:
    changes = _parse_assignments(args.assignments)
    return _run_session(args, batch.planner_set(args.table.upper(), changes), "set_" + args.table.upper())


def cmd_cmd(args: argparse.Namespace) -> int:
    argument = args.argument
    if args.name == "set_time" and argument:
        import datetime as _dt
        argument = _dt.datetime.fromisoformat(argument)
    return _run_session(args, batch.planner_command(args.name, argument, clock=args.clock), args.name,
                        parallel=(args.name == "set_time"))


def cmd_restore(args: argparse.Namespace) -> int:
    if args.file:                                       # 0.0.x: one backup file
        backup = safety.read_backup(args.file)
        with _client(args, backup["ip"]) as meter:
            return _run_plan(args, meter, meter.plan_restore(backup))
    session = args.session or (batch.last_session_with_writes() if args.undo_last else None)
    if not session:
        print("Give a backup file, --session <id> or --undo-last (see: sessions).")
        return 2
    tables = [t.strip().upper() for t in args.tables.split(",")]
    snap_ips = [os.path.splitext(f)[0].replace("_", ".") for f in os.listdir(os.path.join(batch.sessions_dir(), session))
                if f.endswith(".json") and f != "session.json"]
    ips = _write_ips(args) if (getattr(args, "ips", None) or args.ip) else snap_ips
    print("Restore session {0}, tables {1}, meters {2}".format(session, tables, ips))
    rc = 0
    for ip in ips:
        with _client(args, ip) as meter:
            plans = batch.plan_session_restore(meter, session, tables)
            if not plans:
                print("{0}: already equal to the snapshot - nothing to write.".format(ip))
                continue
            for plan in plans:
                rc = max(rc, _run_plan(args, meter, plan))
    return rc


def cmd_snapshot(args: argparse.Namespace) -> int:
    """Read-only snapshot of every meter (no write)."""
    session = batch.new_session_id("snapshot")
    for ip in _ips(args):
        try:
            with _client(args, ip) as meter:
                rec = batch.snapshot(meter, session)
            print("{0:<15} saved {1}  (meter clock {2})".format(ip, rec["path"], rec.get("meter_clock")))
        except Exception as exc:                        # noqa: BLE001
            print("{0:<15} FAILED {1}".format(ip, exc))
    return 0


def cmd_sessions(args: argparse.Namespace) -> int:
    for s in batch.list_sessions()[:args.limit]:
        res = s.get("results", {})
        print("{0}  {1:<14} meters {2}  ok {3}".format(s["session"], s.get("description", ""), s.get("meters", "-"),
                                                       {ip: r.get("ok") for ip, r in res.items()} or "-"))
    return 0


def cmd_wave(args: argparse.Namespace) -> int:
    """Oscillograph capture(s) of one or more meters -> .vszh5 (tier 1 command writes)."""
    import datetime as _dt
    import threading as _th
    ips = _ips(args)
    plan: Dict[str, Any] = {}
    for ip in ips:
        try:
            with _client(args, ip) as meter:
                st = waveform.osc_settings(meter)
            chans = waveform.resolve_channels(args.channels.split(","), st)
            plan[ip] = (st, chans)
            print("{0:<15} type {1} ({2}), fs {3}, channels {5}".format(
                ip, st["oscillograph_type"], st["type_text"], waveform.fs_text(st), "",
                ", ".join("{0}={1}".format(waveform.CHANNELS[c], st["channels"][c]) for c in chans)))
        except Exception as exc:                        # noqa: BLE001
            print("{0:<15} NOT USED: {1}".format(ip, exc))
    if not plan:
        return 1
    every = waveform.parse_interval(args.every) if args.every else 0.0
    start = None
    if args.start:
        hh, mm = (int(x) for x in args.start.split(":"))
        start = _dt.datetime.now().replace(hour=hh, minute=mm, second=0, microsecond=0)
        if start < _dt.datetime.now():
            start += _dt.timedelta(days=1)
    times = waveform.schedule_times(start, every or 1.0, args.count if every else 1)
    print("Captures at: {0}{1}".format(", ".join(t.strftime("%Y-%m-%d %H:%M:%S") for t in times[:6]),
                                         " ..." if len(times) > 6 else ""))
    print("Output: {0}".format(os.path.abspath(args.out)))
    print("Each capture writes N13 commands (tier 1): trigger, one channel select per channel, release.")
    if not args.execute:
        print("DRY RUN - nothing was written.  Add --execute --tier 1 to capture.")
        return 0
    policy = safety.SafetyPolicy(args.tier)
    try:
        policy.check(1)
    except safety.SafetyError as exc:
        print("REFUSED:", exc)
        return 2
    phrase = "CAPTURE {0} METER{1}".format(len(plan), "" if len(plan) == 1 else "S")
    ok = (args.confirm or "").strip() == phrase or (
        not args.confirm and sys.stdin.isatty() and input("Type '{0}': ".format(phrase)).strip() == phrase)
    if not ok:
        print("Cancelled.")
        return 1
    password = _passwords(args, list(plan))
    lock = _th.Lock()

    def one(ip: str) -> None:
        st, chans = plan[ip]
        with _client(args, ip) as meter:
            cap = waveform.capture(meter, policy, password, chans, st, capture_no=args.capture)
        with lock:
            tag = waveform.append_vszh5(args.out, cap, time_axis=args.time_axis)
            print("{0}  {1:<15} capture {2}: {3}; fs {4:.1f} Hz ({5:.1f} points/cycle); meter time {6}".format(
                _dt.datetime.now().strftime("%H:%M:%S"), ip, tag,
                ", ".join("{0} {1} pts".format(c["quantity"], len(c["counts"])) for c in cap.channels.values()),
                cap.settings["fs_hz"], cap.samples_per_cycle or 0.0, cap.meter_stamp))
            if cap.t0_epoch is not None:
                print("{0:<26}first sample {1} = {2} (PC/NTP time)".format(
                    "", waveform.iso_time(cap.t0_epoch, "local"), waveform.iso_time(cap.t0_epoch, "utc")))
            for c in cap.channels.values():
                if c.get("rms_ratio"):
                    print("{0:<26}{1} rms {2:.5g} {3} vs F14 {4:.5g} -> ratio {5:.3f}".format(
                        "", c["quantity"], c["rms"], c["unit"], c["f14_rms"], c["rms_ratio"]))
            for w in cap.warnings:
                print("{0:<26}WARNING: {1}".format("", w))

    try:
        for when in times:
            wait = (when - _dt.datetime.now()).total_seconds()
            if wait > 0:
                time.sleep(wait)
            workers = [_th.Thread(target=lambda i=ip: _safe(one, i), daemon=True) for ip in plan]
            for w in workers:
                w.start()
            for w in workers:
                w.join()
    except KeyboardInterrupt:
        print("Stopped by Ctrl+C (every running capture released its hold).")
    password = None                                     # noqa: F841
    return 0


def cmd_wave_axis(args: argparse.Namespace) -> int:
    """Change the time axis of an existing waveform recording (0.5.0)."""
    waveform.set_time_axis(args.file, args.axis)
    print("{0}: pages now use '{1}' ({2}).".format(args.file, args.axis, waveform.TIME_AXES[args.axis]))
    return 0


def _safe(func: Any, ip: str) -> None:
    """Run one meter's capture; report instead of raising (other meters go on)."""
    try:
        func(ip)
    except Exception as exc:                            # noqa: BLE001
        print("{0:<15} capture FAILED: {1}".format(ip, exc))


def cmd_clocksync(args: argparse.Namespace) -> int:
    """Measure every meter's clock; set only the ones off by more than --threshold (0.3.0)."""
    ips = _ips(args)
    policy, password = None, None
    if args.execute:
        policy = safety.SafetyPolicy(args.tier)
        try:
            policy.check(1)
        except safety.SafetyError as exc:
            print("REFUSED:", exc)
            return 2
        if args.unattended:
            if not os.environ.get(safety.ENV_PASSWORD):
                print("--unattended needs the unit password in {0} (scheduled-task / service "
                      "environment).".format(safety.ENV_PASSWORD))
                return 2
        else:
            phrase = "SYNC CLOCKS"
            ok = (args.confirm or "").strip() == phrase or (
                not args.confirm and sys.stdin.isatty() and
                input("Meters off by more than {0} s will be set to this PC's {1} time. Type '{2}': ".format(
                    args.threshold, args.clock, phrase)).strip() == phrase)
            if not ok:
                print("Cancelled - nothing was written.")
                return 1
        password = _passwords(args, ips)
    results = clocksync.run(ips, lambda ip: _client(args, ip), policy, password, args.threshold, args.clock,
                            execute=bool(args.execute), trim_s=args.trim)
    password = None                                     # noqa: F841
    if args.json:
        print(json.dumps(results, indent=2, default=str))
    else:
        rows = []
        for r in results:
            b, a = r.get("before", {}), r.get("after", {})
            rows.append((r["ip"], SITE_METERS.get(r["ip"], ""), b.get("meter_time", "") or "",
                         clocksync.skew_text(b.get("skew_s")) if b else "", r["action"],
                         clocksync.skew_text(a.get("skew_s")) if a else "",
                         "" if r.get("trim_s") in (None, 0, 0.0) else "{0:+.2f}".format(r["trim_s"]),
                         "" if r.get("suggested_trim_s") is None else "{0:+.2f}".format(r["suggested_trim_s"])))
        print(_table_text(rows, ["IP", "Name", "Meter clock", "Skew before", "Action", "Skew after", "Trim s",
                                 "Suggested trim s"]))
        for r in results:
            if r.get("suggested_trim_s") is not None and abs(r["suggested_trim_s"] - r.get("trim_s", 0.0)) > 0.2:
                print("  {0}: store the trim with  meter-settings --ips {0} --clock-trim {1:+.2f}".format(
                    r["ip"], r["suggested_trim_s"]))
        print("PC clock: {0} ({1}); threshold {2} s; log {3}".format(
            datetime.datetime.now().isoformat(sep=" ", timespec="seconds"), args.clock, args.threshold,
            os.path.join(safety.state_dir(), "clocksync.jsonl")))
        if not args.execute:
            print("DRY RUN - nothing was written.  Add --execute --tier 1 (and --unattended in a scheduled task).")
    return clocksync.exit_code(results)


def cmd_meter_settings(args: argparse.Namespace) -> int:
    """Show or change the per-meter settings in meters.json (0.4.0)."""
    ips = _ips(args)
    changes: Dict[str, Any] = {}
    if args.clock_sync:
        changes["clock_sync"] = args.clock_sync == "on"
    if args.clock_trim is not None:
        changes["clock_trim_s"] = float(args.clock_trim)
    if args.element_base_set is not None:
        changes["element_base"] = int(args.element_base_set)
        changes["element_base_checked"] = "set by operator " + safety.utc_iso()
    if args.name:
        changes["name"] = args.name
    rows = []
    for ip in ips:
        if changes:
            registry.update(ip, **changes)
            safety.audit("meter-settings", ip=ip, changes=changes)
        st = registry.settings(ip)
        rows.append((ip, registry.name(ip), st.get("element_base", "(0 default)"),
                     "on" if st.get("clock_sync", True) else "OFF", "{0:+.2f}".format(registry.clock_trim_s(ip)),
                     st.get("element_base_checked", "")))
    print(_table_text(rows, ["IP", "Name", "Element base", "Clock sync", "Clock trim s", "Base checked"]))
    print("Registry: {0}".format(registry.path()))
    return 0


def cmd_wiring(args: argparse.Namespace) -> int:
    """CT / PT wiring plausibility of every meter (read only)."""
    rc = 0
    for ip in _ips(args):
        try:
            res = diag.wiring_one(ip, lambda i: _client(args, i))
        except Exception as exc:                        # noqa: BLE001
            print("{0:<15} not reachable: {1}".format(ip, exc))
            continue
        if args.json:
            print(json.dumps(res, indent=2, default=str))
            continue
        print("{0} ({1}): {2}   rotation {3}, I unbalance {4:.1f} %, V unbalance {5:.2f} %".format(
            ip, SITE_METERS.get(ip, ""), res["verdict"], res["phase_rotation"], res["current_unbalance_pct"],
            res["voltage_unbalance_pct"]))
        rows = [(ph["phase"], _g(ph["P_W"] / 1e3), _g(ph["Q_var"] / 1e3), "{0:.1f}".format(ph["phi_deg"]),
                 ph["quadrant"], _g(ph["abs_pf"]), ph["lead_lag"], _g(ph["I_A"])) for ph in res["phases"]]
        print(_table_text(rows, ["Phase", "kW", "kvar", "phi deg", "Quadrant", "|PF|", "lead/lag", "A"]))
        for flag in res["flags"]:
            print("  - " + flag)
        rc = max(rc, 1 if res["flags"] else 0)
    print("Reference: 1403-IN001A Fig. 4.3 / Table 4.5 (signs), Fig. 2.5 (polarity); docs/plans/"
          "AB_GBT_051_CT_Wiring_Install_Troubleshoot_v0.0.1.pdf")
    return rc


def cmd_log(args: argparse.Namespace) -> int:
    log_id = {"event": 23, "minmax": 24, "snapshot": 54, "power": 59}[args.kind]
    with _client(args) as meter:
        plan = commands.plan_log_selection(meter, log_id, args.count, not args.reverse, args.first_param)
        print(plan.summary())
        if log_id == 24 and args.first_param + args.count - 1 > 84:
            print("note: Min/Max has parameters 1-84; record count reduced to {0}".format(85 - args.first_param))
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


def cmd_harmonics(args: argparse.Namespace) -> int:
    """Select the harmonic channel (N13, tier 1) and read F23-F28 (0.4.0)."""
    from ab_admin.schema_pm2 import HARMONIC_CHANNEL
    names = {v.lower().replace(" ", ""): k for k, v in HARMONIC_CHANNEL.items()}
    names.update({"v1": 1, "i1": 2, "v2": 3, "i2": 4, "v3": 5, "i3": 6, "i4": 7})
    text = str(args.channel).strip().lower().replace(" ", "")
    channel = int(text) if text.isdigit() else names.get(text)
    if channel not in HARMONIC_CHANNEL:
        print("channel must be 1-7 or one of: {0}".format(", ".join(HARMONIC_CHANNEL.values())))
        return 2
    policy = safety.SafetyPolicy(args.tier)
    try:
        policy.check(1)
    except safety.SafetyError as exc:
        print("REFUSED:", exc, "(selecting the channel is an N13 command: --tier 1)")
        return 2
    with _client(args) as meter:
        password = _passwords(args, [meter.ip])
        result, readings = commands.read_harmonics(meter, policy, password, channel)
        password = None                                 # noqa: F841
        if not result.ok:
            print("FAILED:", result.message)
            return 3
        for key, reading in readings.items():
            if args.json:
                print(json.dumps({key: reading.as_dict()}, default=str))
            else:
                _print_reading(reading)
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
    if text.strip().lower() == "site":
        return list(SITE_METERS)
    return [ip.strip() for ip in text.split(",") if ip.strip()]


def _g(value: Any) -> str:
    """Display-only short number ('' for None); stored values are never rounded."""
    return "" if value is None else "{0:.7g}".format(value)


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
                      _g(r.get("pt_ratio")), _g(r.get("ct_ratio")), r.get("n11_text", {}).get("oscillograph_type", ""),
                      n30.get("master_module_frn", ""), n30.get("device_id", ""), r.get("meter_clock", ""),
                      r.get("clock_skew_text", ""), r.get("wiring_text", "")[:40]))
        for msg in r.get("errors", []) + ([r["warning"]] if r.get("warning") else []):
            print("  {0}: {1}".format(r["ip"], msg))
    print(_table_text(table, ["IP", "Name", "Status", "MAC", "PT ratio", "CT ratio", "Oscillograph type",
                              "FRN", "Dev ID", "Meter clock", "Clock skew", "Wiring"]))
    print("Ratios from web page 0 floats when available (N11 integers truncate); full values in --json "
          "and the registry.")
    print("Registry: {0}".format(args.registry or os.path.join(safety.state_dir(), "meters.json")))
    return 0 if any(r["status"] != "not connected" for r in rows) else 1


def cmd_offsets(args: argparse.Namespace) -> int:
    """Element-offset and reply-size test of one meter (read only)."""
    with _client(args) as meter:
        res = diag.offset_test(meter)
    if args.json:
        print(json.dumps(res, indent=2, default=str))
        return 0
    print("{0}\n  offset honoured: {1}\n  {2}\n  votes: {3}\n  reply sizes: {4}\n  single-element read: {5}".format(
        res["ip"], res["offset_honoured"], res["verdict"], res["votes"], res["f40_reply_sizes"],
        res["single_read_stats_s"]))
    rows = [(r["element"], _g(r["whole"]), _g(r["single"]), ",".join(str(m) for m in r["matches"]) or "-")
            for r in res["element_map"]]
    print(_table_text(rows, ["Element k", "Whole-table value", "Single read at k", "Matches element(s)"]))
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
    parser.add_argument("--element-base", type=int, default=None, choices=(0, 1),
                        help="manual element that maps to PCCC element 0; default: the value measured for "
                             "the meter (registry), else 0 (site 1403-NENET cards). Writes always re-check it.")
    parser.add_argument("--per-meter-passwords", action="store_true",
                        help="ask one unit password per meter (or AB_ADMIN_PASSWORD_<ip_with_underscores>); "
                             "default: one password (AB_ADMIN_PASSWORD) for all meters")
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
    # 0.1.0: multi-meter write sessions
    session_opts = argparse.ArgumentParser(add_help=False)
    session_opts.add_argument("--ips", help="comma-separated meters, or 'site' for all five (default: --ip)")
    session_opts.add_argument("--skip-web-compare", action="store_true",
                              help="do not compare web page and data table before writing (needs --reason)")
    session_opts.add_argument("--reason", default="", help="why the web comparison is skipped (audited)")
    session_opts.add_argument("--continue-on-error", action="store_true",
                              help="keep writing the other meters after a failure")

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
    p = sub.add_parser("set", parents=[write_opts, session_opts],
                       help="change configuration fields on one or more meters (dry run unless --execute)")
    p.add_argument("table", choices=["N11", "N12", "N31", "n11", "n12", "n31"])
    p.add_argument("assignments", nargs="+", metavar="key=value")
    p.set_defaults(func=cmd_set)
    p = sub.add_parser("cmd", parents=[write_opts, session_opts],
                       help="run one named command on one or more meters (dry run unless --execute)")
    p.add_argument("name", choices=sorted(commands.COMMANDS))
    p.add_argument("argument", nargs="?", help="command data (channel, ISO time, kWh, relay action ...)")
    p.add_argument("--clock", choices=("local", "utc"), default="local",
                   help="set_time: this PC's local time (default) or UTC")
    p.set_defaults(func=cmd_cmd)
    p = sub.add_parser("snapshot", help="save N11, N12, N16, N30, F14 of every meter (read only)")
    p.add_argument("--ips")
    p.set_defaults(func=cmd_snapshot)
    p = sub.add_parser("sessions", help="list write sessions and snapshots")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_sessions)
    p = sub.add_parser("wave", parents=[write_opts],
                       help="oscillograph capture(s) -> .vszh5 (tier 1 N13 commands; dry run unless --execute)")
    p.add_argument("--ips", help="comma-separated (default: --ip)")
    p.add_argument("--channels", default="all", help="all | V1,I1,... | ChA,ChB | 1,2,... (default all)")
    p.add_argument("--out", default="waveforms.vszh5", help="session .vszh5 (appended)")
    p.add_argument("--every", help="schedule interval, e.g. 30s, 15m, 1h (default: one capture now)")
    p.add_argument("--count", type=int, default=1, help="number of scheduled captures")
    p.add_argument("--start", help="first capture at HH:MM (local; next occurrence)")
    p.add_argument("--capture", type=int, choices=(1, 2), default=1, help="capture #1 or #2 (2-capture types)")
    p.add_argument("--time-axis", choices=("capture", "local", "utc"), default=None,
                   help="x axis of the recording's pages: capture = seconds from the first sample, local = "
                        "local date/time (ISO 8601 with UTC offset in the label), utc = UTC "
                        "(default: the file's last choice, else capture). All three are always stored.")
    p.set_defaults(func=cmd_wave)
    p = sub.add_parser("wave-axis", help="re-draw an existing waveform recording with another time axis "
                                         "(no meter access)")
    p.add_argument("file", help="waveform .vszh5 recording")
    p.add_argument("axis", choices=("capture", "local", "utc"))
    p.set_defaults(func=cmd_wave_axis)
    p = sub.add_parser("clocksync", parents=[write_opts],
                       help="set the meter clocks from this (NTP-synchronised) PC when off by > threshold")
    p.add_argument("--ips", help="comma-separated or 'site' (default: --ip, else the five site meters)")
    p.add_argument("--threshold", type=float, default=clocksync.DEFAULT_THRESHOLD_S,
                   help="seconds; meters within +-threshold are not written (default 2)")
    p.add_argument("--clock", choices=("local", "utc"), default="local", help="time written (default local)")
    p.add_argument("--unattended", action="store_true",
                   help="no typed confirmation (scheduled task); password from AB_ADMIN_PASSWORD only")
    p.add_argument("--trim", type=float, default=None,
                   help="seconds added to the written time (default: the meter's stored clock trim, else 0)")
    p.set_defaults(func=cmd_clocksync)
    p = sub.add_parser("meter-settings", help="show / set per-meter settings (no meter access, no writes)")
    p.add_argument("--ips", help="comma-separated or 'site' (default: --ip, else the five site meters)")
    p.add_argument("--clock-sync", choices=("on", "off"), help="off: clocksync never writes this meter")
    p.add_argument("--clock-trim", type=float, help="seconds added to the time written by clocksync")
    p.add_argument("--element-base-set", type=int, choices=(0, 1), dest="element_base_set",
                   help="store an element base (normally measured by probe / before the first write)")
    p.add_argument("--name", help="display name")
    p.set_defaults(func=cmd_meter_settings)
    p = sub.add_parser("harmonics", parents=[write_opts],
                       help="select the harmonic channel (N13, tier 1) and read F23-F28")
    p.add_argument("channel", help="1-7 or V1 I1 V2 I2 V3 I3 I4")
    p.set_defaults(func=cmd_harmonics)
    p = sub.add_parser("wiring", help="CT / PT wiring plausibility (read only)")
    p.add_argument("--ips")
    p.set_defaults(func=cmd_wiring)
    p = sub.add_parser("log", parents=[write_opts], help="select and read a log (writes N22, tier 1)")
    p.add_argument("kind", choices=["event", "minmax", "snapshot", "power"])
    p.add_argument("--count", type=int, default=10)
    p.add_argument("--reverse", action="store_true", help="newest first")
    p.add_argument("--first-param", type=int, default=1, help="Min/Max: first parameter id (Table B.22)")
    p.set_defaults(func=cmd_log)
    p = sub.add_parser("restore", parents=[write_opts],
                       help="write a backup or a session snapshot back (dry run unless --execute)")
    p.add_argument("file", nargs="?", help="one backup file (0.0.x style)")
    p.add_argument("--session", help="session id (see: sessions)")
    p.add_argument("--undo-last", action="store_true", help="the newest session that wrote something")
    p.add_argument("--tables", default="N11", help="tables to restore: N11 (tier 2), N12 (tier 3)")
    p.add_argument("--ips", help="restrict to these meters (default: every meter of the session)")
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
