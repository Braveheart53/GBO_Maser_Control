#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Clock synchronisation of the Powermonitor II meters from an NTP-disciplined PC.

===============================================================================
 Title          : AB Power Meter Admin - clock sync (scheduled set_time)
 Filename       : ab_admin/clocksync.py
 Version        : 0.4.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-04
 Modified       : 2026-12-07
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : ab_admin.client, commands, safety
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against tests/ab_csp_emulator.py
===============================================================================

DESCRIPTION
-----------
The 1403-NENET card has no NTP / SNTP client (1403-IN005A: its only network
settings are IP, mask, gateway, port, Keep Alive and Inactivity Timeout).
The clock can be set only from the Display Module or with the N13 "Set Time
(DV6)" command (Table B.7).  This module turns that command into a time
service: a PC whose own clock follows NTP (Windows Time / chrony) measures
every meter's clock and corrects the ones that are off.

For each meter (meters in parallel, each independent):

1. MEASURE (read only): read F14 in one reply and take its time stamp
   (year ... hundredths); the PC reference is the MIDPOINT of the read's
   round trip, so the network delay cancels to first order:
       skew = t_meter - (t_send + t_reply) / 2
2. DECIDE: |skew| <= threshold (default 2 s) -> no write (no event-log
   entry, no wear); a meter that cannot be read is reported, not retried.
3. SET: plan set_time for a target instant T = now + lead (0.30 s, rounded
   to 1/100 s, the meter's resolution), sleep until T - (round trip / 2),
   execute (tier 1, password, lock, N30 status, audit).  The meter receives
   the value T at about T.
4. VERIFY (read only): measure the skew again and report before / after.

Every run appends one JSON line per meter to <state dir>/clocksync.jsonl
and an audit record.  Nothing is written when --execute is missing.

UNATTENDED USE (Task Scheduler / systemd timer)
-----------------------------------------------
``--unattended`` replaces the typed confirmation, so the run can work from
a scheduler; it still needs ``--execute`` and ``--tier 1``, and the unit
password from AB_ADMIN_PASSWORD (set in the scheduled task / service
environment of a locked-down account, never on the command line).
Meters that do not answer (not yet connected) are skipped; the exit code is
0 when every reachable meter is within the threshold after the run.

ACCURACY
--------
About +-(network jitter + meter update interval): tens of milliseconds on
the site LAN (CSP round trip measured 2026-12-03: 0.06 - 0.14 s).  The F14
time stamp belongs to the latest metering update (28 - 90 ms cycle,
1403-IN001A Filter Mode), so a residual skew of ~0.1 s is normal and is
below the default threshold on purpose.

REVISION HISTORY
----------------
0.3.0  2026-12-04  First version (user request: automatic clock setting).
0.4.0  2026-12-07  Per-meter settings (registry): clock_sync False -> never written
                   (operator decision 2026-12-06: .54 not yet); clock_trim_s added to the
                   written time.  .51 sat 1.09 ... 1.56 s behind after the 2026-12-04 set
                   (the meter keeps whole seconds / applies late): the result reports
                   'suggested_trim_s' = -(skew after) so it can be stored with
                   'meter-settings --clock-trim'.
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
import time
from typing import Any, Callable, Dict, List, Optional, Sequence

from . import codec, commands, registry, safety
from .client import MeterAdminClient

__version__ = "0.4.0"

#: Default threshold: meters within +-2 s are left alone.
DEFAULT_THRESHOLD_S = 2.0
#: Time between planning and the write instant (s).
LEAD_S = 0.30


# %% ===========================================================================
#    TIME HELPERS
# =============================================================================
def pc_time(epoch: float, clock: str = "local") -> datetime.datetime:
    """Naive datetime of a Unix time in the chosen clock ('local' or 'utc')."""
    if clock == "utc":
        return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).replace(tzinfo=None)
    if clock != "local":
        raise ValueError("clock must be 'local' or 'utc'")
    return datetime.datetime.fromtimestamp(epoch)


def meter_time(raw: Sequence[Any]) -> Optional[datetime.datetime]:
    """F14 elements 1-4 -> datetime (None for an invalid / zero stamp)."""
    d = codec.decode_timestamp([int(v) for v in raw[0:4]])
    try:
        return datetime.datetime(int(d["year"]), int(d["month"]), int(d["day"]), int(d["hour"]),
                                 int(d["minute"]), int(d["second"]), int(d["hundredths"]) * 10000)
    except (ValueError, TypeError):
        return None


def measure(meter: MeterAdminClient, clock: str = "local") -> Dict[str, Any]:
    """Skew of one meter (READ ONLY): meter time minus the PC time at the read's midpoint."""
    t0 = time.time()
    raw = meter.read_raw("F14")                       # one reply (116 B)
    t1 = time.time()
    m = meter_time(raw)
    ref = pc_time((t0 + t1) / 2.0, clock)
    out: Dict[str, Any] = {"pc_time": ref.isoformat(sep=" ", timespec="milliseconds"), "rtt_s": t1 - t0}
    if m is None:
        out.update(meter_time=None, skew_s=None)
    else:
        out.update(meter_time=m.isoformat(sep=" ", timespec="milliseconds"), skew_s=(m - ref).total_seconds())
    return out


def skew_text(skew: Optional[float]) -> str:
    """'+0.07 s', '-9 h 31 min 6 s', '-1434 d 2 h' ... (display only)."""
    if skew is None:
        return "invalid meter clock"
    sign = "-" if skew < 0 else "+"
    a = abs(skew)
    if a < 60:
        return "{0}{1:.2f} s".format(sign, a)
    d, rem = divmod(int(round(a)), 86400)
    h, rem = divmod(rem, 3600)
    mi, s = divmod(rem, 60)
    if d:
        return "{0}{1} d {2} h {3} min".format(sign, d, h, mi)
    return "{0}{1} h {2} min {3} s".format(sign, h, mi, s) if h else "{0}{1} min {2} s".format(sign, mi, s)


# %% ===========================================================================
#    ONE METER
# =============================================================================
def sync_meter(meter: MeterAdminClient, policy: Optional[safety.SafetyPolicy], password: Optional[int],
               threshold_s: float = DEFAULT_THRESHOLD_S, clock: str = "local", execute: bool = False,
               lead_s: float = LEAD_S, trim_s: Optional[float] = None) -> Dict[str, Any]:
    """Measure, decide, (set), verify one meter.  ``execute=False`` never writes."""
    rec: Dict[str, Any] = {"ip": meter.ip, "clock": clock, "threshold_s": threshold_s,
                           "run_local": datetime.datetime.now().isoformat(timespec="seconds")}
    before = measure(meter, clock)
    rec["before"] = before
    skew = before["skew_s"]
    trim = registry.clock_trim_s(meter.ip) if trim_s is None else float(trim_s)
    rec["trim_s"] = trim
    if skew is not None and abs(skew) <= threshold_s:
        rec["action"] = "ok (within threshold)"
        return rec
    if not registry.clock_sync_allowed(meter.ip):           # 0.4.0: operator excluded this meter
        rec["action"] = "excluded (clock_sync off)"
        return rec
    if not execute:
        rec["action"] = "would set (dry run)"
        return rec
    # target instant: now + lead, on the meter's 1/100 s grid; send it at T - one-way delay
    one_way = before["rtt_s"] / 2.0
    target_epoch = round((time.time() + lead_s) * 100.0) / 100.0
    plan = commands.plan_command(meter, "set_time", pc_time(target_epoch + trim, clock))
    wait = target_epoch - one_way - time.time()
    if wait > 0:
        time.sleep(wait)
    res = meter.execute(plan, policy, password)
    rec["set_to"] = pc_time(target_epoch + trim, clock).isoformat(sep=" ", timespec="milliseconds")
    rec["write"] = {"ok": res.ok, "message": res.message}
    if not res.ok:
        rec["action"] = "SET FAILED"
        return rec
    time.sleep(0.2)
    rec["after"] = measure(meter, clock)
    after = rec["after"]["skew_s"]
    rec["action"] = "set" if after is not None and abs(after) <= threshold_s else "SET BUT STILL OFF"
    if after is not None:
        rec["suggested_trim_s"] = round(trim - after, 2)     # store with meter-settings --clock-trim
    return rec


# %% ===========================================================================
#    MANY METERS
# =============================================================================
def run(ips: Sequence[str], factory: Callable[[str], MeterAdminClient], policy: Optional[safety.SafetyPolicy],
        password: Optional[int], threshold_s: float = DEFAULT_THRESHOLD_S, clock: str = "local",
        execute: bool = False, log_path: Optional[str] = None,
        trim_s: Optional[float] = None) -> List[Dict[str, Any]]:
    """sync_meter() for every meter in parallel; unreachable meters are reported, not fatal."""
    def one(ip: str) -> Dict[str, Any]:
        try:
            with factory(ip) as meter:
                return sync_meter(meter, policy, password, threshold_s, clock, execute, trim_s=trim_s)
        except Exception as exc:                          # noqa: BLE001 - per meter
            return {"ip": ip, "action": "not reachable", "error": "{0}: {1}".format(type(exc).__name__, exc),
                    "run_local": datetime.datetime.now().isoformat(timespec="seconds")}

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(ips))) as pool:
        results = list(pool.map(one, ips))
    path = log_path or os.path.join(safety.state_dir(), "clocksync.jsonl")
    with open(path, "a", encoding="utf-8") as fh:
        for r in results:
            fh.write(json.dumps(r, default=str) + "\n")
    if execute:
        safety.audit("clocksync", clock=clock, threshold_s=threshold_s,
                     results={r["ip"]: r["action"] for r in results})
    return results


def exit_code(results: Sequence[Dict[str, Any]]) -> int:
    """0 all reachable meters in sync (or dry run ok); 3 a write failed or a meter is still off."""
    bad = [r for r in results if r["action"] in ("SET FAILED", "SET BUT STILL OFF")]
    return 3 if bad else 0
