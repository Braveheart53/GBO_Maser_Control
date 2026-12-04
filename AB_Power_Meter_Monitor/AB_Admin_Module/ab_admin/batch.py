#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Multi-meter write sessions: snapshot first, one confirmation, restore / undo.

===============================================================================
 Title          : AB Power Meter Admin - batch sessions, snapshots and restore
 Filename       : ab_admin/batch.py
 Version        : 0.1.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-04
 Modified       : 2026-12-04
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : ab_admin.client, safety, commands, compare
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against tests/ab_csp_emulator.py
===============================================================================

DESCRIPTION
-----------
A WRITE SESSION applies the same change (a configuration change or an N13
command such as set_time) to a list of meters:

1. PREPARE (read only), every meter in parallel:
   * full state SNAPSHOT of the writable / reference tables
     (N11 device configuration, N12 communications, N16 energy, N30
     diagnostics, F14 time stamp = meter clock), saved under
     <state dir>/sessions/<session id>/<ip>.json, one backup per table in
     the ab_admin backup format so any table can be restored on its own;
   * WEB COMPARISON first (pages 2 and 3 vs. F14 / F15): a meter whose web
     page and data table disagree is not written (``skip_web_compare``
     needs a reason, which is audited);
   * the write PLAN of each meter.
2. ONE CONFIRMATION for the whole session (the CLI asks the operator to type
   "WRITE <n> METERS"); the unit password is asked ONCE (all site meters
   share it) and dropped after the session.
3. EXECUTE: meter after meter, stop at the first failure (or keep going on
   request).  set_time is re-planned at the moment of the write so every
   meter gets its own "now", and the meters are written in a parallel burst
   so their clocks agree.  Each write is still verified by ab_admin.client.
4. The session manifest (plans, results, snapshot files) is stored next to
   the snapshots.  ``plan_session_restore`` turns a session back into write
   plans (N11; N12 only at tier 3) - "undo last session".

SET_TIME CLOCK
--------------
``clock="local"`` (default) writes this PC's local wall time (the meters
display local time - .54 matched local time on 2026-12-03); ``"utc"``
writes UTC.

REVISION HISTORY
----------------
0.1.0  2026-12-04  First version (Phase 1, plan v0.0.5 section 0D items 4-5).
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import concurrent.futures
import datetime
import json
import os
from typing import Any, Callable, Dict, List, Optional, Sequence

from . import commands, compare, safety
from .client import MeterAdminClient

__version__ = "0.1.0"

#: Tables saved by a snapshot (read only).  N31 setpoints need a select write
#: per setpoint and are therefore NOT part of the automatic snapshot.
SNAPSHOT_TABLES = ("N11", "N12", "N16", "N30", "F14")
#: Tables a session restore may write back, and the tier each needs.
RESTORABLE = {"N11": 2, "N12": 3}

Factory = Callable[[str], MeterAdminClient]


# %% ===========================================================================
#    SESSIONS AND SNAPSHOTS
# =============================================================================
def sessions_dir() -> str:
    """<state dir>/sessions (created on demand)."""
    path = os.path.join(safety.state_dir(), "sessions")
    os.makedirs(path, exist_ok=True)
    return path


def new_session_id(label: str) -> str:
    """UTC time + short label, e.g. 20261204T153000Z_set_time."""
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return "{0}_{1}".format(stamp, "".join(c if c.isalnum() else "_" for c in label)[:40])


def snapshot(meter: MeterAdminClient, session: str) -> Dict[str, Any]:
    """Read every SNAPSHOT_TABLES table once and save it (read only).  Returns the record."""
    folder = os.path.join(sessions_dir(), session)
    os.makedirs(folder, exist_ok=True)
    record: Dict[str, Any] = {"ip": meter.ip, "saved_utc": safety.utc_iso(), "session": session, "tables": {}}
    for key in SNAPSHOT_TABLES:
        reading = meter.read_table(key)
        record["tables"][key] = {"ip": meter.ip, "table": key, "saved_utc": record["saved_utc"],
                                 "words": reading.raw, "decoded": {k: v.text for k, v in reading.values.items()},
                                 "tool": "ab_admin.batch " + __version__}
    stamp = record["tables"]["F14"]["decoded"].get("time_stamp", "")
    record["meter_clock"] = stamp
    path = os.path.join(folder, "{0}.json".format(meter.ip.replace(":", "_")))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=1, default=str)
    record["path"] = path
    return record


def list_sessions() -> List[Dict[str, Any]]:
    """Every stored session (newest first): id, meters, description, results."""
    out = []
    for name in sorted(os.listdir(sessions_dir()), reverse=True):
        manifest = os.path.join(sessions_dir(), name, "session.json")
        if os.path.isfile(manifest):
            with open(manifest, "r", encoding="utf-8") as fh:
                out.append(json.load(fh))
        elif os.path.isdir(os.path.join(sessions_dir(), name)):
            out.append({"session": name, "description": "(snapshot only)"})
    return out


def load_snapshot(session: str, ip: str) -> Dict[str, Any]:
    """The snapshot of one meter in one session."""
    with open(os.path.join(sessions_dir(), session, "{0}.json".format(ip.replace(":", "_"))), "r",
              encoding="utf-8") as fh:
        return json.load(fh)


# %% ===========================================================================
#    PLANNERS
# =============================================================================
def planner_set(table: str, changes: Dict[str, Any]) -> Callable[[MeterAdminClient], safety.WritePlan]:
    """Planner for a configuration change applied to every meter."""
    return lambda meter: meter.plan_table_write(table, dict(changes))


def set_time_value(clock: str = "local") -> datetime.datetime:
    """The time a set_time writes now: local wall time (default) or UTC."""
    if clock == "utc":
        return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, microsecond=0)
    if clock != "local":
        raise ValueError("clock must be 'local' or 'utc'")
    return datetime.datetime.now().replace(microsecond=0)


def planner_command(name: str, argument: Any = None, clock: str = "local"
                    ) -> Callable[[MeterAdminClient], safety.WritePlan]:
    """Planner for one N13 command; set_time takes the time at planning (re-planned at execution)."""
    def plan(meter: MeterAdminClient) -> safety.WritePlan:
        arg = argument
        if name == "set_time" and arg is None:
            arg = set_time_value(clock)
        return commands.plan_command(meter, name, arg)
    return plan


# %% ===========================================================================
#    SESSION: PREPARE -> CONFIRM -> EXECUTE
# =============================================================================
def prepare(ips: Sequence[str], factory: Factory, planner: Callable[[MeterAdminClient], safety.WritePlan],
            label: str, web_compare: bool = True, compare_tolerance: float = 0.05,
            monitor_dir: Optional[str] = None) -> Dict[str, Any]:
    """Snapshot, web comparison and plan for every meter (READ ONLY, meters in parallel)."""
    session = new_session_id(label)

    def one(ip: str) -> Dict[str, Any]:
        entry: Dict[str, Any] = {"ip": ip}
        try:
            with factory(ip) as meter:
                entry["snapshot"] = snapshot(meter, session)["path"]
                if web_compare:
                    res = compare.compare_with_web(meter, pages=[2, 3], monitor_dir=monitor_dir,
                                                   rel_tol=compare_tolerance)
                    bad = [r for p in res.values() for r in p.get("rows", []) if r["verdict"] == "DIFFERENT"]
                    errors = [p["error"] for p in res.values() if p.get("error")]
                    entry["web_compare"] = {"different": len(bad), "errors": errors,
                                            "matched": sum(len(p.get("rows", [])) for p in res.values())}
                    if bad or errors or not entry["web_compare"]["matched"]:
                        entry["blocked"] = "web page and data table disagree or web unreachable"
                entry["plan"] = planner(meter)
        except Exception as exc:                                   # noqa: BLE001 - report per meter
            entry["blocked"] = "{0}: {1}".format(type(exc).__name__, exc)
        return entry

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(ips))) as pool:
        entries = list(pool.map(one, ips))
    return {"session": session, "label": label, "entries": entries, "web_compare": web_compare}


def confirmation_phrase(prepared: Dict[str, Any]) -> str:
    """What the operator must type: WRITE <n> METERS."""
    n = sum(1 for e in prepared["entries"] if "plan" in e and not e.get("blocked"))
    return "WRITE {0} METER{1}".format(n, "" if n == 1 else "S")


def execute(prepared: Dict[str, Any], factory: Factory, policy: safety.SafetyPolicy,
            password: Optional[int], planner: Callable[[MeterAdminClient], safety.WritePlan],
            parallel: bool = False, continue_on_error: bool = False, reason: str = "") -> Dict[str, Any]:
    """Execute a prepared session.  Commands (set_time) are re-planned right before the write."""
    runnable = [e for e in prepared["entries"] if "plan" in e and not e.get("blocked")]
    results: Dict[str, Any] = {}

    def run(entry: Dict[str, Any]) -> Dict[str, Any]:
        with factory(entry["ip"]) as meter:
            plan = entry["plan"]
            if plan.is_command:
                plan = planner(meter)                    # fresh "now" for set_time
            res = meter.execute(plan, policy, password)
            return {"ok": res.ok, "message": res.message, "backup": res.backup_path,
                    "changes": [{"name": c.name, "new": c.new} for c in plan.changes]}

    if parallel:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(runnable) or 1) as pool:
            futures = {pool.submit(run, e): e["ip"] for e in runnable}
            for fut in concurrent.futures.as_completed(futures):
                try:
                    results[futures[fut]] = fut.result()
                except Exception as exc:                  # noqa: BLE001
                    results[futures[fut]] = {"ok": False, "message": str(exc)}
    else:
        for entry in runnable:
            try:
                results[entry["ip"]] = run(entry)
            except Exception as exc:                      # noqa: BLE001
                results[entry["ip"]] = {"ok": False, "message": str(exc)}
            if not results[entry["ip"]]["ok"] and not continue_on_error:
                break
    manifest = {"session": prepared["session"], "description": prepared["label"], "saved_utc": safety.utc_iso(),
                "meters": [e["ip"] for e in prepared["entries"]],
                "blocked": {e["ip"]: e["blocked"] for e in prepared["entries"] if e.get("blocked")},
                "web_compare": prepared["web_compare"], "reason": reason,
                "results": results, "not_run": [e["ip"] for e in runnable if e["ip"] not in results]}
    with open(os.path.join(sessions_dir(), prepared["session"], "session.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1, default=str)
    safety.audit("session", **{k: v for k, v in manifest.items() if k != "results"},
                 ok={ip: r["ok"] for ip, r in results.items()})
    return manifest


# %% ===========================================================================
#    RESTORE / UNDO
# =============================================================================
def plan_session_restore(meter: MeterAdminClient, session: str, tables: Sequence[str] = ("N11",)
                         ) -> List[safety.WritePlan]:
    """Write plans that put ``tables`` of one meter back to the session snapshot.

    Only differing fields are written (ab_admin.client.plan_restore); a table
    that already matches gives no plan.  N12 (IP settings) needs tier 3.
    """
    snap = load_snapshot(session, meter.ip)
    plans = []
    for key in tables:
        if key not in RESTORABLE:
            raise ValueError("{0} cannot be restored (restorable: {1})".format(key, ", ".join(RESTORABLE)))
        plan = meter.plan_restore(snap["tables"][key])
        if plan.changes:
            plan.tier = max(plan.tier, RESTORABLE[key])
            plans.append(plan)
    return plans


def last_session_with_writes() -> Optional[str]:
    """Id of the newest session that wrote something ("undo last session")."""
    for s in list_sessions():
        if any(r.get("ok") for r in s.get("results", {}).values()):
            return s["session"]
    return None
