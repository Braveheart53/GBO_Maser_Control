#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Oscillograph (waveform) capture of the Powermonitor II and .vszh5 recording.

===============================================================================
 Title          : AB Power Meter Admin - waveform recorder
 Filename       : ab_admin/waveform.py
 Version        : 0.3.1 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-04
 Modified       : 2026-12-04
 Language       : Python 3.7 - 3.12
 Requires       : numpy; h5py + vszh5_writer 0.0.32 (recording); ab_admin
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against tests/ab_csp_emulator.py
                  (oscillograph model); NOT yet on a real 1403-MM
===============================================================================

DESCRIPTION
-----------
The Powermonitor II records TRIGGERED SNAPSHOTS, not a continuous waveform
(1403-IN005A Tables B.29/B.30 and the N30 note "for PC application"):

1. trigger            N13 command word 1 bit 4 (capture #1) or bit 14 (#2)
2. wait until ready   N30 element 35 (General Purpose Status) bit 0 / bit 3
3. select a channel   N13 command word 2 bit 1, element 4 = channel 1-17
4. read N29 again and again: every read returns one block of 48 points of
   the selected channel (header: time stamp, channel, data count,
   chronological reference, block number, actual channel); after the last
   block of a channel the next read continues with the next channel
5. release the hold   N13 command word 1 bit 3 (#1) or bit 13 (#2) - ALWAYS,
                      also after an error or Abort (try / finally)

Steps 1, 3 and 5 are N13 COMMAND WRITES (tier 1, unit password); every
one goes through MeterAdminClient.execute (policy, lock, N30 status, audit).

Oscillograph type (N11 1.22, firmware >= V3.00):
    0  V2.10-compatible: two 12-cycle oscillograms, Ch-A (N29 channel 8) and
       Ch-B (channel 9), whose sources are N11 1.28 / 1.29 (both meters on
       2026-12-03: Ch-A = L1 voltage, Ch-B = L1 current, 3 pretrigger
       cycles); 432 points = 12 cycles x 36 points -> fs = 36 x f_line
    1/2  10.8 kHz, 1 / 2 captures   3/4  5.4 kHz   5/6  2.7 kHz
       capture #1 = channels 1-7 (V1 I1 V2 I2 V3 I3 I4), #2 = 11-17
Changing the type is a tier-2 write of N11 (admin "set N11
oscillograph_type=1"), never done by this module.

SCALING (Table B.29 equation)
-----------------------------
    x = c * sqrt(2) * Xmax / 4095 * (primary / secondary)
    Xmax = 138 V if the PT secondary < 138 V else 399 V;
           1.42 A (1 A module) or 7.10 A (5 A module, options bit 3)

MEMORY
------
One capture is at most 7 x 3036 int16 counts (42 kB) + the scaled float64
copy; captures are appended to the .vszh5 session file and dropped from
RAM (Recorder keeps only the newest capture for the live plot).

REVISION HISTORY
----------------
0.2.0  2026-12-04  First version (Phase 3 of plan v0.0.5).
0.3.1  2026-12-04  Capture-level lock per meter (no two recorders on one meter);
                   tier checked before the trigger.
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import datetime
import json
import math
import time
from typing import Any, Callable, Dict, List, Optional, Sequence

from . import codec, commands, safety
from .client import MeterAdminClient

__version__ = "0.3.1"

# %% ===========================================================================
#    CONSTANTS
# =============================================================================
POINTS_PER_BLOCK = 48
#: N29 channel number -> name.
CHANNELS: Dict[int, str] = {1: "V1", 2: "I1", 3: "V2", 4: "I2", 5: "V3", 6: "I3", 7: "I4", 8: "ChA", 9: "ChB",
                            11: "V1#2", 12: "I1#2", 13: "V2#2", 14: "I2#2", 15: "V3#2", 16: "I3#2", 17: "I4#2"}
#: N29 "actual channel" (element 9) and N11 1.28/1.29 source codes -> quantity.
ACTUAL: Dict[int, str] = {1: "V1", 2: "I1", 3: "V2", 4: "I2", 5: "V3", 6: "I3", 7: "I4"}
#: Oscillograph type -> (sample rate Hz or None for 12-cycle mode, captures).
OSC_TYPES: Dict[int, Any] = {0: (None, 1), 1: (10800.0, 1), 2: (10800.0, 2), 3: (5400.0, 1), 4: (5400.0, 2),
                             5: (2700.0, 1), 6: (2700.0, 2)}
GP_READY = {1: 0, 2: 3}                       # N30 el. 35 bit: capture #1 / #2 ready


# %% ===========================================================================
#    SETTINGS AND SCALING
# =============================================================================
def osc_settings(meter: MeterAdminClient, web_ratios: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    """Oscillograph settings, ratios and module ranges of one meter (READ ONLY)."""
    n11 = meter.read_table("N11").values
    n30 = meter.read_table("N30").values
    f14 = meter.read_table("F14").values
    val = lambda tbl, k: tbl[k].value if k in tbl else None    # noqa: E731
    ratios = dict(pt_primary=val(n11, "pt_primary"), pt_secondary=val(n11, "pt_secondary"),
                  ct_primary=val(n11, "ct_primary"), ct_secondary=val(n11, "ct_secondary"),
                  neutral_ct_primary=val(n11, "neutral_ct_primary"),
                  neutral_ct_secondary=val(n11, "neutral_ct_secondary"))
    if web_ratios:                                              # page-0 floats are exact (N11 truncates)
        ratios.update({k: v for k, v in web_ratios.items() if v})
    otype = int(val(n11, "oscillograph_type") or 0)
    options = int(val(n30, "options_bit_field") or 0)
    fs, captures = OSC_TYPES.get(otype, (None, 1))
    line_hz = float(val(f14, "last_cycle_frequency") or 60.0) or 60.0
    if otype == 0:
        channels = {8: ACTUAL.get(int(val(n11, "ch_a_12_cycle_oscillogram") or 1), "V1"),
                    9: ACTUAL.get(int(val(n11, "ch_b_12_cycle_oscillogram") or 2), "I1")}
        fs_eff = 36.0 * line_hz                                 # 432 points / 12 cycles (derived)
    else:
        channels = {ch: ACTUAL[ch] for ch in range(1, 8)}
        if captures == 2:
            channels.update({ch + 10: ACTUAL[ch] for ch in range(1, 8)})
        fs_eff = fs
    return {"ip": meter.ip, "oscillograph_type": otype, "type_text": n11["oscillograph_type"].text,
            "captures": captures, "fs_hz": fs_eff, "fs_derived": otype == 0, "line_hz": line_hz,
            "channels": channels, "ratios": ratios,
            "five_amp": bool(options & (1 << 3)), "one_amp": bool(options & (1 << 2)),
            "frn": val(n30, "master_module_frn"),
            "buffer": n11["oscillograph_buffer_type"].text if "oscillograph_buffer_type" in n11 else "",
            "pretrigger_cycles": val(n11, "pretrigger_cycles_12_cycle_oscillogram")}


def scale_factor(quantity: str, settings: Dict[str, Any]) -> float:
    """Primary units per count of one quantity (Table B.29 equation)."""
    r = settings["ratios"]
    if quantity.startswith("V"):
        sec = float(r["pt_secondary"] or 120.0)
        xmax = 138.0 if sec < 138.0 else 399.0
        return math.sqrt(2.0) * xmax / 4095.0 * float(r["pt_primary"]) / sec
    xmax = 1.42 if settings.get("one_amp") and not settings.get("five_amp") else 7.10
    if quantity == "I4":
        return math.sqrt(2.0) * xmax / 4095.0 * float(r["neutral_ct_primary"]) / float(r["neutral_ct_secondary"])
    return math.sqrt(2.0) * xmax / 4095.0 * float(r["ct_primary"]) / float(r["ct_secondary"])


def resolve_channels(spec: Sequence[Any], settings: Dict[str, Any]) -> List[int]:
    """Channel names / numbers -> N29 channel numbers available with this meter's type.

    "all"; numbers 1-17; "V1" ... "I4" (on type 0 they resolve to Ch-A / Ch-B
    when that oscillogram records the quantity); "ChA" / "ChB".
    """
    avail = settings["channels"]                              # channel -> quantity
    out: List[int] = []
    for item in spec:
        text = str(item).strip()
        if not text:
            continue
        if text.lower() == "all":
            out.extend(sorted(avail))
            continue
        if text.isdigit():
            ch = int(text)
        elif text.lower() in ("cha", "ch-a"):
            ch = 8
        elif text.lower() in ("chb", "ch-b"):
            ch = 9
        else:
            hits = [c for c, q in sorted(avail.items()) if q.upper() == text.upper() and c < 11]
            if not hits:
                raise ValueError("{0} is not recorded with oscillograph type {1} (available: {2})".format(
                    text, settings["oscillograph_type"],
                    ", ".join("{0}={1}".format(CHANNELS[c], q) for c, q in sorted(avail.items()))))
            ch = hits[0]
        if ch not in avail:
            raise ValueError("channel {0} not available with oscillograph type {1}".format(
                ch, settings["oscillograph_type"]))
        if ch not in out:
            out.append(ch)
    return out


def parse_interval(text: str) -> float:
    """'30s', '15m', '1h', '90' (seconds) -> seconds."""
    text = str(text).strip().lower()
    mult = {"s": 1.0, "m": 60.0, "h": 3600.0}.get(text[-1:], None)
    return float(text[:-1]) * mult if mult else float(text)


# %% ===========================================================================
#    ONE CAPTURE
# =============================================================================
class Capture:
    """One triggered capture: counts, scaled samples and time axis per channel."""

    def __init__(self, ip: str, settings: Dict[str, Any]) -> None:
        self.ip = ip
        self.settings = settings
        self.started_local = datetime.datetime.now().isoformat(timespec="milliseconds")
        self.meter_stamp = ""
        self.chrono_ref: Optional[int] = None
        self.channels: Dict[str, Dict[str, Any]] = {}          # name -> {counts, scaled, unit, quantity, ...}

    def as_meta(self) -> Dict[str, Any]:
        """JSON-able description (no samples)."""
        return {"ip": self.ip, "started_local": self.started_local, "meter_stamp": self.meter_stamp,
                "chrono_ref": self.chrono_ref, "fs_hz": self.settings["fs_hz"],
                "fs_derived": self.settings["fs_derived"], "type": self.settings["oscillograph_type"],
                "ratios": self.settings["ratios"],
                "channels": {k: {kk: vv for kk, vv in v.items() if kk not in ("counts", "scaled")}
                             for k, v in self.channels.items()}}


def _command(meter: MeterAdminClient, policy: safety.SafetyPolicy, password: Optional[int], name: str,
             argument: Any = None) -> None:
    """Plan + execute one N13 command; raise on any failure."""
    plan = commands.plan_command(meter, name, argument)
    res = meter.execute(plan, policy, password)
    if not res.ok:
        raise RuntimeError("{0} failed: {1}".format(name, res.message))


def wait_ready(meter: MeterAdminClient, capture_no: int = 1, timeout_s: float = 5.0) -> bool:
    """Poll N30 element 35 until the capture is ready (manual: up to 1.2 s)."""
    bit = GP_READY[capture_no]
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        gp = int(meter.read_raw("N30")[34])                   # whole-table read (one reply)
        if gp & (1 << bit):
            return True
        time.sleep(0.2)
    return False


def read_channel(meter: MeterAdminClient, channel: int,
                 on_block: Optional[Callable[[int, List[int], int, int], None]] = None,
                 should_stop: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """Read every block of the SELECTED channel from N29 (read only).

    ``on_block(channel, points_so_far, block_no, n_blocks)`` is called after
    each 48-point block (live display).
    """
    points: List[int] = []
    header: Dict[str, Any] = {}
    n_blocks = None
    for _guard in range(80):                                  # at most 64 blocks per channel
        if should_stop and should_stop():
            raise InterruptedError("aborted")
        raw = meter.read_raw("N29")                           # 63 words, one reply
        ch, count, chrono, block, actual = (int(raw[4]), int(raw[5]), int(raw[6]), int(raw[7]), int(raw[8]))
        if ch != channel:                                     # moved on: the channel is complete
            break
        if not header:
            header = {"stamp": codec.decode_timestamp(raw[0:4])["iso"], "count": count, "chrono_ref": chrono,
                      "actual": actual}
            n_blocks = int(math.ceil(count / float(POINTS_PER_BLOCK))) if count else 0
        need = count - len(points)
        points.extend(int(v) for v in raw[9:9 + min(POINTS_PER_BLOCK, max(0, need))])
        if on_block:
            on_block(channel, points, block, n_blocks or 0)
        if n_blocks is not None and (block >= n_blocks or len(points) >= count):
            break
    header["points"] = points
    return header


def capture(meter: MeterAdminClient, policy: safety.SafetyPolicy, password: Optional[int],
            channels: Sequence[int], settings: Optional[Dict[str, Any]] = None, trigger: bool = True,
            capture_no: int = 1, ready_timeout_s: float = 5.0,
            on_block: Optional[Callable[[int, List[int], int, int], None]] = None,
            should_stop: Optional[Callable[[], bool]] = None) -> Capture:
    """Trigger (optional), wait, read the chosen channels, ALWAYS release the hold.

    Writes: trigger, one channel select per channel, release (all tier 1, N13).
    """
    import numpy as np
    settings = settings or osc_settings(meter)
    unknown = [c for c in channels if c not in settings["channels"]]
    if unknown:
        raise ValueError("channel(s) {0} not available with oscillograph type {1} (available {2})".format(
            unknown, settings["oscillograph_type"], sorted(settings["channels"])))
    cap = Capture(meter.ip, settings)
    trigger_cmd = "trigger_osc_1" if capture_no == 1 else "trigger_osc_2"
    release_cmd = "clear_osc_hold_1" if capture_no == 1 else "clear_osc_hold_2"
    policy.check(1)                                       # refuse before anything is sent
    # 0.3.1: one capture per meter at a time, across processes (CLI, GUI, scheduler):
    # a second recorder would interleave channel selects and N29 reads.
    with safety.meter_lock(meter.ip + "_osc"):
        try:
            if trigger:
                _command(meter, policy, password, trigger_cmd)
            if not wait_ready(meter, capture_no, ready_timeout_s):
                raise TimeoutError("capture #{0} not ready within {1} s".format(capture_no, ready_timeout_s))
            for ch in channels:
                if should_stop and should_stop():
                    raise InterruptedError("aborted")
                _command(meter, policy, password, "oscillograph_channel", ch)
                got = read_channel(meter, ch, on_block, should_stop)
                quantity = ACTUAL.get(got.get("actual") or 0, settings["channels"][ch])
                k = scale_factor(quantity, settings)
                counts = np.asarray(got["points"], dtype=np.int16)
                fs = float(settings["fs_hz"] or 1.0)
                cap.meter_stamp = cap.meter_stamp or got.get("stamp", "")
                cap.chrono_ref = got.get("chrono_ref", cap.chrono_ref)
                cap.channels[CHANNELS.get(ch, str(ch))] = {
                    "channel": ch, "quantity": quantity, "unit": "V" if quantity.startswith("V") else "A",
                    "scale_per_count": k, "count": int(got.get("count", len(counts))), "fs_hz": fs,
                    "counts": counts, "scaled": counts.astype(np.float64) * k}
        finally:
            try:                                                  # release even after errors / abort
                _command(meter, policy, password, release_cmd)
            except Exception as exc:                              # noqa: BLE001 - reported, not hidden
                safety.audit("osc-release-failed", ip=meter.ip, error=str(exc))
                raise
    return cap


# %% ===========================================================================
#    RECORDING (.vszh5)
# =============================================================================
def append_vszh5(path: str, cap: Capture, index: Optional[int] = None) -> str:
    """Append one capture to a .vszh5 session file and rebuild its pages.

    Returns the capture tag c<NNN> (numbered on from the captures already in
    the file).  Datasets per capture: c<NNN>_t_<channel> (s), c<NNN>_<channel> (V or A, primary),
    c<NNN>_<channel>_counts (raw).  One page per capture: voltages and
    currents in two panels.  Capture descriptions live in the file's
    append metadata ("captures", JSON) - nothing is kept in RAM.
    """
    import numpy as np
    import vszh5_writer as vw
    with vw.VeuszAppender(path) as app:
        listing = json.loads(app.get_meta("captures") or "[]")
        tag = "c{0:03d}".format(len(listing) + 1)             # continues an existing file (index ignored)
        for name, ch in cap.channels.items():
            n = len(ch["counts"])
            if not app.has(tag + "_t_" + name):
                app.create_1d(tag + "_t_" + name, np.arange(n, dtype=np.float64) / ch["fs_hz"])
            app.create_1d("{0}_{1}".format(tag, name), ch["scaled"])
            app.create_1d("{0}_{1}_counts".format(tag, name), ch["counts"].astype(np.float64))
        meta = cap.as_meta()
        meta["tag"] = tag
        listing.append(meta)
        app.set_meta("captures", json.dumps(listing, default=str))
        doc = vw.VszDoc(generator="ab_admin.waveform {0}".format(__version__))
        for m in listing:
            volts = [vw.Trace(m["tag"] + "_t_" + n, "{0}_{1}".format(m["tag"], n), label=n)
                     for n, c in m["channels"].items() if c["unit"] == "V"]
            amps = [vw.Trace(m["tag"] + "_t_" + n, "{0}_{1}".format(m["tag"], n), label=n)
                    for n, c in m["channels"].items() if c["unit"] == "A"]
            panels = [vw.Panel(traces=t, xlabel="Time (s)", ylabel=u, title=u)
                      for t, u in ((volts, "Voltage (V, primary)"), (amps, "Current (A, primary)")) if t]
            notes = ("Meter {ip}  capture {tag}  meter time {meter_stamp}  PC time {started_local}\n"
                     "fs {fs_hz} Hz{derived}  oscillograph type {type}  chronological ref {chrono_ref}\n"
                     "ratios {ratios}").format(derived=" (derived: 36 x f_line)" if m["fs_derived"] else "", **m)
            vw.grid_page(doc, "{0}_{1}".format(m["tag"], m["ip"].replace(".", "_")), panels,
                         title="{0} {1} {2}".format(m["ip"], m["tag"], m["meter_stamp"]), columns=1,
                         notes=notes)
        app.set_document(doc.text())
    return tag


# %% ===========================================================================
#    SCHEDULED RECORDING
# =============================================================================
def schedule_times(start: Optional[datetime.datetime], every_s: float, count: int,
                   until: Optional[datetime.datetime] = None) -> List[datetime.datetime]:
    """Capture times: now/start, then every ``every_s`` seconds, ``count`` times or until ``until``."""
    t0 = start or datetime.datetime.now()
    out = []
    n = 0
    while (count <= 0 or n < count) and (until is None or t0 + datetime.timedelta(seconds=n * every_s) <= until):
        out.append(t0 + datetime.timedelta(seconds=n * every_s))
        n += 1
        if count <= 0 and until is None:
            break                                              # guard: no endless list
    return out
