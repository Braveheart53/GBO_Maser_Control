#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""MeterAdminClient - read Powermonitor II data tables, plan and execute writes.

===============================================================================
 Title          : AB Power Meter Admin - client
 Filename       : ab_admin/client.py
 Version        : 0.5.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-07
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : ab_admin.pccc, .transport_csp, .codec, .schema_pm2, .safety
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against tests/ab_csp_emulator.py
===============================================================================

DESCRIPTION
-----------
High-level access to ONE meter:

    with MeterAdminClient("10.16.130.50") as meter:
        vi = meter.read_table("F14")                 # decoded, with units
        print(vi.values["l1_current"].text)
        plan = meter.plan_table_write("N11", {"demand_period_length": 15})
        print(plan.summary())                         # dry run - nothing sent
        result = meter.execute(plan, SafetyPolicy(allowed_tier=2), password)

Reads are chunked to ``max_bytes`` per PCCC reply (F40 = 376 bytes needs two
replies) and spaced by the transport's ``min_interval_s``.  Writes always
send the WHOLE table in one block (that is how the card and Rockwell's
sample ladder handle configuration tables) and are never retried
automatically.  See safety.py for the full write sequence.

Several meters in parallel: :func:`read_meters` uses one thread and one
session per meter (the card itself is served strictly one request at a
time); writes are never parallelised.

REVISION HISTORY
----------------
0.0.1  2026-12-03  First internal draft.
0.0.2  2026-12-03  Verified on Python 3.7.12 (header only; code unchanged).
0.1.0  2026-12-04  DEFAULT_MAX_BYTES 236: every monitor table in one reply.
0.4.0  2026-12-07  Real-meter findings 2026-12-04/06: the site cards count offsets from 1,
                   so element_base defaults to the measured/registry value (0).  With
                   base 1 the N30 status read returned elements 35-36 (GP status bits +
                   block id), which caused the false 'wrong password' rejections.
                   detect_element_base() / ensure_element_base() before every write;
                   N30 words read before and after; block_name(); per-meter passwords.
0.5.0  2026-12-07  last_write_epoch: PC time at which the meter received the last write.
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import concurrent.futures
import datetime
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

from . import codec, pccc, registry, safety
from .schema_pm2 import (SETPOINT_ACTIONS_CRITICAL, TABLES, Field, Table, get_table)
from .transport_csp import CspError, CspTransport

__version__ = "0.5.0"

logger = logging.getLogger("ABAdmin.client")

#: Default bytes per read reply: 236, the PCCC maximum used by the SLC typed read;
#: the real 1403-NENET accepted 240 B on 2026-12-03 (admin offsets test).
DEFAULT_MAX_BYTES = 236   # 0.1.0: whole-table reads (the card may ignore element offsets)
#: Seconds to wait after a block write before reading the N30 write status.
WRITE_SETTLE_S = 0.5


# %% ===========================================================================
#    RESULT OBJECTS
# =============================================================================
@dataclass
class FieldValue:
    """Decoded value of one field.

    Attributes
    ----------
    field : Field   schema entry
    value : Any     engineering value (float, int, dict for time stamps, None)
    text : str      display text (enum / bit names, ISO time, formatted number)
    raw : list      the element values exactly as read
    """

    field: Field
    value: Any
    text: str
    raw: List[Any]

    @property
    def unit(self) -> str:
        return self.field.unit


@dataclass
class TableReading:
    """One read of one table."""

    ip: str
    table: Table
    raw: List[Any]
    values: Dict[str, FieldValue]
    read_utc: str
    duration_s: float
    element_base: int

    def as_dict(self) -> Dict[str, Any]:
        """JSON-friendly {key: {param, name, value, text, unit}} (no reserved words)."""
        return {k: {"param": v.field.param, "name": v.field.name, "value": v.value, "text": v.text,
                    "unit": v.unit} for k, v in self.values.items()}

    def rows(self) -> List[Tuple[str, str, str, str, str]]:
        """(param, name, text, unit, tier) rows for tables and the CLI."""
        from .schema_pm2 import TIER_NAMES
        return [(v.field.param, v.field.name, v.text, v.unit,
                 TIER_NAMES[v.field.tier] if v.field.tier else "") for v in self.values.values()]


# %% ===========================================================================
#    DECODING / ENCODING OF ONE FIELD
# =============================================================================
def _fmt_number(value: float) -> str:
    """Compact number text (6 significant digits, no trailing noise)."""
    if not codec.is_finite(value):
        return str(value)
    if float(value).is_integer() and abs(value) < 1e15:
        return str(int(value))
    return "{0:.6g}".format(value)


def decode_field(fld: Field, raw: Sequence[Any]) -> FieldValue:
    """Engineering value + display text of one field from its raw elements."""
    kind = fld.kind
    if kind == "float":
        value: Any = float(raw[0])
        text = _fmt_number(value)
    elif kind == "int":
        value = int(raw[0])
        text = str(value)
    elif kind == "enum":
        value = int(raw[0])
        text = codec.decode_enum(value, fld.enum or {})
    elif kind == "bits":
        value = int(raw[0]) & 0xFFFF
        names = codec.decode_bits(value, fld.bits or {})
        if fld.bits is not None and fld.key.startswith("setpoint_") and fld.key.endswith("_status"):
            names = [n for n in names if not n.startswith("bit ")]   # bits 0-7 = assert counter
            names.insert(0, "count {0}".format(value & 0xFF))
        text = "0x{0:04X}".format(value) + (" (" + ", ".join(names) + ")" if names else "")
    elif kind == "me":
        value = codec.decode_me(raw[0], raw[1])
        text = _fmt_number(value)
    elif kind == "energy5":
        value = codec.decode_energy5(raw)
        text = _fmt_number(value)
    elif kind == "ts4":
        value = codec.decode_timestamp(raw)
        text = str(value["iso"])
    elif kind == "password":
        value = None
        text = "(write only)"
    else:                                   # reserved
        value = raw[0]
        text = str(raw[0])
    return FieldValue(fld, value, text, list(raw))


def _parse_input(fld: Field, value: Any) -> Any:
    """Operator input (number, enum text, ISO time) -> python value for encode_field."""
    if fld.kind == "enum" and isinstance(value, str):
        text = value.strip()
        for number, name in (fld.enum or {}).items():
            if text.lower() == name.lower() or text == str(number):
                return number
        raise ValueError("{0}: '{1}' is not one of {2}".format(fld.name, value, list((fld.enum or {}).values())))
    if fld.kind == "ts4":
        if isinstance(value, datetime.datetime):
            return value
        return datetime.datetime.fromisoformat(str(value))
    if fld.kind in ("int", "enum", "bits"):
        number = float(value)
        if not number.is_integer():
            raise ValueError("{0}: whole number required, got {1}".format(fld.name, value))
        return int(number)
    return float(value)


def encode_field(fld: Field, value: Any) -> List[Any]:
    """Raw element values for one field (validated against the schema range).

    Raises
    ------
    ValueError
        Out of range, not representable (mantissa/exponent), wrong type.
    """
    parsed = _parse_input(fld, value)
    if fld.kind == "enum" and parsed not in (fld.enum or {}):
        raise ValueError("{0}: {1} is not a valid choice {2}".format(fld.name, parsed, sorted(fld.enum or {})))
    if fld.kind in ("int", "me", "float") and fld.lo is not None and parsed < fld.lo:
        raise ValueError("{0}: {1} below minimum {2}".format(fld.name, parsed, fld.lo))
    if fld.kind in ("int", "me", "float") and fld.hi is not None and parsed > fld.hi:
        raise ValueError("{0}: {1} above maximum {2}".format(fld.name, parsed, fld.hi))
    if fld.key == "output_pulse_width" and 0 < parsed < 40:
        raise ValueError("Output Pulse Width: 0 (transitional KYZ) or 40 ... 2000 ms")
    if fld.kind == "me":
        return list(codec.encode_me(parsed, fld.e_range[0], fld.e_range[1]))
    if fld.kind == "ts4":
        return codec.encode_timestamp(parsed)
    if fld.kind == "energy5":
        return codec.encode_energy5(parsed)
    if fld.kind == "float":
        return [float(parsed)]
    if fld.kind == "bits":
        return [int(parsed) & 0xFFFF]
    return [int(parsed)]


def field_tier(table: Table, fld: Field, new_value: Any) -> int:
    """Tier of one change, including value-dependent escalations.

    * N31 Setpoint Action Type 1, 2 (relay) or 19, 20 (clear energy) -> 3.
    """
    tier = fld.tier
    if table.key == "N31" and fld.key == "setpoint_action_type":
        try:
            if int(_parse_input(fld, new_value)) in SETPOINT_ACTIONS_CRITICAL:
                tier = 3
        except (TypeError, ValueError):
            pass
    return tier


def block_name(size_id: int) -> str:
    """Table of a N30 'Block Write Error Block Size ID' (= the table's element count).

    1403-IN001A Table B.30 reports the SIZE of the rejected block; the
    sizes of the writable tables identify the table.
    """
    names = [t.key for t in TABLES.values() if t.access in ("RW", "W") and t.n_elements == int(size_id)]
    return "/".join(names) if names else "unknown table"


# %% ===========================================================================
#    CLIENT
# =============================================================================
class MeterAdminClient:
    """Read / plan / write access to one Powermonitor II over CSPv4.

    Parameters
    ----------
    ip : str
        Meter address.
    port : int
        CSP port (2222).
    element_base : int, optional
        Manual element number that maps to PCCC element 0.  None (default)
        takes the value measured for this meter (registry), else 0: the site
        1403-NENET cards number offsets from 1 (registry.py DESCRIPTION).
    max_bytes : int
        Largest read reply requested (bytes, <= 236).
    timeout, connect_timeout : float
        Reply / connect timeouts in seconds.
    lsap_control : int
        CSP LSAP control byte (0x05 like RSLinx; the probe can try 0x00).
    min_interval_s : float
        Spacing between requests.
    transport : CspTransport, optional
        Injected transport (tests).
    """

    def __init__(self, ip: str, port: int = 2222, element_base: Optional[int] = None,
                 max_bytes: int = DEFAULT_MAX_BYTES, timeout: float = 10.0, connect_timeout: float = 15.0,
                 lsap_control: int = 0x05, min_interval_s: float = 0.1,
                 transport: Optional[CspTransport] = None) -> None:
        if not 4 <= max_bytes <= pccc.MAX_DATA_BYTES:
            raise ValueError("max_bytes must be 4 ... {0}".format(pccc.MAX_DATA_BYTES))
        self.ip = ip
        self.last_write_epoch: Optional[float] = None
        # 0.4.0: None -> the measured base from the registry, else 0 (site cards)
        self.element_base = registry.element_base(ip) if element_base is None else int(element_base)
        self.max_bytes = int(max_bytes)
        self.link = transport or CspTransport(ip, port, connect_timeout=connect_timeout, reply_timeout=timeout,
                                              lsap_control=lsap_control, min_interval_s=min_interval_s)

    # -------------------------------------------------------------------------
    # %%% Session
    # -------------------------------------------------------------------------
    def connect(self) -> "MeterAdminClient":
        """Open the CSP session (done lazily by the first request otherwise)."""
        if not self.link.connected:
            self.link.connect()
        return self

    def close(self) -> None:
        self.link.close()

    def __enter__(self) -> "MeterAdminClient":
        return self.connect()

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -------------------------------------------------------------------------
    # %%% Low level
    # -------------------------------------------------------------------------
    def pccc_element(self, manual_element: int) -> int:
        """PCCC element index of a manual element number."""
        index = int(manual_element) - self.element_base
        if index < 0:
            raise ValueError("element {0} below element_base {1}".format(manual_element, self.element_base))
        return index

    def echo(self, data: bytes = b"ABADMIN") -> bool:
        """PCCC echo (CMD 0x06 FNC 0x00); True if the data come back unchanged."""
        reply = self.link.request(pccc.build_echo, data)
        return reply.data == data

    def diagnostic_status(self) -> bytes:
        """Raw diagnostic-status reply data (CMD 0x06 FNC 0x03), device specific."""
        return self.link.request(pccc.build_diagnostic_status).data

    def read_raw(self, table: Union[str, Table], first: int = 1, count: Optional[int] = None) -> List[Any]:
        """Element values of ``table`` from manual element ``first`` (chunked).

        Returns ints for N files, floats for F files.
        """
        tbl = get_table(table) if isinstance(table, str) else table
        if count is None:
            count = tbl.n_elements - first + 1
        size = pccc.ELEMENT_BYTES[tbl.ftype]
        per_reply = max(1, self.max_bytes // size)
        out: List[Any] = []
        element = first
        remaining = count
        while remaining > 0:
            n = min(per_reply, remaining)
            reply = self.link.request(pccc.build_slc_read, tbl.file_no, tbl.ftype, self.pccc_element(element), n * size)
            if len(reply.data) < n * size:
                raise pccc.PcccError("{0}: short reply ({1} of {2} bytes)".format(tbl.key, len(reply.data), n * size))
            chunk = pccc.unpack_floats(reply.data) if tbl.ftype == "F" else pccc.unpack_words(reply.data)
            out.extend(chunk[:n])
            element += n
            remaining -= n
        return out

    def write_raw(self, table: Union[str, Table], values: Sequence[Any], first: int = 1) -> None:
        """One block write, NEVER retried (use execute() - this bypasses all safety)."""
        tbl = get_table(table) if isinstance(table, str) else table
        payload = pccc.pack_floats(values) if tbl.ftype == "F" else pccc.pack_words(values)
        if len(payload) > pccc.MAX_DATA_BYTES:
            raise ValueError("{0}: block of {1} bytes exceeds one PCCC write".format(tbl.key, len(payload)))
        t0 = time.time()
        self.link.request(pccc.build_slc_write, tbl.file_no, tbl.ftype, self.pccc_element(first), payload,
                          retry=False)
        # 0.5.0: PC time at which the meter received the last write (send + half the round trip)
        self.last_write_epoch = t0 + 0.5 * (time.time() - t0)

    # -------------------------------------------------------------------------
    # %%% Reading
    # -------------------------------------------------------------------------
    @staticmethod
    def decode(table: Table, raw: Sequence[Any], include_reserved: bool = False) -> Dict[str, FieldValue]:
        """Decode a full raw table into {key: FieldValue}."""
        out: Dict[str, FieldValue] = {}
        for fld in table.fields:
            if fld.kind == "reserved" and not include_reserved:
                continue
            start = fld.element - 1
            out[fld.key] = decode_field(fld, raw[start:start + fld.width])
        return out

    def read_table(self, table: Union[str, Table], include_reserved: bool = False) -> TableReading:
        """Read and decode a whole table."""
        tbl = get_table(table) if isinstance(table, str) else table
        if not tbl.readable:
            raise ValueError("{0} is a write-only command table".format(tbl.key))
        started = time.monotonic()
        raw = self.read_raw(tbl)
        return TableReading(self.ip, tbl, raw, self.decode(tbl, raw, include_reserved), safety.utc_iso(),
                            time.monotonic() - started, self.element_base)

    def read_tables(self, keys: Sequence[str]) -> Dict[str, Union[TableReading, Exception]]:
        """Read several tables one after another; errors are returned, not raised."""
        out: Dict[str, Union[TableReading, Exception]] = {}
        for key in keys:
            try:
                out[key] = self.read_table(key)
            except (pccc.PcccError, CspError, OSError, ValueError) as exc:
                out[key] = exc
        return out

    # -------------------------------------------------------------------------
    # %%% Element base (0.4.0)
    # -------------------------------------------------------------------------
    #: Element bases verified in this process {ip: base}.
    _verified_bases: Dict[str, int] = {}

    def _base_key(self) -> str:
        """Cache key: ip:port (tests run several emulators on one address)."""
        return "{0}:{1}".format(self.ip, getattr(self.link, "port", ""))

    def _read_at(self, tbl: Table, offset: int, count: int) -> List[Any]:
        """Raw read at a PCCC offset (no element-base conversion)."""
        size = pccc.ELEMENT_BYTES[tbl.ftype]
        reply = self.link.request(pccc.build_slc_read, tbl.file_no, tbl.ftype, int(offset), count * size)
        vals = pccc.unpack_floats(reply.data) if tbl.ftype == "F" else pccc.unpack_words(reply.data)
        return list(vals[:count])

    def detect_element_base(self, save: bool = True) -> Optional[int]:
        """Measure how the card numbers elements (READ ONLY, 2 small reads).

        Reads N30 from offset 0 (whole table) and then 2 elements at offset 5.
        N30 elements 5, 6, 7 are Bulletin (1403), FRN and Options - distinct
        constants.  Offset 5 returning elements 5, 6 means the card counts
        from 1 (element_base 0, the site cards); returning 6, 7 means it counts
        from 0 (element_base 1).  Returns None if neither matches.
        """
        tbl = get_table("N30")
        whole = self._read_at(tbl, 0, min(tbl.n_elements, self.max_bytes // 2))
        part = self._read_at(tbl, 5, 2)
        base: Optional[int] = None
        if [int(v) for v in part] == [int(v) for v in whole[4:6]] and whole[4] != whole[5]:
            base = 0
        elif [int(v) for v in part] == [int(v) for v in whole[5:7]] and whole[5] != whole[6]:
            base = 1
        if base is not None:
            MeterAdminClient._verified_bases[self._base_key()] = base
            if save:
                try:
                    registry.update(self.ip, element_base=base, element_base_checked=safety.utc_iso())
                except OSError as exc:                       # registry is a convenience
                    logger.warning("registry not updated: %s", exc)
        return base

    def ensure_element_base(self) -> int:
        """Verify the element base once per process before the first write.

        A different measured base replaces the configured one (logged); an
        undecidable result refuses the write (SafetyError).
        """
        known = MeterAdminClient._verified_bases.get(self._base_key())
        if known is None:
            known = self.detect_element_base()
            if known is None:
                raise safety.SafetyError("{0}: element base could not be verified - write refused "
                                         "(run 'probe' / 'offsets')".format(self.ip))
        if known != self.element_base:
            logger.warning("%s: element base %s configured, %s measured - using %s",
                           self.ip, self.element_base, known, known)
            self.element_base = known
        return known

    def block_write_status(self) -> List[int]:
        """N30 elements 36, 37: [block size id, parameter number]; [0, 0] = last write OK."""
        return [int(v) for v in self.read_raw("N30", first=36, count=2)]

    # -------------------------------------------------------------------------
    # %%% Planning (dry run - nothing is sent)
    # -------------------------------------------------------------------------
    def plan_table_write(self, table: Union[str, Table], changes: Dict[str, Any],
                         current: Optional[Sequence[Any]] = None, description: str = "") -> safety.WritePlan:
        """Plan a read-modify-write of a configuration table (N11, N12, N31).

        Parameters
        ----------
        table : str or Table
        changes : dict
            {field key: new value}; enum fields accept the number or the text.
        current : sequence, optional
            Raw table to modify (default: read it now).
        """
        tbl = get_table(table) if isinstance(table, str) else table
        if tbl.access != "RW":
            raise ValueError("{0} is not a read/write configuration table (use commands.py for {0})".format(tbl.key))
        before = list(current) if current is not None else self.read_raw(tbl)
        return self._plan(tbl, before, changes, description or "configuration write", is_command=False)

    def plan_block(self, table: Union[str, Table], changes: Dict[str, Any], description: str) -> safety.WritePlan:
        """Plan a write-only command block (N13, N22) starting from all zeros."""
        tbl = get_table(table) if isinstance(table, str) else table
        if tbl.access != "W":
            raise ValueError("{0} is not a command table".format(tbl.key))
        return self._plan(tbl, [0] * tbl.n_elements, changes, description, is_command=True)

    def _plan(self, tbl: Table, before: List[Any], changes: Dict[str, Any], description: str,
              is_command: bool) -> safety.WritePlan:
        """Shared part of the two planners: validate, encode, compute tier."""
        if not changes:
            raise ValueError("no changes given")
        after = list(before)
        plan_changes: List[safety.Change] = []
        warnings: List[str] = []
        for key, new_value in changes.items():
            fld = tbl.get_field(key)
            if not fld.writable:
                raise ValueError("{0} {1} is read only".format(tbl.key, fld.name))
            words = encode_field(fld, new_value)
            start = fld.element - 1
            old_words = before[start:start + fld.width]
            old = decode_field(fld, old_words)
            new = decode_field(fld, words)
            tier = field_tier(tbl, fld, new_value)
            after[start:start + fld.width] = words
            plan_changes.append(safety.Change(fld.key, fld.name, fld.param, old.text, new.text, list(old_words),
                                              list(words), tier))
            if not is_command and old_words == words:
                warnings.append("WARNING: {0}: new value equals the present value".format(fld.name))
            if fld.note:
                warnings.append("note: {0}: {1}".format(fld.name, fld.note))
        # N11: never change the password by accident - "New Password" -1 = keep.
        if tbl.key == "N11" and "new_password" not in changes:
            after[2] = -1
        # The password element is filled in by execute(); keep a neutral 0 here.
        if tbl.password_element is not None:
            after[tbl.password_element - 1] = 0
        if tbl.key == "N12":
            warnings.append("WARNING: changing network settings can make the meter unreachable over Ethernet.")
        return safety.WritePlan(self.ip, tbl.key, description, plan_changes, list(before), after,
                                max(c.tier for c in plan_changes), tbl.password_element, is_command, warnings)

    # -------------------------------------------------------------------------
    # %%% Execution
    # -------------------------------------------------------------------------
    def execute(self, plan: safety.WritePlan, policy: safety.SafetyPolicy,
                password: Optional[int] = None) -> safety.WriteResult:
        """Run a plan: policy -> lock -> fresh read & stale check -> backup ->
        write -> N30 status -> read-back -> audit.  Never retries the write.

        Parameters
        ----------
        plan : WritePlan          from plan_table_write / plan_block / commands.py
        policy : SafetyPolicy     session tier
        password : int, optional  unit password (required when the table has one)
        """
        tbl = get_table(plan.table_key)
        policy.check(plan.tier)                                 # raises before anything is sent
        if plan.ip != self.ip:
            raise safety.SafetyError("plan is for {0}, client is connected to {1}".format(plan.ip, self.ip))
        password = safety.resolve_password(password, self.ip)  # 0.4.0: int or per-meter book
        if tbl.password_element is not None:
            if password is None:
                raise safety.SafetyError("{0} writes need the unit password".format(tbl.key))
            password = safety.validate_password(password)
        audit_base = {"ip": self.ip, "table": tbl.key, "description": plan.description, "tier": plan.tier,
                      "changes": [{"param": c.param, "name": c.name, "old": c.old, "new": c.new}
                                  for c in plan.changes]}
        self.ensure_element_base()                              # 0.4.0: never write at a wrong offset
        with safety.meter_lock(self.ip):
            backup_path: Optional[str] = None
            try:                                                # 0.4.0: N30 error words BEFORE the write
                status_before: Optional[List[int]] = self.block_write_status()
            except (pccc.PcccError, CspError, OSError):
                status_before = None
            if not plan.is_command:
                # Stale-plan check: the table must still look exactly as when
                # the plan was made (another tool or the Display Module may
                # have changed it in between).  The password element reads -1.
                fresh = self.read_raw(tbl)
                changed = [i + 1 for i, (a, b) in enumerate(zip(fresh, plan.words_before))
                           if a != b and (i + 1) != tbl.password_element]
                if changed:
                    safety.audit("write-refused-stale", stale_elements=changed, **audit_base)
                    return safety.WriteResult(False, "table changed since the plan was made (elements {0}); "
                                              "re-read and plan again".format(changed))
                backup_path = safety.write_backup(self.ip, tbl.key, fresh, {
                    k: v.text for k, v in self.decode(tbl, fresh).items()})
            words = list(plan.words_after)
            if tbl.password_element is not None:
                words[tbl.password_element - 1] = password
            try:
                self.write_raw(tbl, words)
            except (pccc.PcccError, CspError, OSError) as exc:
                safety.audit("write-failed", error=str(exc), backup=backup_path, **audit_base)
                return safety.WriteResult(False, "write failed: {0}".format(exc), backup_path=backup_path)
            finally:
                words = []                                      # drop the copy holding the password
            time.sleep(WRITE_SETTLE_S)
            try:
                status = self.block_write_status()
            except (pccc.PcccError, CspError, OSError) as exc:
                safety.audit("write-sent-status-unknown", error=str(exc), backup=backup_path, **audit_base)
                return safety.WriteResult(False, "write sent, but N30 could not be read: {0}".format(exc),
                                          backup_path=backup_path)
            if any(status):
                same = " (same words as before the write)" if status == status_before else ""
                safety.audit("write-rejected", write_status=status, write_status_before=status_before,
                             backup=backup_path, **audit_base)
                return safety.WriteResult(False, "meter rejected the write: N30 block-write error "
                                          "(block size id {0} = {1}, parameter {2}){3} - wrong password or value "
                                          "out of range".format(status[0], block_name(status[0]), status[1], same),
                                          status, backup_path=backup_path)
            verified: Optional[bool] = None
            mismatches: List[str] = []
            if not plan.is_command:
                back = self.read_raw(tbl)
                for ch in plan.changes:
                    start = tbl.get_field(ch.key).element - 1
                    got = back[start:start + len(ch.new_words)]
                    if [int(x) if tbl.ftype == "N" else x for x in got] != ch.new_words:
                        mismatches.append("{0}: wrote {1}, read back {2}".format(ch.name, ch.new_words, got))
                verified = not mismatches
            ok = verified is not False
            safety.audit("write-ok" if ok else "write-mismatch", write_status=status, verified=verified,
                         mismatches=mismatches, backup=backup_path, **audit_base)
            message = ("write accepted" + (" and verified by read-back" if verified else "")) if ok else \
                "write accepted but read-back differs: " + "; ".join(mismatches)
            return safety.WriteResult(ok, message, status, verified, mismatches, backup_path)

    # -------------------------------------------------------------------------
    # %%% Restore from backup
    # -------------------------------------------------------------------------
    def plan_restore(self, backup: Dict[str, Any]) -> safety.WritePlan:
        """Plan a write that puts a backed-up configuration table back.

        Only writable fields whose value differs are included, so the tier
        is the highest tier among the fields that actually change.
        """
        if backup.get("ip") != self.ip:
            raise ValueError("backup is from {0}, not {1}".format(backup.get("ip"), self.ip))
        tbl = get_table(backup["table"])
        saved = list(backup["words"])
        current = self.read_raw(tbl)
        changes: Dict[str, Any] = {}
        for fld in tbl.fields:
            if not fld.writable or fld.key == "new_password":
                continue
            start = fld.element - 1
            if current[start:start + fld.width] != saved[start:start + fld.width]:
                changes[fld.key] = decode_field(fld, saved[start:start + fld.width]).value
                if fld.kind == "enum":
                    changes[fld.key] = int(saved[start])
        if not changes:
            raise ValueError("the meter already matches the backup")
        return self._plan(tbl, current, changes, "restore from backup " + str(backup.get("saved_utc")),
                          is_command=False)


# %% ===========================================================================
#    SEVERAL METERS IN PARALLEL (reads only)
# =============================================================================
def read_meters(ips: Sequence[str], tables: Sequence[str], factory: Optional[Callable[[str], MeterAdminClient]] = None,
                max_workers: int = 8) -> Dict[str, Dict[str, Union[TableReading, Exception]]]:
    """Read the same tables from several meters concurrently.

    One worker thread and one CSP session per meter; inside a meter the
    tables are read one after another.  ``factory(ip)`` builds the client
    (default: MeterAdminClient(ip)).
    """
    make = factory or (lambda ip: MeterAdminClient(ip))

    def one(ip: str) -> Dict[str, Union[TableReading, Exception]]:
        client = make(ip)
        try:
            return client.read_tables(tables)
        except (CspError, OSError) as exc:
            return {key: exc for key in tables}
        finally:
            client.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(ips)))) as pool:
        futures = {ip: pool.submit(one, ip) for ip in ips}
        return {ip: fut.result() for ip, fut in futures.items()}


# %% ===========================================================================
#    SELF TEST (Spyder: run this cell; offline encode/decode only)
# =============================================================================
if __name__ == "__main__":
    n11 = TABLES["N11"]
    ct = n11.get_field("ct_primary")
    assert encode_field(ct, 400) == [400, 0] and decode_field(ct, [40, 1]).value == 400.0
    assert field_tier(TABLES["N31"], TABLES["N31"].get_field("setpoint_action_type"), 1) == 3
    print("client.py", __version__, "offline self-test OK")
