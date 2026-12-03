#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Powermonitor II (1403-NENET) data-table schema, transcribed from App. B.

===============================================================================
 Title          : AB Power Meter Admin - Powermonitor II data-table schema
 Filename       : ab_admin/schema_pm2.py
 Version        : 0.0.2 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-03
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : nothing beyond the standard library
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - transcribed and cross-checked against
                  Pub. 1403-IN005A-EN-P; element numbering to be confirmed
                  on a real meter with the probe (see ELEMENT NUMBERING)
===============================================================================

DESCRIPTION
-----------
One :class:`Table` per data file of the Ethernet card [1] (Table B.1) with one
:class:`Field` per parameter: manual parameter number, element number(s),
encoding (see codec.py), unit, valid write range and the SAFETY TIER needed
to change it:

    tier 0  read only (measurements, logs, diagnostics)
    tier 1  low-risk operational commands (set clock, clear min/max, sync
            demand, select harmonic / oscillograph channel, log selection)
    tier 2  configuration that does not change what is measured or what is
            switched (demand period, snapshot / oscillograph set-up, setpoints
            without relay or energy actions)
    tier 3  CRITICAL - changes measurement scaling, network reachability or
            switches outputs: Voltage Mode, PT/CT ratios, password, IP/subnet,
            KYZ pulse relay, factory reset, relay force, set energy counters,
            setpoints that drive a relay or clear energy

ELEMENT NUMBERING
-----------------
The manual numbers elements from 1 ("Element 1" = first word of the file).
SLC messages address N11:0 as the first word, so by default the client reads
manual element n at PCCC element n - 1 (``element_base = 1``).  The probe
(ab_admin_cli.py probe) reads F14 both ways and compares with the web page;
set ``--element-base 0`` if a meter proves otherwise.

TABLE SIZES
-----------
Table B.1 lists "Number of Elements" per file; for some files the detailed
tables document fewer (e.g. F15: B.1 says 33, Table B.9 ends at element 29).
``n_elements`` is the documented extent (what the client reads);
``b1_elements`` keeps the B.1 figure for reference.

REFERENCES
----------
[1] Rockwell Automation, "Bulletin 1403 Ethernet Communications Card
    Installation Instructions," Pub. 1403-IN005A-EN-P, App. B, Tables B.1-B.38.
    Local copy: PowerMeter_Manuals/abb_1403-in005_-en-p.pdf
[2] Rockwell Automation, "Bulletin 1403 Powermonitor II Instruction Sheet,"
    Pub. 1403-IN001A-US-P, Table 4.5 (signs of PF and power).

REVISION HISTORY
----------------
0.0.1  2026-12-03  First internal draft: all 26 files of Table B.1; F19 in
                   its default 46-parameter layout (Table B.13).
0.0.2  2026-12-03  Verified on Python 3.7.12 (header only; code unchanged).
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

__version__ = "0.0.2"

# %% ===========================================================================
#    DATA CLASSES
# =============================================================================
#: Number of elements each encoding occupies.
KIND_WIDTH: Dict[str, int] = {"float": 1, "int": 1, "enum": 1, "bits": 1, "password": 1,
                              "packed": 1, "reserved": 1, "me": 2, "energy5": 5, "ts4": 4}

TIER_NAMES: Dict[int, str] = {0: "read only", 1: "T1 operational", 2: "T2 configuration",
                              3: "T3 CRITICAL"}


@dataclass(frozen=True)
class Field:
    """One parameter of a data table.

    Attributes
    ----------
    key : str        unique snake_case id within the table (e.g. 'ct_primary')
    name : str       parameter name as printed in the manual
    param : str      manual parameter number ('1.6')
    element : int    first manual element number (1-based)
    kind : str       encoding, see KIND_WIDTH / codec.py
    unit : str       engineering unit ('' if none)
    enum : dict      value -> text, for kind 'enum'
    bits : dict      bit -> text, for kind 'bits'
    lo, hi : float   valid range for writes (None = not checked)
    tier : int       write tier (0 = never written by this module)
    e_range : tuple  allowed exponent range for kind 'me'
    note : str       caveats (firmware, 1403-LM availability, ...)
    """

    key: str
    name: str
    param: str
    element: int
    kind: str
    unit: str = ""
    enum: Optional[Dict[int, str]] = None
    bits: Optional[Dict[int, str]] = None
    lo: Optional[float] = None
    hi: Optional[float] = None
    tier: int = 0
    e_range: Tuple[int, int] = (0, 4)
    note: str = ""

    @property
    def width(self) -> int:
        """Number of elements the field occupies."""
        return KIND_WIDTH[self.kind]

    @property
    def elements(self) -> Tuple[int, ...]:
        """All manual element numbers of the field."""
        return tuple(range(self.element, self.element + self.width))

    @property
    def writable(self) -> bool:
        """True if the field may be changed (tier > 0)."""
        return self.tier > 0


@dataclass(frozen=True)
class Table:
    """One data file of the Ethernet card.

    Attributes
    ----------
    key : str                 'N11', 'F14', ...
    file_no : int             SLC file number
    ftype : str               'N' (16-bit int) or 'F' (float)
    title : str               manual title
    ref : str                 manual table ('Table B.2')
    access : str              'R', 'RW' or 'W' (W = command table, not read back)
    n_elements : int          documented extent (elements read / written)
    b1_elements : int         element count listed in Table B.1
    fields : tuple            Field objects in element order
    password_element : int    element that must carry the unit password on a write
    note : str                remarks
    """

    key: str
    file_no: int
    ftype: str
    title: str
    ref: str
    access: str
    n_elements: int
    b1_elements: int
    fields: Tuple[Field, ...]
    password_element: Optional[int] = None
    note: str = ""
    by_key: Dict[str, Field] = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self) -> None:
        # Frozen dataclass: fill the lookup dict in place (it is a mutable default).
        self.by_key.update({f.key: f for f in self.fields})

    @property
    def readable(self) -> bool:
        """Command tables (access 'W') are not read back."""
        return self.access in ("R", "RW")

    @property
    def writable(self) -> bool:
        return self.access in ("RW", "W")

    def get_field(self, key: str) -> Field:
        """Field by key (KeyError lists the valid keys)."""
        try:
            return self.by_key[key]
        except KeyError:
            raise KeyError("{0} has no field '{1}'; valid: {2}".format(
                self.key, key, ", ".join(self.by_key))) from None


# %% ===========================================================================
#    ENUMERATIONS AND BIT MAPS (Appendix B)
# =============================================================================
VOLTAGE_MODE = {0: "Demo", 1: "Single phase", 2: "Open Delta", 3: "3-Wire Delta", 4: "4-Wire Wye",
                5: "Direct Delta"}
SNAPSHOT_LOG_TYPE = {0: "46 parameter record", 1: "16 parameter record", 2: "8 parameter record",
                     3: "4 parameter record", 4: "3 and 7 parameter record", 5: "1 parameter record"}
SNAPSHOT_BUFFER = {0: "Fill and stop", 1: "Circular"}
OSCILLOGRAPH_TYPE = {0: "V2.10 or earlier compatible", 1: "10.8 kHz, 1 capture", 2: "10.8 kHz, 2 captures",
                     3: "5.4 kHz, 1 capture", 4: "5.4 kHz, 2 captures", 5: "2.7 kHz, 1 capture",
                     6: "2.7 kHz, 2 captures"}
PULSE_RELAY = {0: "None", 1: "Relay 1", 2: "Relay 2"}
PULSE_PARAMETER = {0: "kWh Forward", 1: "kWh Reverse", 2: "kVARh Forward", 3: "kVARh Reverse"}
PHASE_CHANNEL = {1: "Phase 1 Voltage", 2: "Phase 1 Current", 3: "Phase 2 Voltage", 4: "Phase 2 Current",
                 5: "Phase 3 Voltage", 6: "Phase 3 Current", 7: "Phase 4 Current"}
HARMONIC_CHANNEL = {1: "L1 Voltage", 2: "L1 Current", 3: "L2 Voltage", 4: "L2 Current", 5: "L3 Voltage",
                    6: "L3 Current", 7: "L4 Current"}
OSC_BUFFER = {0: "Hold", 1: "Overwrite"}
NO_YES = {0: "No", 1: "Yes"}
VAUX_MODE = {0: "AC", 1: "DC"}
ETHERNET_PORT = {0: "UTP (10BaseT)", 1: "AUI (10Base5)"}
PHASE_ROTATION = {0: "No rotation", 1: "ABC", 2: "ACB"}
IEEE519 = {-1: "Unknown", 0: "Fail", 1: "Pass"}
CARD_TYPE = {0: "none", 1: "RIO", 2: "Ethernet"}
RELAY_STATE = {0: "De-energized", 1: "Energized", 2: "Forced de-energized", 3: "Forced energized"}
RELAY_FORCE = {1: "Energize", 2: "De-energize", 4: "Remove force"}
CHRONOLOGY = {0: "Reverse", 1: "Forward"}
LOG_ID = {23: "Event log", 24: "Min/Max log", 54: "Snapshot V/I log (and 16/8/4/3+7/1 records)",
          59: "Snapshot power log"}
OSC_CHANNEL = {1: "Capture #1 V1", 2: "Capture #1 I1", 3: "Capture #1 V2", 4: "Capture #1 I2",
               5: "Capture #1 V3", 6: "Capture #1 I3", 7: "Capture #1 I4", 8: "Ch-A 12 cycle",
               9: "Ch-B 12 cycle", 10: "Reserved", 11: "Capture #2 V1", 12: "Capture #2 I1",
               13: "Capture #2 V2", 14: "Capture #2 I2", 15: "Capture #2 V3", 16: "Capture #2 I3",
               17: "Capture #2 I4"}
SETPOINT_CONDITION = {0: "Over forward", 1: "Over reverse", 2: "Under forward", 3: "Under reverse",
                      4: "Equal", 5: "Not equal"}
#: Table B.32.
SETPOINT_TYPE = {
    0: "Not used (inactive)", 1: "Voltage", 2: "Current", 3: "Voltage unbalance", 4: "Current unbalance",
    5: "Vaux voltage", 6: "Neutral (I4) current", 7: "W", 8: "VAR", 9: "VA", 10: "Total true PF",
    11: "Total displacement PF", 12: "Total distortion PF", 13: "W demand", 14: "VAR demand",
    15: "VA demand", 16: "Current demand", 17: "Type 1 predictive demand A",
    18: "Type 1 predictive demand W", 19: "Type 1 predictive demand VAR", 20: "Type 1 predictive demand VA",
    21: "Type 2 predictive demand A", 22: "Type 2 predictive demand W", 23: "Type 2 predictive demand VAR",
    24: "Type 2 predictive demand VA", 25: "Type 3 predictive demand A", 26: "Type 3 predictive demand W",
    27: "Type 3 predictive demand VAR", 28: "Type 3 predictive demand VA", 29: "Frequency",
    30: "Phase rotation", 31: "K-factor: voltage", 32: "K-factor: current", 33: "K-factor: neutral current",
    34: "Crest factor: voltage", 35: "Crest factor: current", 36: "Crest factor: neutral current",
    37: "TIF: voltage", 38: "TIF: current", 39: "TIF: neutral current", 40: "IEEE THD: voltage",
    41: "IEEE THD: current", 42: "IEEE THD: neutral current", 43: "IEC THD: voltage",
    44: "IEC THD: current", 45: "IEC THD: neutral current", 46: "IEEE519: voltage",
    47: "IEEE519: current", 48: "IEEE519: neutral current", 49: "Status input 1", 50: "Status input 2",
    51: "Status input 3", 52: "Status input 4", 53: "Any status input", 54: "Battery usage timer",
    55: "True PF quadrant 1", 56: "True PF quadrant 2", 57: "True PF quadrant 3", 58: "True PF quadrant 4"}
#: Table B.33.
SETPOINT_ACTION = {0: "No action", 1: "Activate relay 1 and output flag 1",
                   2: "Activate relay 2 and output flag 2",
                   **{n: "Activate output flag {0}".format(n) for n in range(3, 17)},
                   17: "Initiate waveform capture buffer #1", 18: "Perform snapshot",
                   19: "Clear kW-HR power counter", 20: "Clear kVAR-HR power counter",
                   21: "Initiate waveform capture buffer #2"}
#: Setpoint actions that switch a relay or clear revenue counters -> tier 3.
SETPOINT_ACTIONS_CRITICAL = frozenset({1, 2, 19, 20})
#: Table B.35 / B.36 / B.37.
STATUS_INPUT_BITS = {0: "Status input 1 active", 1: "Status input 2 active", 2: "Status input 3 active",
                     3: "Status input 4 active"}
ALARM_BITS = {b: "Alarm input {0} active".format(b + 1) for b in range(16)}
SETPOINT_STATUS_BITS = {9: "Waiting for release", 10: "Limit met for release", 11: "Setpoint asserted",
                        12: "Waiting for assert", 13: "Limit met for assert", 14: "Setpoint released",
                        15: "Setpoint active"}
OPTION_BITS = {0: "High voltage (A)", 1: "Low voltage (B)", 2: "1 A device", 3: "5 A device"}
GP_STATUS_BITS = {0: "Oscillograph capture #1 ready", 1: "Snapshot buffer full",
                  2: "Capture #1 triggered by setpoint", 3: "Oscillograph capture #2 ready",
                  4: "Capture #2 triggered by setpoint"}
#: Table B.6 - N13 command word 1.
CMD1_BITS = {0: "Clear snapshot log", 1: "Clear Min_Max log", 2: "Restore factory default configuration",
             3: "Clear hold of oscillograph capture #1", 4: "Initiate oscillograph capture #1",
             5: "Force self test", 6: "Clear status input counter 1", 7: "Clear status input counter 2",
             8: "Clear status input counter 3", 9: "Clear status input counter 4",
             10: "Clear battery usage timer", 12: "Synchronize demand interval",
             13: "Clear hold of oscillograph capture #2", 14: "Initiate oscillograph capture #2"}
#: Table B.7 - N13 command word 2.
CMD2_BITS = {0: "Set analysis channel request (DV1)", 1: "Set oscillogram channel request (DV2)",
             2: "Set W hours (DV3)", 3: "Set VAR hours (DV4)", 5: "Set time (DV6)", 6: "Relay 1 (DV7)",
             7: "Relay 2 (DV8)", 8: "Select setpoint number (DV9)"}
#: Table B.22 - Min/Max log parameter identifiers (N22 parameter 12.4).
MINMAX_PARAMETERS = {
    1: "L1 current", 2: "L2 current", 3: "L3 current", 4: "L4 (neutral) current", 5: "3-phase average current",
    6: "Positive sequence current", 7: "Negative sequence current", 8: "Percent current unbalance",
    9: "L1-L2 voltage", 10: "L2-L3 voltage", 11: "L3-L1 voltage", 12: "Auxiliary voltage",
    13: "3-phase average L-L voltage", 14: "Positive sequence voltage", 15: "Negative sequence voltage",
    16: "Percent voltage unbalance", 17: "L1-N voltage", 18: "L2-N voltage", 19: "L3-N voltage",
    20: "3-phase average L-N voltage", 21: "Frequency", 22: "L1 watts", 23: "L2 watts", 24: "L3 watts",
    25: "Total watts", 26: "L1 VAR", 27: "L2 VAR", 28: "L3 VAR", 29: "Total VAR", 30: "L1 VA", 31: "L2 VA",
    32: "L3 VA", 33: "Total VA", 34: "L1 true PF", 35: "L2 true PF", 36: "L3 true PF", 37: "Total true PF",
    38: "L1 displacement PF", 39: "L2 displacement PF", 40: "L3 displacement PF",
    41: "Total displacement PF", 42: "L1 distortion PF", 43: "L2 distortion PF", 44: "L3 distortion PF",
    45: "Total distortion PF", 46: "Demand current", 47: "Demand watts", 48: "Demand VAR", 49: "Demand VA",
    50: "L1 voltage IEEE THD", 51: "L1 voltage IEC THD", 52: "L1 voltage TIF", 53: "L1 voltage crest factor",
    54: "L1 voltage K-factor", 55: "L1 current IEEE THD", 56: "L1 current IEC THD", 57: "L1 current TIF",
    58: "L1 current crest factor", 59: "L1 current K-factor", 60: "L2 voltage IEEE THD",
    61: "L2 voltage IEC THD", 62: "L2 voltage TIF", 63: "L2 voltage crest factor", 64: "L2 voltage K-factor",
    65: "L2 current IEEE THD", 66: "L2 current IEC THD", 67: "L2 current TIF", 68: "L2 current crest factor",
    69: "L2 current K-factor", 70: "L3 voltage IEEE THD", 71: "L3 voltage IEC THD", 72: "L3 voltage TIF",
    73: "L3 voltage crest factor", 74: "L3 voltage K-factor", 75: "L3 current IEEE THD",
    76: "L3 current IEC THD", 77: "L3 current TIF", 78: "L3 current crest factor", 79: "L3 current K-factor",
    80: "L4 current IEEE THD", 81: "L4 current IEC THD", 82: "L4 current TIF", 83: "L4 current crest factor",
    84: "L4 current K-factor"}


# %% ===========================================================================
#    FIELD CONSTRUCTORS (short helpers keep the tables readable)
# =============================================================================
def _key(name: str) -> str:
    """snake_case key from a manual parameter name."""
    text = name.lower().replace("%", "pct").replace("#", "no").replace("-", "_")
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text


def F(param: str, name: str, el: int, unit: str = "", note: str = "") -> Field:
    """Float element (F files)."""
    return Field(_key(name), name, param, el, "float", unit, note=note)


def I(param: str, name: str, el: int, unit: str = "", lo: Optional[float] = None,  # noqa: E741,E743
      hi: Optional[float] = None, tier: int = 0, note: str = "") -> Field:
    """16-bit integer element."""
    return Field(_key(name), name, param, el, "int", unit, lo=lo, hi=hi, tier=tier, note=note)


def E(param: str, name: str, el: int, enum: Dict[int, str], tier: int = 0, note: str = "") -> Field:
    """Enumerated element; the write range is the set of enum keys."""
    return Field(_key(name), name, param, el, "enum", "", enum=enum, lo=min(enum), hi=max(enum),
                 tier=tier, note=note)


def B(param: str, name: str, el: int, bits: Dict[int, str], tier: int = 0, note: str = "") -> Field:
    """Bit-field element."""
    return Field(_key(name), name, param, el, "bits", "", bits=bits, tier=tier, note=note)


def ME(param: str, name: str, el: int, unit: str = "", lo: Optional[float] = None,
       hi: Optional[float] = None, tier: int = 0, e_range: Tuple[int, int] = (0, 4), note: str = "") -> Field:
    """Mantissa/exponent pair (two elements)."""
    return Field(_key(name), name, param, el, "me", unit, lo=lo, hi=hi, tier=tier, e_range=e_range, note=note)


def TS(param: str, name: str, el: int, tier: int = 0) -> Field:
    """Four-element time stamp (writable only in the N13 set-time command)."""
    return Field(_key(name), name, param, el, "ts4", tier=tier)


def EN5(param: str, name: str, el: int, unit: str) -> Field:
    """Five-element energy counter."""
    return Field(_key(name), name, param, el, "energy5", unit)


def PW(param: str, el: int) -> Field:
    """Present unit password element (write only; reads return -1)."""
    return Field("present_unit_password", "Present Unit Password", param, el, "password",
                 note="-1 on read; 0 ... 9999 required on write (supplied at write time, never stored)")


def R(el: int) -> Field:
    """Reserved word."""
    return Field("reserved_{0}".format(el), "Reserved", "", el, "reserved")


def _floats(prefix: str, start_param: int, first_el: int, names_units: List[Tuple[str, str]]) -> List[Field]:
    """Consecutive float fields; parameter numbers prefix.start_param ..."""
    return [F("{0}.{1}".format(prefix, start_param + i), n, first_el + i, u) for i, (n, u) in enumerate(names_units)]


# %% ===========================================================================
#    SHARED FIELD LISTS
# =============================================================================
_VI_FIELDS = [("L1 Current", "A"), ("L2 Current", "A"), ("L3 Current", "A"), ("L4 (Neutral) Current", "A"),
              ("3-Phase Average Current", "A"), ("Positive Sequence Current", "A"),
              ("Negative Sequence Current", "A"), ("Percent Current Unbalance", "%"),
              ("L1 to L2 Voltage", "V"), ("L2 to L3 Voltage", "V"), ("L3 to L1 Voltage", "V"),
              ("AUX Voltage", "V"), ("3-Phase Average Voltage (L-L)", "V"), ("Positive Sequence Voltage", "V"),
              ("Negative Sequence Voltage", "V"), ("Percent Voltage Unbalance", "%"), ("L1-N Voltage", "V"),
              ("L2-N Voltage", "V"), ("L3-N Voltage", "V"), ("3-Phase Average Voltage (L-N)", "V")]
_POWER_FIELDS = [("L1 Real Power", "W"), ("L2 Real Power", "W"), ("L3 Real Power", "W"),
                 ("Total Real Power", "W"), ("L1 Reactive Power", "VAR"), ("L2 Reactive Power", "VAR"),
                 ("L3 Reactive Power", "VAR"), ("Total Reactive Power", "VAR"), ("L1 Apparent Power", "VA"),
                 ("L2 Apparent Power", "VA"), ("L3 Apparent Power", "VA"), ("Total Apparent Power", "VA"),
                 ("L1 True PF", "%"), ("L2 True PF", "%"), ("L3 True PF", "%"), ("Total True PF", "%"),
                 ("L1 Displacement PF", "%"), ("L2 Displacement PF", "%"), ("L3 Displacement PF", "%"),
                 ("Total Displacement PF", "%"), ("L1 Distortion PF", "%"), ("L2 Distortion PF", "%"),
                 ("L3 Distortion PF", "%"), ("Total Distortion PF", "%")]
_DEMAND_FIELDS = [("Demand Current", "A"), ("Demand Power", "W"), ("Demand Reactive Power", "VAR"),
                  ("Demand Apparent Power", "VA")] + [
    ("Projected No. {0} Demand {1}".format(n, q), u) for n in (1, 2, 3)
    for q, u in (("Current", "A"), ("Power", "W"), ("Reactive Power", "VAR"), ("Apparent Power", "VA"))] + [
    ("Elapsed Time", "")]
_PF_NOTE = "Signed: lead (+) / lag (-), Pub. 1403-IN001A Table 4.5"


def _with_pf_note(fields: List[Field]) -> List[Field]:
    """Attach the PF sign note to every PF field."""
    return [Field(f.key, f.name, f.param, f.element, f.kind, f.unit, note=_PF_NOTE)
            if f.name.endswith("True PF") or f.name.endswith("Displacement PF") else f for f in fields]


# %% ===========================================================================
#    TABLES
# =============================================================================
_FW3 = "firmware V3.00 or later"
_MM = "1403-MM only"

N11 = Table("N11", 11, "N", "Device Configuration", "Table B.2", "RW", 44, 44, tuple([
    E("1.1", "Voltage Mode", 1, VOLTAGE_MODE, tier=3, note="Must match the wiring diagram (IN001A ch. 2)"),
    PW("1.2", 2),
    I("1.3", "New Password", 3, lo=-1, hi=9999, tier=3, note="-1 = keep the present password"),
    ME("1.4", "PT Primary", 4, "V", 1, 10_000_000, tier=3),
    I("1.5", "PT Secondary", 6, "V", 1, 999, tier=3),
    ME("1.6", "CT Primary", 7, "A", 1, 10_000_000, tier=3),
    I("1.7", "CT Secondary", 9, "A", 1, 999, tier=3),
    ME("1.8", "Analog Input PT Primary", 10, "V", 1, 10_000_000, tier=3),
    I("1.9", "Analog Input PT Secondary", 12, "V", 1, 999, tier=3),
    ME("1.10", "Neutral CT Primary", 13, "A", 1, 10_000_000, tier=3),
    I("1.11", "Neutral CT Secondary", 15, "A", 1, 999, tier=3),
    I("1.12", "Demand Period Length", 16, "min", -99, 99, tier=2, note="negative = external sync"),
    I("1.13", "Number of Demand Periods", 17, "", 1, 15, tier=2),
    E("1.14", "Snapshot Log Type", 18, SNAPSHOT_LOG_TYPE, tier=2, note=_FW3),
    I("1.15", "Snapshot Interval Hours", 19, "h", 0, 32767, tier=2),
    I("1.16", "Snapshot Interval Minutes", 20, "min", 0, 32767, tier=2),
    I("1.17", "Snapshot Interval Seconds", 21, "s", 0, 32767, tier=2),
    E("1.18", "Snapshot Buffer Type", 22, SNAPSHOT_BUFFER, tier=2),
    I("1.19", "Snapshot Param 1", 23, "", 0, 64, tier=2, note="Table B.3; " + _FW3),
    I("1.20", "Snapshot Param 2", 24, "", 0, 64, tier=2, note="Table B.3; " + _FW3),
    I("1.21", "Snapshot Param 3", 25, "", 0, 64, tier=2, note="Table B.3; " + _FW3),
    E("1.22", "Oscillograph Type", 26, OSCILLOGRAPH_TYPE, tier=2, note=_FW3),
    I("1.23", "Oscillograph Overwrite Timeout", 27, "min", 1, 4320, tier=2, note=_FW3),
    E("1.24", "Output Pulse Relay No", 28, PULSE_RELAY, tier=3, note="Drives a relay output (KYZ)"),
    E("1.25", "Output Pulse Parameter", 29, PULSE_PARAMETER, tier=3),
    I("1.26", "Output Pulse Increment", 30, "", 1, 32766, tier=3),
    I("1.27", "Output Pulse Width", 31, "ms", 0, 2000, tier=3, note="0 or 40 ... 2000; 0 = transitional KYZ"),
    E("1.28", "Ch A 12 Cycle Oscillogram", 32, PHASE_CHANNEL, tier=2, note=_MM),
    E("1.29", "Ch B 12 Cycle Oscillogram", 33, PHASE_CHANNEL, tier=2, note=_MM),
    E("1.30", "Oscillograph Buffer Type", 34, OSC_BUFFER, tier=2, note=_MM),
    I("1.31", "Pretrigger Cycles 12 Cycle Oscillogram", 35, "cycles", -1, 8, tier=2, note=_MM),
    ME("1.32", "IEEE 519 Max Short Circuit Current", 36, "A", 0, 10_000_000, tier=2, note=_MM),
    ME("1.33", "IEEE 519 Max Demand Load Current", 38, "A", 0, 10_000_000, tier=2, note=_MM),
    E("1.34", "Save Status Changes to Event Log", 40, NO_YES, tier=2),
    E("1.35", "Vaux Voltage Mode", 41, VAUX_MODE, tier=2),
    I("1.36", "Filter Mode or Enable THD", 42, "", 0, 3, tier=2, note="1403-MM: 1 ... 3; 1403-LM: 0 ... 1"),
    E("1.37", "Enable Min_Max Log", 43, NO_YES, tier=2),
    R(44)]), password_element=2,
    note="Writing re-sends the whole table; New Password is forced to -1 unless changed explicitly (T3).")

N12 = Table("N12", 12, "N", "Communications Configuration", "Table B.4", "RW", 30, 30, tuple([
    I("2.1", "IP Address Byte a", 1, "", 0, 255, tier=3),
    I("2.2", "IP Address Byte b", 2, "", 0, 255, tier=3),
    I("2.3", "IP Address Byte c", 3, "", 0, 255, tier=3),
    I("2.4", "IP Address Byte d", 4, "", 0, 255, tier=3),
    R(5), R(6), R(7), R(8),
    I("2.9", "Subnet Mask Byte a", 9, "", 0, 255, tier=3),
    I("2.10", "Subnet Mask Byte b", 10, "", 0, 255, tier=3),
    I("2.11", "Subnet Mask Byte c", 11, "", 0, 255, tier=3),
    I("2.12", "Subnet Mask Byte d", 12, "", 0, 255, tier=3),
    E("2.13", "Physical Ethernet Port", 13, ETHERNET_PORT, tier=3),
    I("2.14", "Keep Alive Time", 14, "s", 5, 3600, tier=3),
    I("2.15", "Inactivity Time", 15, "min", 0, 1440, tier=3, note="0 = disabled; card REBOOTS after this idle time"),
    R(16), R(17), R(18), R(19), R(20),
    PW("2.21", 21)] + [R(e) for e in range(22, 31)]), password_element=21,
    note="A wrong IP / subnet makes the meter unreachable over Ethernet (fix only at the Display Module).")

N13 = Table("N13", 13, "N", "Command Data Table (write only)", "Tables B.5-B.7", "W", 22, 22, tuple([
    B("3.1", "Command Word 1", 1, CMD1_BITS, tier=1),
    B("3.2", "Command Word 2", 2, CMD2_BITS, tier=1),
    E("3.3", "Harmonic Analysis Channel", 3, HARMONIC_CHANNEL, tier=1),
    E("3.4", "Oscillograph Channel Request", 4, OSC_CHANNEL, tier=1, note="Not on 1403-LM"),
    ME("3.5", "W Hour Data for Set Command", 5, "kWh", tier=3, e_range=(0, 8)),
    ME("3.6", "VAR Hour Data for Set Command", 7, "kVARh", tier=3, e_range=(0, 8)),
    R(9), R(10),
    TS("3.8", "Time for Set Command", 11, tier=1),
    E("3.9", "Force Specifics Relay 1", 15, RELAY_FORCE, tier=3),
    E("3.10", "Force Specifics Relay 2", 16, RELAY_FORCE, tier=3),
    I("3.11", "Setpoint Number", 17, "", 1, 20, tier=1),
    PW("3.12", 18), R(19), R(20), R(21), R(22)]), password_element=18,
    note="Write-only command table; commands.py builds it - never edit it field by field.")

F14 = Table("F14", 14, "F", "Voltage/Current Data", "Table B.8", "R", 29, 29, tuple(
    [TS("4.1", "Time Stamp", 1)] + _floats("4", 2, 5, _VI_FIELDS) + [
        R(25), F("4.23", "Last Cycle Frequency", 26, "Hz"), E("4.24", "Phase Rotation", 27, PHASE_ROTATION),
        R(28), R(29)]))

F15 = Table("F15", 15, "F", "Real-Time Power Data", "Table B.9", "R", 29, 33, tuple(
    [TS("5.1", "Time Stamp", 1)] + _with_pf_note(_floats("5", 2, 5, _POWER_FIELDS)) + [R(29)]),
    note="Distortion / displacement PF update at the harmonic-analysis rate.")

N16 = Table("N16", 16, "N", "Cumulative Power Data", "Table B.10", "R", 45, 45, tuple([
    TS("6.1", "Time Stamp", 1), EN5("6.2", "kW Hours Forward", 5, "kWh"), EN5("6.3", "kW Hours Reverse", 10, "kWh"),
    EN5("6.4", "kW Hours Net", 15, "kWh"), EN5("6.5", "kVAR Hours Forward", 20, "kVARh"),
    EN5("6.6", "kVAR Hours Reverse", 25, "kVARh"), EN5("6.7", "kVAR Hours Net", 30, "kVARh")] +
    [R(e) for e in range(35, 46)]))

F17 = Table("F17", 17, "F", "Demand Data", "Table B.11", "R", 23, 23, tuple(
    [TS("7.1", "Time Stamp", 1)] + _floats("7", 2, 5, _DEMAND_FIELDS) + [R(22), R(23)]))

N18 = Table("N18", 18, "N", "Event Log", "Table B.12", "R", 23, 23, tuple([
    TS("8.1", "Event Time Log Stamp", 1), I("8.2", "Event Type Value", 5), I("8.3", "Event Code Value", 6),
    E("8.4", "Setpoint Type", 7, SETPOINT_TYPE), E("8.5", "Setpoint Evaluation Condition", 8, SETPOINT_CONDITION),
    ME("8.6", "Setpoint Level", 9, e_range=(-21, 21)), I("8.7", "Setpoint Action Release Delay", 11),
    E("8.8", "Setpoint Action", 12, SETPOINT_ACTION), I("8.9", "Number of Event Logs Requested", 13),
    I("8.10", "Number of Event Log Received", 14), I("8.11", "Number of Event Log Being Returned", 15),
    I("8.12", "Internal Identifier", 16)] + [R(e) for e in range(17, 24)]),
    note="Select with N22 (log id 23); each read returns the next record.")

F19 = Table("F19", 19, "F", "Snapshot V/I Log (46-parameter record)", "Table B.13", "R", 32, 32, tuple(
    [TS("9.1", "Timestamp of Snapshot Record", 1), R(5)] + _floats("9", 3, 6, _VI_FIELDS) + [
        R(26), F("9.24", "Last Cycle Frequency", 27, "Hz"), E("9.25", "Phase Rotation", 28, PHASE_ROTATION),
        F("9.26", "Number of Snapshot Logs Requested", 29), F("9.27", "Number of Snapshot Log Received", 30),
        F("9.28", "Number of Snapshot Log Being Returned", 31), F("9.29", "Internal Identifier", 32)]),
    note="Layout for Snapshot Log Type 0 (default). Types 1-5 (Tables B.14-B.18) are returned raw.")

F20 = Table("F20", 20, "F", "Power Snapshot Log", "Table B.19", "R", 34, 34, tuple(
    [TS("10.1", "Snapshot Log Time Stamp", 1), R(5)] + _with_pf_note(_floats("10", 3, 6, _POWER_FIELDS)) + [
        F("10.27", "Number of Snapshot Logs Requested", 30), F("10.28", "Number of Snapshot Log Received", 31),
        F("10.29", "Number of Snapshot Log Being Returned", 32), F("10.30", "Internal Identifier", 33), R(34)]),
    note="Select with N22 (log id 59).")

N21 = Table("N21", 21, "N", "Min_Max Log", "Table B.20", "R", 24, 24, tuple([
    TS("11.1", "Time Stamp of Last Min Max Reset", 1), TS("11.2", "Time Stamp of MIN", 5),
    ME("11.3", "MIN Value", 9, e_range=(-21, 21)), TS("11.4", "Time Stamp of MAX", 11),
    ME("11.5", "MAX Value", 15, e_range=(-21, 21)), I("11.6", "Number of Min Max Logs Requested", 17),
    I("11.7", "Number of Min Max Log Received", 18), I("11.8", "Number of Min Max Log Being Returned", 19)] +
    [R(e) for e in range(20, 25)]),
    note="Parameter selected with N22 12.4 (identifiers: MINMAX_PARAMETERS, Table B.22).")

N22 = Table("N22", 22, "N", "Log Selection Command (write only)", "Table B.21", "W", 9, 9, tuple([
    E("12.1", "Selected Log", 1, LOG_ID, tier=1), I("12.2", "Maximum Number of Data Sets", 2, "", 1, 1861, tier=1),
    E("12.3", "Chronology of Returned Data", 3, CHRONOLOGY, tier=1),
    I("12.4", "First Min Max Parameter", 4, "", 1, 84, tier=1),
    I("12.5", "Snapshot Starting Record Offset", 5, "", 0, 1860, tier=1, note=_FW3),
    R(6), R(7), R(8), R(9)]))

#: Harmonic ordinals of the even / odd tables (fundamental first).
_EVEN = [2 * k for k in range(1, 21)]                 # 2 ... 40  -> elements 9 ... 28
_ODD = [2 * k + 1 for k in range(1, 21)]              # 3 ... 41  -> elements 9 ... 28


def _harmonic_table(key: str, file_no: int, title: str, ref: str, prefix: str, what: str, unit: str,
                    orders: List[int], n_el: int, b1: int, with_summary: bool) -> Table:
    """F23 ... F28: identical layout per channel (selected with N13 element 3)."""
    fields: List[Field] = []
    if with_summary:
        fields += [F(prefix + ".1", "IEEE Total Harmonic Distortion", 1, "%"),
                   F(prefix + ".2", "IEC Total Harmonic Distortion", 2, "%"),
                   E(prefix + ".3", "Meets IEEE 519", 3, IEEE519, note="Not on 1403-LM"),
                   F(prefix + ".4", "TIF", 4), F(prefix + ".5", "Crest Factor", 5), F(prefix + ".6", "K Factor", 6)]
    else:
        fields += [R(e) for e in range(1, 7)]
    fields.append(E(prefix + ".7", "Channel Number", 7, HARMONIC_CHANNEL))
    fields.append(F(prefix + ".8", "{0} Fundamental".format(what), 8, unit))
    for i, order in enumerate(orders):
        fields.append(F("{0}.{1}".format(prefix, 9 + i), "{0} H{1}".format(what, order), 9 + i, unit))
    fields.append(F(prefix + ".29", "FFT Reference Number", 29))
    fields += [R(e) for e in range(30, n_el + 1)]
    return Table(key, file_no, "F", title, ref, "R", n_el, b1, tuple(fields),
                 note="Channel chosen by command 'harmonic channel' (N13 el. 3 + DV1); not on 1403-LM.")


F23 = _harmonic_table("F23", 23, "Even Harmonic Distortion", "Table B.23", "13", "Distortion", "%", _EVEN, 32, 32, True)
F24 = _harmonic_table("F24", 24, "Odd Harmonic Distortion", "Table B.24", "14", "Distortion", "%", _ODD, 32, 32, True)
F25 = _harmonic_table("F25", 25, "Even Harmonic Magnitude", "Table B.25", "15", "Magnitude", "", _EVEN, 31, 31, True)
F26 = _harmonic_table("F26", 26, "Odd Harmonic Magnitude", "Table B.26", "16", "Magnitude", "", _ODD, 30, 30, True)
F27 = _harmonic_table("F27", 27, "Even Harmonic Phase Angle", "Table B.27", "17", "Phase", "deg", _EVEN, 30, 30, False)
F28 = _harmonic_table("F28", 28, "Odd Harmonic Phase Angle", "Table B.28", "18", "Phase", "deg", _ODD, 29, 29, False)

N29 = Table("N29", 29, "N", "Waveform Capture Data", "Table B.29", "R", 63, 63, tuple(
    [TS("19.1", "Time Stamp of Oscillogram", 1), E("19.2", "Channel Number", 5, OSC_CHANNEL),
     I("19.3", "Channel Data Count", 6), I("19.4", "Oscillogram Chronological Reference Number", 7),
     I("19.5", "Oscillogram Block Number", 8), E("19.6", "Actual Channel Number", 9, HARMONIC_CHANNEL)] +
    [I("19.{0}".format(7 + i), "Data Point {0}".format(1 + i), 10 + i, "counts") for i in range(48)] +
    [R(e) for e in range(58, 64)]),
    note="Not on 1403-LM. Scale: value x (Vmax|Imax x sqrt(2) / 4095) x primary/secondary (Table B.29 equation).")

N30 = Table("N30", 30, "N", "Diagnostic Data (self-test results)", "Table B.30", "R", 39, 39, tuple([
    TS("20.1", "Time Stamp of Diagnostic Data", 1), I("20.2", "Bulletin Number", 5),
    I("20.3", "Master Module FRN", 6), B("20.4", "Options Bit Field", 7, OPTION_BITS),
    I("20.5", "Summary Status", 8), I("20.6", "Master Module ROM Status", 9), I("20.7", "Master Module RAM Status", 10),
    I("20.8", "NV RAM Status", 11), I("20.9", "Power Supply Check", 12), I("20.10", "Data Acquisition", 13),
    I("20.11", "Master Module Watchdog Timer", 14), I("20.12", "Real Time Clock Status", 15), R(16), R(17),
    I("20.15", "Battery Usage", 18), I("20.16", "Smart Communication Card Status", 19), R(20),
    E("20.18", "Smart Communication Card Type", 21, CARD_TYPE), I("20.19", "Smart Communication Card FRN", 22),
    I("20.20", "Number of Display Modules", 23), I("20.21", "Display Module Status", 24),
    I("20.22", "Display Module Self Test Word 1", 25), I("20.23", "Display Module Self Test Word 2", 26),
    I("20.24", "Display Module 1 FRN", 27), I("20.25", "Display Module 2 FRN", 28),
    I("20.26", "Display Module 3 FRN", 29),
    ME("20.27", "Auxiliary Frequency", 30, "Hz", e_range=(-32, 32),
       note="Exponent range printed as 0 ... 32; decoded as m x 10^e - check against the display"),
    E("20.28", "Fiber Loop Back Test", 32, {0: "Fail", 1: "Pass"}), I("20.29", "EEPROM Status", 33),
    I("20.30", "Device ID", 34), B("20.31", "General Purpose Status Bits", 35, GP_STATUS_BITS),
    I("20.32", "Block Write Error Block Size ID", 36, note="0 = OK, else the table of the failed write"),
    I("20.33", "Block Write Error Parameter Number", 37, note="0 = OK, else the offending parameter"),
    R(38), R(39)]),
    note="Elements 36/37 report the result of the LAST block write (Rockwell sample ladder, App. C).")

N31 = Table("N31", 31, "N", "Setpoint Setup", "Table B.31", "RW", 20, 20, tuple([
    I("21.1", "Setpoint Number", 1, "", 1, 20, tier=2), E("21.2", "Setpoint Type", 2, SETPOINT_TYPE, tier=2),
    E("21.3", "Setpoint Evaluation Condition", 3, SETPOINT_CONDITION, tier=2),
    ME("21.4", "Setpoint High Limit", 4, "", 0, 1_000_000, tier=2, e_range=(0, 2)),
    ME("21.5", "Setpoint Low Limit", 6, "", 0, 1_000_000, tier=2, e_range=(0, 2)),
    I("21.6", "Setpoint Action Delay", 8, "", 0, 9999, tier=2),
    I("21.7", "Setpoint Release Delay", 9, "", 0, 9999, tier=2),
    E("21.8", "Setpoint Action Type", 10, SETPOINT_ACTION, tier=2,
      note="Actions 1, 2 (relays) and 19, 20 (clear energy) raise the write to T3"),
    PW("21.9", 11)] + [R(e) for e in range(12, 21)]), password_element=11,
    note="Read returns the setpoint chosen with command 'select setpoint' (N13 el. 17 + DV9).")

N32 = Table("N32", 32, "N", "Relay/Setpoint Status", "Table B.34", "R", 38, 38, tuple(
    [TS("22.1", "Time Stamp", 1), E("22.2", "Relay 1 Status", 5, RELAY_STATE),
     E("22.3", "Relay 2 Status", 6, RELAY_STATE), B("22.4", "Alarm Word", 7, ALARM_BITS),
     B("22.5", "Status Inputs", 8, STATUS_INPUT_BITS)] +
    [I("22.{0}".format(6 + i), "Counter Status Input {0}".format(1 + i), 9 + i) for i in range(4)] +
    [B("22.{0}".format(10 + i), "Setpoint {0} Status".format(1 + i), 13 + i, SETPOINT_STATUS_BITS)
     for i in range(20)] + [R(e) for e in range(33, 39)]),
    note="Setpoint status bits 0-7 = assert counter (Table B.37).")

F40 = Table("F40", 40, "F", "Combined Real-Time Data", "Table B.38", "R", 94, 94, tuple(
    [TS("23.1", "Time Stamp VI", 1)] + _floats("23", 2, 5, _VI_FIELDS) +
    [R(25), F("23.23", "Last Cycle Frequency", 26, "Hz"), E("23.24", "Phase Rotation", 27, PHASE_ROTATION),
     R(28), R(29), R(30), R(31), TS("23.29", "Time Stamp Power", 32)] +
    _with_pf_note(_floats("23", 30, 36, _POWER_FIELDS)) + [R(e) for e in range(60, 70)] +
    [TS("23.64", "Time Stamp Demand", 70)] + _floats("23", 65, 74, _DEMAND_FIELDS) + [R(e) for e in range(91, 95)]),
    note="Larger than one PCCC reply: read in chunks.")

#: All tables, by key, in Table B.1 order.
TABLES: Dict[str, Table] = {t.key: t for t in (N11, N12, N13, F14, F15, N16, F17, N18, F19, F20, N21, N22,
                                               F23, F24, F25, F26, F27, F28, N29, N30, N31, N32, F40)}

#: Web page (monitor TABLE_NAMES index) -> closest data file, for compare.py.
WEB_PAGE_TO_TABLE: Dict[int, str] = {0: "N11", 1: "N12", 2: "F14", 3: "F15", 4: "N16", 5: "F17", 6: "N30",
                                     7: "F19", 8: "F20", 9: "N21", 10: "N30"}


def get_table(key: str) -> Table:
    """Table by key, case-insensitive ('f14' works); KeyError lists the keys."""
    try:
        return TABLES[key.upper()]
    except KeyError:
        raise KeyError("unknown table '{0}'; valid: {1}".format(key, ", ".join(TABLES))) from None


def validate_schema() -> List[str]:
    """Consistency checks: unique keys, no overlapping / out-of-range elements.

    Returns a list of problems (empty = consistent); used by the tests.
    """
    problems: List[str] = []
    for table in TABLES.values():
        seen: Dict[int, str] = {}
        keys = set()
        for fld in table.fields:
            if fld.key in keys:
                problems.append("{0}: duplicate key {1}".format(table.key, fld.key))
            keys.add(fld.key)
            for el in fld.elements:
                if el in seen:
                    problems.append("{0}: element {1} used by {2} and {3}".format(table.key, el, seen[el], fld.key))
                seen[el] = fld.key
                if el > table.n_elements:
                    problems.append("{0}: {1} element {2} > n_elements {3}".format(
                        table.key, fld.key, el, table.n_elements))
        missing = sorted(set(range(1, table.n_elements + 1)) - set(seen))
        if missing:
            problems.append("{0}: undocumented elements {1}".format(table.key, missing))
        if table.password_element is not None and seen.get(table.password_element) != "present_unit_password":
            problems.append("{0}: password element mismatch".format(table.key))
    return problems


# %% ===========================================================================
#    SELF TEST (Spyder: run this cell)
# =============================================================================
if __name__ == "__main__":
    issues = validate_schema()
    print("schema_pm2.py", __version__, "-", len(TABLES), "tables,",
          sum(len(t.fields) for t in TABLES.values()), "fields;", "consistent" if not issues else issues)
