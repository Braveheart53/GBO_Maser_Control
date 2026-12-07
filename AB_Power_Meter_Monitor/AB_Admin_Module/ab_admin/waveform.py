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
 Version        : 0.6.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-04
 Modified       : 2026-12-07
 Language       : Python 3.7 - 3.12
 Requires       : numpy; h5py + vszh5_writer >= 0.0.33 (recording); ab_admin
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against tests/ab_csp_emulator.py
                  (oscillograph model) and on the real .51 / .54 (2026-12-06, type 0)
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
       cycles).  REAL DATA 2026-12-06 (.51 and .54): 2592 points per channel at
       184.9 samples per line cycle (about 11.09 kHz, 14 cycles) - NOT the
       36 points/cycle assumed before.  The sample rate is therefore MEASURED
       from the recorded voltage (zero crossings) x the F14 line frequency.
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
0.6.0  2026-12-07  Local / UTC pages: every major tick shows the whole ISO-8601 instant
                   (iso_axis.veusz_format, e.g. 2026-12-06T20:04:03.870000-05:00); the page
                   title marks the meter's own stamp as "meter clock" (the .54 clock runs
                   about 9.5 h behind, so it differs from the first-sample time).
0.5.0  2026-12-07  Time axis choice: capture time (s), local time or UTC.  Every capture
                   stores the PC (NTP) time of its first sample (trigger write time minus
                   the pretrigger cycles) and two date datasets (_t_local, _t_utc); the
                   meter's own stamp is kept as read.  set_time_axis() re-draws a file.
0.4.0  2026-12-07  First real captures: fs measured (samples/cycle x F14 frequency);
                   F14 read before/after every capture -> RMS cross-check per channel
                   and the meter clock at the trigger (stamp fallback, the .51 N29
                   stamp reads invalid); ratios from the registry web floats; release
                   only after an accepted trigger, a failed release is a warning;
                   dataset names follow the legend: c001_GBT_V1_V, c001_GBT_I1_A,
                   c001_GBT_t_s, c001_GBT_V1_counts.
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

from . import codec, commands, iso_axis, registry, safety
from .client import MeterAdminClient

__version__ = "0.6.0"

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
GP_READY = {1: 0, 2: 3}
#: Type 0 points per line cycle measured on .51 and .54 (2026-12-06); live display only -
#: recordings use the value measured on each capture.
TYPE0_SPC = 184.92                       # N30 el. 35 bit: capture #1 / #2 ready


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
    if web_ratios is None:                                      # 0.4.0: inventory web floats, if any
        try:
            web_ratios = registry.load()["meters"].get(meter.ip, {}).get("latest", {}).get("web_cfg") or {}
        except Exception:                                       # noqa: BLE001 - convenience only
            web_ratios = {}
    if web_ratios:                                              # page-0 floats are exact (N11 truncates)
        ratios.update({k: v for k, v in web_ratios.items() if v and k in ratios})
    otype = int(val(n11, "oscillograph_type") or 0)
    options = int(val(n30, "options_bit_field") or 0)
    fs, captures = OSC_TYPES.get(otype, (None, 1))
    line_hz = float(val(f14, "last_cycle_frequency") or 60.0) or 60.0
    if otype == 0:
        channels = {8: ACTUAL.get(int(val(n11, "ch_a_12_cycle_oscillogram") or 1), "V1"),
                    9: ACTUAL.get(int(val(n11, "ch_b_12_cycle_oscillogram") or 2), "I1")}
        fs_eff = None                                           # 0.4.0: measured from the capture
    else:
        channels = {ch: ACTUAL[ch] for ch in range(1, 8)}
        if captures == 2:
            channels.update({ch + 10: ACTUAL[ch] for ch in range(1, 8)})
        fs_eff = fs
    return {"ip": meter.ip, "oscillograph_type": otype, "type_text": n11["oscillograph_type"].text,
            "captures": captures, "fs_hz": fs_eff, "fs_derived": otype == 0, "line_hz": line_hz,
            "fs_nominal_hz": fs,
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


def fs_text(settings: Dict[str, Any]) -> str:
    """'10800 Hz' or 'measured at capture (type 0, about 185 x f_line)'."""
    if settings.get("fs_hz"):
        return "{0:.6g} Hz".format(settings["fs_hz"])
    return "measured at capture (type 0: about 185 points per line cycle)"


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


def samples_per_cycle(counts: Sequence[float]) -> Optional[float]:
    """Median samples between rising zero crossings (linear interpolation).

    None when fewer than 3 crossings are found (no usable sine).
    """
    import numpy as np
    x = np.asarray(counts, dtype=np.float64)
    if x.size < 8:
        return None
    x = x - x.mean()
    i = np.where((x[:-1] < 0) & (x[1:] >= 0))[0]
    if i.size < 3:
        return None
    pos = i + (-x[i]) / (x[i + 1] - x[i])
    return float(np.median(np.diff(pos)))


def rms(values: Sequence[float]) -> float:
    """RMS after removing the mean."""
    import numpy as np
    v = np.asarray(values, dtype=np.float64)
    return float(np.sqrt(np.mean((v - v.mean()) ** 2))) if v.size else float("nan")


#: F14 keys of the RMS value of each quantity (cross-check).
F14_RMS_KEYS: Dict[str, str] = {"V1": "l1_n_voltage", "V2": "l2_n_voltage", "V3": "l3_n_voltage",
                                "I1": "l1_current", "I2": "l2_current", "I3": "l3_current", "I4": "l4_current"}


#: Time-axis choices of the waveform display (0.5.0): key -> menu text.
TIME_AXES: Dict[str, str] = {"capture": "Capture time (s from the first sample)",
                             "local": "Local time (ISO 8601 with UTC offset)",
                             "utc": "UTC time"}


def c_first(meta: Dict[str, Any]) -> Dict[str, Any]:
    """First channel entry of a capture description ({} if none)."""
    return next(iter(meta.get("channels", {}).values()), {})


def iso_time(epoch: Optional[float], clock: str = "local") -> str:
    """'2026-12-06T20:04:00.123-05:00' (local) or '...Z' style +00:00 (utc); '' for None."""
    if epoch is None:
        return ""
    if clock == "utc":
        return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).isoformat(timespec="milliseconds")
    return datetime.datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="milliseconds")


def dataset_names(ip: str, tag: str, quantity: str, unit: str) -> Dict[str, str]:
    """Legend-style dataset names: c001_GBT_V1_V, c001_GBT_V1_counts, c001_GBT_t_s."""
    m = registry.short_name(ip)
    return {"data": "{0}_{1}_{2}_{3}".format(tag, m, quantity.replace("#", "n"), unit),
            "counts": "{0}_{1}_{2}_counts".format(tag, m, quantity.replace("#", "n")),
            "time": "{0}_{1}_t_s".format(tag, m),
            "time_local": "{0}_{1}_t_local".format(tag, m), "time_utc": "{0}_{1}_t_utc".format(tag, m)}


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
        self.stamp_source = "N29"
        self.meter_clock_at_trigger = ""
        self.f14_rms: Dict[str, float] = {}                     # quantity -> mean of F14 before/after
        self.line_hz: Optional[float] = None
        self.samples_per_cycle: Optional[float] = None
        self.warnings: List[str] = []
        self.name = registry.name(ip)
        self.trigger_epoch: Optional[float] = None              # 0.5.0: PC time of the accepted trigger
        self.t0_epoch: Optional[float] = None                   # PC time of sample 0 (pretrigger corrected)
        self.t0_method = ""

    def as_meta(self) -> Dict[str, Any]:
        """JSON-able description (no samples)."""
        return {"ip": self.ip, "name": self.name, "started_local": self.started_local,
                "meter_stamp": self.meter_stamp, "stamp_source": self.stamp_source,
                "meter_clock_at_trigger": self.meter_clock_at_trigger,
                "chrono_ref": self.chrono_ref, "fs_hz": self.settings["fs_hz"],
                "fs_derived": self.settings["fs_derived"], "fs_method": self.settings.get("fs_method", ""),
                "samples_per_cycle": self.samples_per_cycle, "line_hz": self.line_hz,
                "type": self.settings["oscillograph_type"], "warnings": self.warnings,
                "trigger_epoch": self.trigger_epoch, "t0_epoch": self.t0_epoch, "t0_method": self.t0_method,
                "t0_local": iso_time(self.t0_epoch, "local"), "t0_utc": iso_time(self.t0_epoch, "utc"),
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


def _mean(a: Optional[float], b: Optional[float]) -> Optional[float]:
    """Mean of the values that are not None (None if neither)."""
    vals = [float(v) for v in (a, b) if v is not None]
    return sum(vals) / len(vals) if vals else None


def _f14_snapshot(meter: MeterAdminClient) -> Dict[str, Any]:
    """F14 RMS values, frequency and clock (READ ONLY; {} on failure)."""
    try:
        v = meter.read_table("F14").values
    except Exception:                                       # noqa: BLE001 - cross-check is optional
        return {}
    out: Dict[str, Any] = {q: v[k].value for q, k in F14_RMS_KEYS.items() if k in v}
    out["hz"] = v["last_cycle_frequency"].value if "last_cycle_frequency" in v else None
    out["clock"] = v["time_stamp"].text if "time_stamp" in v else ""
    return out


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
    settings = dict(settings)                              # per-capture copy (fs is measured)
    cap.settings = settings
    trigger_cmd = "trigger_osc_1" if capture_no == 1 else "trigger_osc_2"
    release_cmd = "clear_osc_hold_1" if capture_no == 1 else "clear_osc_hold_2"
    policy.check(1)                                       # refuse before anything is sent
    f14_before = _f14_snapshot(meter)                     # read only: RMS + meter clock at the trigger
    cap.meter_clock_at_trigger = f14_before.get("clock", "")
    triggered = not trigger                               # reading an existing capture: release it too
    raw_channels: List[Any] = []
    # 0.3.1: one capture per meter at a time, across processes (CLI, GUI, scheduler):
    # a second recorder would interleave channel selects and N29 reads.
    with safety.meter_lock(meter.ip + "_osc"):
        try:
            if trigger:
                _command(meter, policy, password, trigger_cmd)
                triggered = True
                cap.trigger_epoch = meter.last_write_epoch        # 0.5.0: when the meter got the trigger
            if not wait_ready(meter, capture_no, ready_timeout_s):
                raise TimeoutError("capture #{0} not ready within {1} s".format(capture_no, ready_timeout_s))
            for ch in channels:
                if should_stop and should_stop():
                    raise InterruptedError("aborted")
                _command(meter, policy, password, "oscillograph_channel", ch)
                raw_channels.append((ch, read_channel(meter, ch, on_block, should_stop)))
        finally:
            if triggered:
                try:                                              # release even after errors / abort
                    _command(meter, policy, password, release_cmd)
                except Exception as exc:                          # noqa: BLE001 - reported, not hidden
                    safety.audit("osc-release-failed", ip=meter.ip, error=str(exc))
                    cap.warnings.append("release failed: {0} - the capture stays held until the next "
                                        "successful release (Display Module or a new capture)".format(exc))
    f14_after = _f14_snapshot(meter)
    # --- sample rate: measured on the first voltage channel (else the first channel) -------------
    line_hz = _mean(f14_before.get("hz"), f14_after.get("hz")) or settings.get("line_hz") or 60.0
    cap.line_hz = line_hz
    order = sorted(raw_channels, key=lambda item: 0 if settings["channels"][item[0]].startswith("V") else 1)
    spc = samples_per_cycle(order[0][1]["points"]) if order else None
    cap.samples_per_cycle = spc
    if spc and settings.get("fs_hz") is None:
        settings["fs_hz"], settings["fs_method"] = spc * line_hz, "measured: samples/cycle x F14 frequency"
    elif settings.get("fs_hz") is None:
        settings["fs_hz"], settings["fs_method"] = 36.0 * line_hz, "ASSUMED 36 x f_line (no sine found)"
        cap.warnings.append("sample rate not measurable (no clear sine) - time axis assumed")
    else:
        settings["fs_method"] = "manual (oscillograph type {0})".format(settings["oscillograph_type"])
        if spc:
            measured = spc * line_hz
            if abs(measured / settings["fs_hz"] - 1.0) > 0.03:
                cap.warnings.append("measured fs {0:.0f} Hz differs from the manual {1:.0f} Hz".format(
                    measured, settings["fs_hz"]))
    fs = float(settings["fs_hz"])
    if cap.trigger_epoch is not None:                     # 0.5.0: absolute time of sample 0
        pre = float(settings.get("pretrigger_cycles") or 0) if settings["oscillograph_type"] == 0 else 0.0
        cap.t0_epoch = cap.trigger_epoch - pre / float(line_hz)
        cap.t0_method = ("PC (NTP) time of the trigger command{0}".format(
            " minus {0:g} pretrigger cycles".format(pre) if pre else ""))
    for ch, got in raw_channels:
        quantity = ACTUAL.get(got.get("actual") or 0, settings["channels"][ch])
        k = scale_factor(quantity, settings)
        counts = np.asarray(got["points"], dtype=np.int16)
        scaled = counts.astype(np.float64) * k
        cap.meter_stamp = cap.meter_stamp or got.get("stamp", "")
        cap.chrono_ref = got.get("chrono_ref", cap.chrono_ref)
        ref = _mean(f14_before.get(quantity), f14_after.get(quantity))
        wave_rms = rms(scaled)
        cap.channels[CHANNELS.get(ch, str(ch))] = {
            "channel": ch, "quantity": quantity, "unit": "V" if quantity.startswith("V") else "A",
            "scale_per_count": k, "count": int(got.get("count", len(counts))), "fs_hz": fs,
            "rms": wave_rms, "f14_rms": ref,
            "rms_ratio": (wave_rms / ref) if ref else None,
            "counts": counts, "scaled": scaled}
    if not cap.meter_stamp or cap.meter_stamp.startswith("invalid"):
        cap.stamp_source = "F14 clock read just before the trigger (N29 stamp '{0}')".format(
            cap.meter_stamp or "missing")
        cap.meter_stamp = cap.meter_clock_at_trigger or cap.meter_stamp
    return cap


# %% ===========================================================================
#    RECORDING (.vszh5)
# =============================================================================
def append_vszh5(path: str, cap: Capture, index: Optional[int] = None, time_axis: Optional[str] = None) -> str:
    """Append one capture to a .vszh5 session file and rebuild its pages.

    Returns the capture tag c<NNN> (numbered on from the captures already in
    the file).  Datasets per capture (0.4.0, legend-style): c<NNN>_<meter>_t_s,
    c<NNN>_<meter>_<quantity>_<unit> (primary units), c<NNN>_<meter>_<quantity>_counts.
    0.5.0: also c<NNN>_<meter>_t_local and _t_utc (Veusz date datasets: the PC
    (NTP) time of every sample, local wall clock and UTC).  ``time_axis``
    ('capture', 'local', 'utc'; default: the file's last choice, else
    'capture') picks the x axis of the pages; set_time_axis() changes it later.  One page per capture: voltages and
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
            names = dataset_names(cap.ip, tag, ch["quantity"], ch["unit"])
            ch["dataset"], ch["counts_dataset"], ch["time_dataset"] = names["data"], names["counts"], names["time"]
            rel = np.arange(n, dtype=np.float64) / ch["fs_hz"]
            if not app.has(names["time"]):
                app.create_1d(names["time"], rel)
            if cap.t0_epoch is not None:
                if not app.has(names["time_local"]):
                    epochs = cap.t0_epoch + rel
                    app.create_date(names["time_local"], vw.epoch_to_veusz(epochs, vw.local_utc_offsets(epochs)))
                    app.create_date(names["time_utc"], vw.epoch_to_veusz(epochs))
                ch["time_local_dataset"], ch["time_utc_dataset"] = names["time_local"], names["time_utc"]
            app.create_1d(names["data"], ch["scaled"])
            app.create_1d(names["counts"], ch["counts"].astype(np.float64))
        meta = cap.as_meta()
        meta["tag"] = tag
        listing.append(meta)
        app.set_meta("captures", json.dumps(listing, default=str))
        axis = time_axis or app.get_meta("time_axis") or "capture"
        app.set_meta("time_axis", axis)
        app.set_document(_document(vw, listing, axis))
    return tag


def set_time_axis(path: str, time_axis: str) -> None:
    """0.5.0: re-draw an existing recording with another time axis (data unchanged)."""
    import vszh5_writer as vw
    if time_axis not in TIME_AXES:
        raise ValueError("time axis must be one of {0}".format(list(TIME_AXES)))
    with vw.VeuszAppender(path) as app:
        listing = json.loads(app.get_meta("captures") or "[]")
        app.set_meta("time_axis", time_axis)
        app.set_document(_document(vw, listing, time_axis))


def _document(vw: Any, listing: List[Dict[str, Any]], axis: str) -> str:
    """Veusz pages of every capture with the chosen x axis."""
    doc = vw.VszDoc(generator="ab_admin.waveform {0}".format(__version__))
    for m in listing:
        label = lambda n, c: "{0} {1} ({2}) {3}".format(                      # noqa: E731
            m.get("name") or m["ip"], c.get("quantity", n), n, c["unit"])
        dated = axis in ("local", "utc") and bool(c_first(m).get("time_{0}_dataset".format(axis)))
        tname = (lambda n, c: c["time_{0}_dataset".format(axis)]) if dated else \
            (lambda n, c: c.get("time_dataset", m["tag"] + "_t_" + n))             # noqa: E731
        dname = lambda n, c: c.get("dataset", "{0}_{1}".format(m["tag"], n))  # noqa: E731
        volts = [vw.Trace(tname(n, c), dname(n, c), label=label(n, c))
                 for n, c in m["channels"].items() if c["unit"] == "V"]
        amps = [vw.Trace(tname(n, c), dname(n, c), label=label(n, c))
                for n, c in m["channels"].items() if c["unit"] == "A"]
        if dated and axis == "local":
            xlabel = "Local time (UTC{0}); first sample {1}".format(m.get("t0_local", "")[-6:], m.get("t0_local", ""))
        elif dated:
            xlabel = "UTC; first sample {0}".format(m.get("t0_utc", ""))
        else:
            xlabel = "Time from the first sample (s)"
        # 0.6.0: whole ISO-8601 instant on every major tick (Veusz's automatic date
        # format showed only the seconds on a 0.23 s capture).
        fmt = iso_axis.veusz_format(axis, m.get("t0_local", "")[-6:]) if dated else ""
        panels = [vw.Panel(traces=t, xlabel=xlabel, ylabel=u, title=u,
                           xmode="datetime" if dated else "numeric",
                           x_autorange="exact" if dated else "next-tick", datetime_format=fmt)
                  for t, u in ((volts, "Voltage (V, primary)"), (amps, "Current (A, primary)")) if t]
        checks = "  ".join("{0} rms {1:.4g} vs F14 {2}".format(
            c.get("quantity", n), c.get("rms") or 0.0,
            "{0:.4g} ({1:.3f})".format(c["f14_rms"], c["rms_ratio"]) if c.get("rms_ratio") else "-")
            for n, c in m["channels"].items())
        notes = ("Meter {ip} {name}  capture {tag}  meter time {meter_stamp} (as read)  first sample "
                 "{t0_local} = {t0_utc}\n"
                 "fs {fs:.1f} Hz ({method})  oscillograph type {type}  chronological ref {chrono_ref}\n"
                 "{checks}\nratios {ratios}").format(
            fs=float(m.get("fs_hz") or 0.0), method=m.get("fs_method") or
            ("derived" if m.get("fs_derived") else "manual"), checks=checks,
            **{k: m.get(k, "") for k in ("ip", "name", "tag", "meter_stamp", "started_local", "type",
                                        "chrono_ref", "ratios", "t0_local", "t0_utc")})
        vw.grid_page(doc, "{0}_{1}".format(m["tag"], registry.short_name(m["ip"])), panels,
                     title="{0} {1} {2} (meter clock {3})".format(m["ip"], m.get("name", ""), m["tag"],
                                                                   m["meter_stamp"]),
                     columns=1, notes=notes)
    return doc.text()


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
