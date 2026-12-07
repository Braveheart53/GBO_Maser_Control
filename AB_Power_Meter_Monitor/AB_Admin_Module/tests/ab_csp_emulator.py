#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Offline emulator of a Powermonitor II + 1403-NENET: CSPv4/PCCC and web pages.

===============================================================================
 Title          : AB Power Meter CSP/PCCC Emulator (test fixture)
 Filename       : tests/ab_csp_emulator.py
 Version        : 0.0.4 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-03
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : ab_admin (schema, pccc, codec) from the parent folder
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - test fixture, never used in production
===============================================================================

DESCRIPTION
-----------
Serves the data tables of ab_admin/schema_pm2.py over CSPv4 (TCP, default
port 2222 - use a high port such as 22222 when not root) and, optionally, the
monitor-style web pages ("# | Parameter Name | Value") over HTTP so that
compare.py can be tested end to end.

Behaviour modelled on the manual (Pub. 1403-IN005A-EN-P):
  * register needs the 00 04 00 05 context prefix (silently ignored otherwise,
    like real PLC-5 hardware);
  * SLC typed read A2 / write AA on N/F files; reads beyond a file or of a
    write-only table answer STS 0x10;
  * writes to N11, N12, N13, N31 need the unit password (default 0); a wrong
    password or an out-of-range value is NOT applied and N30 elements 36/37
    report (block size, parameter number), else 0/0;
  * the password element reads -1;
  * N13 commands: set time, clear min/max, select harmonic channel, select
    setpoint, relay force (shown in N32), set kWh/kVARh, factory defaults;
  * N22 selects a log; successive reads of N18/N21/F19/F20 return successive
    records with an advancing "being returned" counter;
  * measurements drift with time (F14, F15, F17, F40) and energy counts up.

Fault injection:
    --element-base 1     a standard SLC card (offset 0 = element 1); default 0 = site card
    --max-bytes N        replies larger than N bytes answer STS 0x10
    --slow-ms M          latency per request

USAGE
-----
    python tests/ab_csp_emulator.py --port 22222 --http-port 28080
    python ab_admin_cli.py --ip 127.0.0.1 --port 22222 read F14

REVISION HISTORY
----------------
0.0.1  2026-12-03  First version.
0.0.2  2026-12-03  Web header block (MAC etc.) on every page, ignore_offset mode,
                   writes_seen counter (read-only tools must leave it at 0).
0.0.3  2026-12-03  Header block only on the index page "/", as on the real card.
0.0.4  2026-12-04  Oscillograph model: trigger / ready bit / channel select / N29
                   blocks advancing per read / release (Tables B.29, B.30).
0.0.5  2026-12-07  Real-card defaults: element_base 0 with offset 0 clamped to element 1;
                   N30 GP status bit 1 (snapshot buffer full) set like .54;
                   clock_apply_delay_s (the meters land about 1.1 s late).
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import argparse
import datetime
import math
import os
import random
import socketserver
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ab_admin import codec, pccc  # noqa: E402
from ab_admin.schema_pm2 import TABLES, Table  # noqa: E402
from ab_admin.transport_csp import (HEADER_LEN, LSAP_LEN, MODE_REQUEST, MODE_RESPONSE,  # noqa: E402
                                    REGISTER_CONTEXT, SUBMODE_CONNECTION, SUBMODE_PCCC,
                                    build_header, parse_header)

__version__ = "0.0.2"

_FILE_TO_TABLE = {t.file_no: t for t in TABLES.values()}
_PASSWORD_TABLES = {"N11", "N12", "N13", "N31"}


# %% ===========================================================================
#    METER MODEL
# =============================================================================
class MeterModel:
    """In-memory Powermonitor II: raw tables (manual element order) + state."""

    def __init__(self, ip: str = "127.0.0.1", password: int = 0, seed: int = 1) -> None:
        self.lock = threading.RLock()
        self.password = password
        self.rng = random.Random(seed)
        self.t0 = time.time()
        self.clock_offset = 0.0                    # set_time moves the meter clock
        self.gp_extra = 2                          # 0.0.5: N30 GP status bit 1 set, like 10.16.130.54
        self.clock_apply_delay_s = 0.0             # 0.0.5: the real meters land ~1.1 s late
        self.osc = {"ready": False, "channel": None, "block": 0, "chrono": 0, "stamp": None}
        self.energy_kwh = 1_234_567.0
        self.energy_kvarh = 223_344.0
        self.harmonic_channel = 1
        self.selected_setpoint = 1
        self.relay = [0, 0]
        self.log_id = 23
        self.log_cursor = 0
        self.log_max = 1
        self.minmax_first = 1
        self.events_applied: List[str] = []        # commands executed (tests inspect this)
        self.writes = 0
        self.t: Dict[str, List[Any]] = {k: [0.0 if t.ftype == "F" else 0] * t.n_elements for k, t in TABLES.items()}
        self.setpoints = {n: [n, 0, 0, 0, 0, 0, 0, 0, 0, 0, -1] + [0] * 9 for n in range(1, 21)}
        self._init_config(ip)

    # -------------------------------------------------------------------------
    def _init_config(self, ip: str) -> None:
        """Factory-like configuration: 4-wire wye 480 V, 400:5 CTs."""
        n11 = self.t["N11"]
        for el, val in {1: 4, 2: -1, 3: -1, 4: 480, 5: 0, 6: 120, 7: 400, 8: 0, 9: 5, 10: 1, 11: 0, 12: 1,
                        13: 400, 14: 0, 15: 5, 16: 15, 17: 1, 18: 0, 22: 1, 23: 62, 24: 63, 25: 47, 27: 1,
                        30: 1, 31: 100, 32: 1, 33: 2, 34: 1, 42: 2, 43: 1}.items():
            n11[el - 1] = val
        octets = [int(x) for x in ip.split(".")] if ip.count(".") == 3 else [127, 0, 0, 1]
        n12 = self.t["N12"]
        n12[0:4] = octets
        n12[8:12] = [255, 255, 255, 0]
        n12[13], n12[14], n12[20] = 30, 30, -1
        n30 = self.t["N30"]
        for el, val in {5: 1403, 6: 312, 7: 0b1010, 21: 2, 22: 210, 23: 1, 27: 105, 34: 7}.items():
            n30[el - 1] = val

    # -------------------------------------------------------------------------
    def now(self) -> datetime.datetime:
        """The meter's clock (PC clock + offset set by set_time)."""
        return datetime.datetime.now() + datetime.timedelta(seconds=self.clock_offset)

    def _stamp(self, ftype: str) -> List[Any]:
        words = codec.encode_timestamp(self.now())
        # Packed words are signed 16-bit; F files carry them as positive floats.
        return [float(w & 0xFFFF) for w in words] if ftype == "F" else words

    def refresh(self) -> None:
        """Advance live values (called before every read)."""
        t = time.time() - self.t0
        wobble = lambda base, amp, ph=0.0: base + amp * math.sin(t / 7.0 + ph)  # noqa: E731
        vi = [wobble(120, 5), wobble(118, 5, 1), wobble(121, 5, 2), wobble(4, 1), wobble(119.7, 4), wobble(119.7, 4),
              wobble(0.8, 0.2), 1.2, wobble(480.2, 2.5), wobble(479.6, 2.5), wobble(480.9, 2.5), 0.0,
              wobble(480.2, 2), wobble(480, 2), wobble(0.8, 0.2), 0.3, wobble(277.1, 1.5), wobble(276.8, 1.5),
              wobble(277.4, 1.5), wobble(277.1, 1)]
        pw = [wobble(33000, 900), wobble(32500, 900), wobble(33300, 900), wobble(98800, 2500),
              wobble(4100, 300), wobble(4000, 300), wobble(4200, 300), wobble(12300, 600),
              wobble(33300, 900), wobble(32800, 900), wobble(33600, 900), wobble(99600, 2500),
              -wobble(99.1, 0.3), -wobble(99.0, 0.3), -wobble(99.2, 0.3), -wobble(99.0, 0.3),
              -wobble(99.2, 0.2), -wobble(99.1, 0.2), -wobble(99.3, 0.2), -wobble(99.2, 0.2),
              99.8, 99.7, 99.8, 99.8]
        dm = [wobble(118, 3), wobble(97000, 2000), wobble(12000, 500), wobble(98000, 2000)] + \
             [wobble(99000, 2000)] * 12 + [float(int(t) % 900)]
        freq = wobble(60.0, 0.02)
        self.energy_kwh += 0.03
        self.energy_kvarh += 0.004
        f14 = self.t["F14"]
        f14[0:4] = self._stamp("F")
        f14[4:24] = vi
        f14[25], f14[26] = freq, 1.0
        f15 = self.t["F15"]
        f15[0:4] = self._stamp("F")
        f15[4:28] = pw
        f17 = self.t["F17"]
        f17[0:4] = self._stamp("F")
        f17[4:21] = dm
        n16 = self.t["N16"]
        n16[0:4] = self._stamp("N")
        n16[4:9] = codec.encode_energy5(self.energy_kwh)
        n16[9:14] = codec.encode_energy5(-1234.0)
        n16[14:19] = codec.encode_energy5(self.energy_kwh - 1234.0)
        n16[19:24] = codec.encode_energy5(self.energy_kvarh)
        n16[24:29] = codec.encode_energy5(-321.0)
        n16[29:34] = codec.encode_energy5(self.energy_kvarh - 321.0)
        f40 = self.t["F40"]
        f40[0:4] = self._stamp("F")
        f40[4:24] = vi
        f40[25], f40[26] = freq, 1.0
        f40[31:35] = self._stamp("F")
        f40[35:59] = pw
        f40[69:73] = self._stamp("F")
        f40[73:90] = dm
        n30 = self.t["N30"]
        n30[0:4] = self._stamp("N")
        n32 = self.t["N32"]
        n32[0:4] = self._stamp("N")
        n32[4], n32[5] = self.relay
        # Harmonics of the selected channel: 1/n spectrum, phase = 30 n degrees.
        for key in ("F23", "F24", "F25", "F26", "F27", "F28"):
            tab = self.t[key]
            tab[6] = float(self.harmonic_channel)
            odd = key in ("F24", "F26", "F28")
            for i in range(20):
                order = 2 * (i + 1) + (1 if odd else 0)
                if key in ("F23", "F24"):
                    tab[8 + i] = 100.0 / order ** 2
                elif key in ("F25", "F26"):
                    tab[8 + i] = 120.0 / order ** 2
                else:
                    tab[8 + i] = (30.0 * order) % 360
            tab[7] = 100.0 if key in ("F23", "F24") else (120.0 if key in ("F25", "F26") else 0.0)
            if key in ("F23", "F24", "F25", "F26"):
                tab[0:6] = [2.1, 2.0, 1.0, 12.0, 1.42, 1.1]
            tab[28] = float(int(t) % 32767)
        n31 = self.t["N31"]
        n31[:] = list(self.setpoints[self.selected_setpoint])
        n31[10] = -1

    # -------------------------------------------------------------------------
    # %%% Logs
    # -------------------------------------------------------------------------
    def _log_record(self, key: str) -> List[Any]:
        """Next record of the selected log (cursor advances, stays at the end)."""
        index = min(self.log_cursor, max(0, self.log_max - 1))
        self.log_cursor += 1
        tab = list(self.t[key])
        base = self.now() - datetime.timedelta(hours=index + 1)
        if key == "N18":
            tab[0:4] = codec.encode_timestamp(base)
            tab[4], tab[5], tab[6], tab[7] = 3, index % 10, 1, 0
            tab[8:10] = list(codec.encode_me(500 + index, 0, 4))
            tab[12], tab[13], tab[14], tab[15] = self.log_max, index + 1, index + 1, 1000 + index
        elif key == "N21":
            param = self.minmax_first + index
            tab[0:4] = codec.encode_timestamp(self.now() - datetime.timedelta(days=7))
            tab[4:8] = codec.encode_timestamp(base)
            tab[8:10] = list(codec.encode_me(80 + param, 0, 4))
            tab[10:14] = codec.encode_timestamp(base + datetime.timedelta(minutes=30))
            tab[14:16] = list(codec.encode_me(160 + param, 0, 4))
            tab[16], tab[17], tab[18] = self.log_max, index + 1, index + 1
        else:                                         # F19 / F20 snapshot records
            tab[0:4] = [float(w & 0xFFFF) for w in codec.encode_timestamp(base)]
            src = self.t["F14"] if key == "F19" else self.t["F15"]
            if key == "F19":
                tab[5:25] = src[4:24]
                tab[26], tab[27] = src[25], src[26]
                tab[28], tab[29], tab[30], tab[31] = self.log_max, index + 1, index + 1, 2000.0 + index
            else:
                tab[5:29] = src[4:28]
                tab[29], tab[30], tab[31], tab[32] = self.log_max, index + 1, index + 1, 3000.0 + index
        return tab

    # -------------------------------------------------------------------------
    # %%% Read / write entry points (called with manual element numbers)
    # -------------------------------------------------------------------------
    def read(self, table: Table, first: int, count: int) -> Optional[List[Any]]:
        """Elements first ... first+count-1, or None (-> STS 0x10)."""
        with self.lock:
            if not table.readable or first < 1 or first + count - 1 > table.n_elements:
                return None
            self.refresh()
            data = list(self.t[table.key])
            log_tables = {23: "N18", 24: "N21", 54: "F19", 59: "F20"}
            if log_tables.get(self.log_id) == table.key and first == 1:
                data = self._log_record(table.key)
            if table.password_element:
                data[table.password_element - 1] = -1
            if table.key == "N11":
                data[2] = -1
            if table.key == "N30":
                data[34] = int(data[34]) | self.gp_extra    # 0.0.5: bit 1 snapshot buffer full (as .54)
            if table.key == "N30" and self.osc["ready"]:
                data[34] = int(data[34]) | 1                # GP status bit 0: capture #1 ready
            if table.key == "N29":
                data = self._osc_block()
            return data[first - 1:first - 1 + count]

    def _osc_block(self) -> List[Any]:
        """Next 48-point block of the selected channel (advances, like the meter)."""
        import math as _m
        out = [0] * 63
        if not self.osc["ready"] or not self.osc["channel"]:
            return out
        otype = int(self.t["N11"][25])
        if otype == 0:
            count, fs = 2592, 184.92 * 60.0                   # 0.0.5: as measured on .51/.54
            actual = {8: int(self.t["N11"][31]), 9: int(self.t["N11"][32])}.get(self.osc["channel"], 1)
        else:
            count = {1: 3036, 2: 1518, 3: 3036, 4: 1518, 5: 3036, 6: 1518}.get(otype, 3036)
            fs = {1: 10800.0, 2: 10800.0, 3: 5400.0, 4: 5400.0, 5: 2700.0, 6: 2700.0}[otype]
            actual = (self.osc["channel"] - 1) % 10 + 1
        n_blocks = (count + 47) // 48
        self.osc["block"] += 1
        if self.osc["block"] > n_blocks:                       # continue with the next channel
            self.osc["channel"] += 1
            self.osc["block"] = 1
        block = self.osc["block"]
        phase = {1: 0, 2: 0, 3: -120, 4: -120, 5: 120, 6: 120, 7: 0}.get(actual, 0)
        amp = 3561 if actual in (1, 3, 5) else 1200            # ~120 V and ~1.5 A secondary peaks
        if actual in (2, 4, 6):
            phase -= 30                                         # 30 deg lagging current
        stamp = codec.encode_timestamp(self.osc["stamp"].replace(microsecond=0))
        out[0:4] = stamp
        out[4], out[5], out[6], out[7], out[8] = self.osc["channel"], count, self.osc["chrono"], block, actual
        for i in range(48):
            n = (block - 1) * 48 + i
            if n < count:
                out[9 + i] = int(round(amp * _m.sin(2 * _m.pi * 60.0 * n / fs + _m.radians(phase))))
        return out

    def _reject(self, table: Table, param_index: int) -> None:
        """Report a refused block write in N30 elements 36/37 (state unchanged)."""
        self.t["N30"][35], self.t["N30"][36] = table.n_elements, param_index

    def write(self, table: Table, first: int, values: List[Any]) -> bool:
        """Apply a block write; False -> STS 0x10 (bad address)."""
        with self.lock:
            if not table.writable or first != 1 or len(values) != table.n_elements:
                return False
            self.writes += 1
            if table.password_element and table.key in _PASSWORD_TABLES:
                if int(values[table.password_element - 1]) != self.password:
                    self._reject(table, int(table.get_field("present_unit_password").param.split(".")[1]))
                    return True
            # Range check like the master module.  N13 is skipped: a command
            # block carries zeros in the elements of commands not requested.
            for fld in (table.fields if table.key != "N13" else ()):
                if fld.kind in ("int", "enum") and fld.writable and fld.lo is not None:
                    value = int(values[fld.element - 1])
                    if not (fld.lo <= value <= fld.hi):
                        if not (table.key == "N11" and fld.key == "new_password" and value == -1):
                            self._reject(table, int(fld.param.split(".")[1]))
                            return True
            self.t["N30"][35], self.t["N30"][36] = 0, 0
            if table.key == "N11":
                if int(values[2]) != -1:
                    self.password = int(values[2])
                self.t["N11"] = [values[i] if i not in (1, 2) else -1 for i in range(table.n_elements)]
            elif table.key == "N12":
                self.t["N12"] = list(values)
            elif table.key == "N31":
                number = int(values[0])
                if 1 <= number <= 20:
                    self.setpoints[number] = list(values)
                    self.selected_setpoint = number
            elif table.key == "N13":
                self._command(values)
            elif table.key == "N22":
                self.log_id, self.log_max = int(values[0]), max(1, int(values[1]))
                self.minmax_first = max(1, int(values[3]))
                self.log_cursor = int(values[4])
                self.events_applied.append("select_log_{0}".format(self.log_id))
            return True

    def _command(self, v: List[Any]) -> None:
        """Execute an N13 command block."""
        w1, w2 = int(v[0]) & 0xFFFF, int(v[1]) & 0xFFFF
        names = {0: "clear_snapshot_log", 1: "clear_minmax_log", 2: "restore_factory_defaults", 5: "force_self_test",
                 12: "sync_demand"}
        for bit, name in names.items():
            if w1 & (1 << bit):
                self.events_applied.append(name)
                if bit == 2:
                    self._init_config("127.0.0.1")
        if w2 & 1:
            self.harmonic_channel = int(v[2])
            self.events_applied.append("harmonic_channel_{0}".format(self.harmonic_channel))
        if w2 & (1 << 2):
            self.energy_kwh = codec.decode_me(v[4], v[5])
            self.events_applied.append("set_kwh")
        if w2 & (1 << 5):
            stamp = codec.decode_timestamp(v[10:14])
            meter = datetime.datetime(stamp["year"], stamp["month"], stamp["day"], stamp["hour"],
                                      stamp["minute"], stamp["second"])
            self.clock_offset = (meter - datetime.datetime.now()).total_seconds() - self.clock_apply_delay_s
            self.events_applied.append("set_time")
        for i, bit in enumerate((6, 7)):
            if w2 & (1 << bit):
                action = int(v[14 + i])
                self.relay[i] = {1: 3, 2: 2, 4: 0}.get(action, self.relay[i])
                self.events_applied.append("relay_{0}_{1}".format(i + 1, action))
        if w2 & (1 << 8):
            self.selected_setpoint = int(v[16])
            self.events_applied.append("select_setpoint_{0}".format(self.selected_setpoint))
        # 0.0.4: oscillograph model (Tables B.29 / B.30)
        if w1 & (1 << 4):
            self.osc.update(ready=True, stamp=self.now(), chrono=self.osc["chrono"] + 1, channel=None, block=0)
            self.events_applied.append("trigger_osc_1")
        if w1 & (1 << 3):
            self.osc.update(ready=False, channel=None, block=0)
            self.events_applied.append("clear_osc_hold_1")
        if w2 & (1 << 1):
            self.osc.update(channel=int(v[3]), block=0)
            self.events_applied.append("osc_channel_{0}".format(int(v[3])))


# %% ===========================================================================
#    CSP SERVER
# =============================================================================
class _CspHandler(socketserver.BaseRequestHandler):
    """One TCP connection: register, then PCCC requests until the peer closes."""

    def _recv(self, count: int) -> Optional[bytes]:
        buf = b""
        while len(buf) < count:
            chunk = self.request.recv(count - len(buf))
            if not chunk:
                return None
            buf += chunk
        return buf

    def handle(self) -> None:  # noqa: C901 - protocol state machine
        server: "CspEmulator" = self.server  # type: ignore[assignment]
        conn_id = 0
        while True:
            raw = self._recv(HEADER_LEN)
            if raw is None:
                return
            head = parse_header(raw)
            body = self._recv(int(head["length"])) if int(head["length"]) else b""
            if body is None:
                return
            if head["mode"] != MODE_REQUEST:
                continue
            if head["submode"] == SUBMODE_CONNECTION:
                if head["context"][:4] != REGISTER_CONTEXT:
                    continue                          # real hardware stays silent
                conn_id = random.randint(1, 0x7FFFFFFF)
                self.request.sendall(build_header(MODE_RESPONSE, SUBMODE_CONNECTION, 0, conn_id, 0, head["context"]))
                continue
            if head["submode"] != SUBMODE_PCCC or not conn_id or int(head["conn_id"]) != conn_id:
                continue
            if server.slow_s:
                time.sleep(server.slow_s)
            lsap, frame = body[:LSAP_LEN], body[LSAP_LEN:]
            reply = server.handle_pccc(frame)
            out_lsap = bytes((lsap[2], lsap[1], lsap[0], 0))      # swap dst/src, echo control
            self.request.sendall(build_header(MODE_RESPONSE, SUBMODE_PCCC, LSAP_LEN + len(reply), conn_id) +
                                 out_lsap + reply)


class CspEmulator(socketserver.ThreadingTCPServer):
    """CSP server around one MeterModel."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: Tuple[str, int], model: MeterModel, element_base: int = 1,
                 max_bytes: int = 236, slow_ms: float = 0.0, ignore_offset: bool = False) -> None:
        super().__init__(address, _CspHandler)
        #: 0.0.2: like the real card at 10.16.130.51 may: every read starts at element 1
        self.ignore_offset = ignore_offset
        self.writes_seen = 0
        self.model = model
        self.element_base = element_base
        self.max_bytes = max_bytes
        self.slow_s = slow_ms / 1000.0
        self.requests_seen = 0

    def handle_pccc(self, frame: bytes) -> bytes:
        """Answer one PCCC request frame."""
        self.requests_seen += 1
        try:
            req = pccc.parse_request(frame)
        except pccc.PcccError:
            return pccc.build_reply({"cmd": frame[0] if frame else 0x0F, "tns": 0}, sts=0x10)
        cmd, fnc = req["cmd"], req["fnc"]
        if cmd == pccc.CMD_DIAGNOSTIC and fnc == pccc.FNC_ECHO:
            return pccc.build_reply(req, data=req["payload"])
        if cmd == pccc.CMD_DIAGNOSTIC and fnc == pccc.FNC_DIAG_STATUS:
            return pccc.build_reply(req, data=b"\x00\xee\x34\x30\x33\x2d\x4e\x45\x4e\x45\x54")  # "...403-NENET"
        if cmd != pccc.CMD_TYPED or fnc not in (pccc.FNC_SLC_READ3, pccc.FNC_SLC_WRITE3):
            return pccc.build_reply(req, sts=0x10)
        table = _FILE_TO_TABLE.get(int(req["file_no"]))
        expected_type = pccc.FILE_TYPE.get(table.ftype) if table else None
        if table is None or req["file_type_code"] != expected_type:
            return pccc.build_reply(req, sts=pccc.STS_EXTENDED, ext_sts=0x06)
        size = pccc.ELEMENT_BYTES[table.ftype]
        first = int(req["element"]) + self.element_base
        if self.element_base == 0:
            first = max(1, first)                   # 0.0.5: real 1403-NENET: offset 0 -> element 1
        if self.ignore_offset:
            first = 1
        if fnc == pccc.FNC_SLC_READ3:
            n_bytes = int(req["n_bytes"])
            if n_bytes > self.max_bytes or n_bytes % size:
                return pccc.build_reply(req, sts=0x10)
            values = self.model.read(table, first, n_bytes // size)
            if values is None:
                return pccc.build_reply(req, sts=0x10)
            data = pccc.pack_floats(values) if table.ftype == "F" else pccc.pack_words([int(v) for v in values])
            return pccc.build_reply(req, data=data)
        self.writes_seen += 1                       # read-only tools must leave this at 0
        payload = bytes(req["payload"])
        values = pccc.unpack_floats(payload) if table.ftype == "F" else pccc.unpack_words(payload)
        ok = self.model.write(table, first, values)
        return pccc.build_reply(req) if ok else pccc.build_reply(req, sts=0x10)


# %% ===========================================================================
#    WEB PAGES (monitor format) - names deliberately differ a little
# =============================================================================
_WEB_RENAME = {"L1 to L2 Voltage": "L1-L2 Voltage", "L2 to L3 Voltage": "L2-L3 Voltage",
               "L3 to L1 Voltage": "L3-L1 Voltage", "Positive Sequence Voltage": "Pos. Seq. Voltage",
               "Negative Sequence Voltage": "Neg. Seq. Voltage", "3-Phase Average Current": "3 Phase Average Current"}


def _index_page(model: MeterModel) -> bytes:
    """Index page "/": the header block with the Ethernet (MAC) address (0.0.3: as on the real card)."""
    return ("<html><body><h1>Powermonitor II</h1><h3>IP address: {0}</h3><table>"
            "<tr><td>Ethernet Address</td><td>{1}</td></tr>"
            "<tr><td>Gateway IP address</td><td>10.16.130.1</td></tr>"
            "<tr><td>IP Netmask</td><td>255.255.255.0</td></tr><tr><td>Ethernet Port</td><td>UTP</td></tr>"
            "<tr><td>Keep Alive Interval</td><td>30 seconds</td></tr>"
            "<tr><td>Inactivity Timeout</td><td>30 minutes</td></tr></table></body></html>").format(
                getattr(model, "ip", "127.0.0.1"), getattr(model, "mac", "0000BC0806FF")).encode()


def _web_page(model: MeterModel, page: int) -> bytes:
    """HTML page 0 ... 10 built from the model (only 2, 3 carry data)."""
    from ab_admin.client import MeterAdminClient
    key = {2: "F14", 3: "F15"}.get(page)
    rows = []
    if key:
        table = TABLES[key]
        raw = model.read(table, 1, table.n_elements) or []
        for i, (k, val) in enumerate(MeterAdminClient.decode(table, raw).items(), start=1):
            if val.field.kind in ("float", "enum"):
                rows.append("<tr><td>{0}</td><td>{1}</td><td>{2}</td></tr>".format(
                    i, _WEB_RENAME.get(val.field.name, val.field.name), "{0:.2f}".format(float(val.value))))
    html = ("<table><tr><th>#</th><th>Parameter Name</th><th>Value</th></tr>" + "".join(rows) +
            "</table></body></html>")
    return ("<html><body>" + html).encode()


class _WebHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        try:
            page = int(self.path.strip("/")) if self.path.strip("/") else None
        except ValueError:
            self.send_error(404)
            return
        model = self.server.model  # type: ignore[attr-defined]
        body = _index_page(model) if page is None else _web_page(model, page)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: object) -> None:
        pass


def start_emulator(host: str = "127.0.0.1", port: int = 0, http_port: Optional[int] = None,
                   element_base: int = 0, max_bytes: int = 236, slow_ms: float = 0.0, password: int = 0,
                   model: Optional[MeterModel] = None, ignore_offset: bool = False
                   ) -> Tuple[CspEmulator, Optional[HTTPServer]]:
    """Start the CSP server (and optionally the web server) in daemon threads.

    port 0 picks a free port; read it back from ``server.server_address[1]``.
    """
    model = model or MeterModel(host, password)
    csp = CspEmulator((host, port), model, element_base, max_bytes, slow_ms, ignore_offset)
    threading.Thread(target=csp.serve_forever, daemon=True).start()
    web = None
    if http_port is not None:
        web = HTTPServer((host, http_port), _WebHandler)
        web.model = model  # type: ignore[attr-defined]
        threading.Thread(target=web.serve_forever, daemon=True).start()
    return csp, web


# %% ===========================================================================
#    COMMAND LINE
# =============================================================================
def main() -> None:
    parser = argparse.ArgumentParser(description="Powermonitor II CSP/PCCC emulator (test fixture)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=22222)
    parser.add_argument("--http-port", type=int, default=None)
    parser.add_argument("--element-base", type=int, default=0, choices=(0, 1))
    parser.add_argument("--max-bytes", type=int, default=236)
    parser.add_argument("--slow-ms", type=float, default=0.0)
    parser.add_argument("--password", type=int, default=0)
    args = parser.parse_args()
    csp, web = start_emulator(args.host, args.port, args.http_port, args.element_base, args.max_bytes,
                              args.slow_ms, args.password)
    print("CSP emulator on {0}:{1}{2} (Ctrl+C to stop)".format(
        args.host, csp.server_address[1], " + web on {0}".format(args.http_port) if web else ""))
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        csp.shutdown()
        if web:
            web.shutdown()


if __name__ == "__main__":
    main()
