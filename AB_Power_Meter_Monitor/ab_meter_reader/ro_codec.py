#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Value encodings used by the Powermonitor II data tables.

===============================================================================
 Title          : AB Meter Reader - decoders
 Filename       : ab_meter_reader/ro_codec.py
 Version        : 0.0.1 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-04
 Modified       : 2026-12-04
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : nothing beyond the standard library
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - unit tested offline
===============================================================================

DESCRIPTION
-----------
The 1403-NENET data tables [1] App. B use a handful of encodings.  Each has a
decoder (words -> engineering value) and, where the table is writable, an
encoder (value -> words) that REFUSES values it cannot represent exactly
rather than silently rounding a configuration value:

  float     F-file element, IEEE-754 single (already decoded by pccc.py)
  int       one signed 16-bit word
  me        two words "mantissa, exponent":  value = m x 10^e
            e.g. PT primary 13 800 V -> (1380, 1);  manual range m 0...9999,
            e 0...4 (configuration) or +/-0...21 (logged levels)
  energy5   five words, base-1000 groups (modulus 10^0, 10^3, 10^6, 10^9,
            10^12; Table B.10):  value = sum(w_i x 1000^i)
  packed    one word holding two bytes: high = value // 256, low = value % 256
            (Month,Date / Hour,Minute / Seconds,Hundredths - Table B.14 note)
  ts4       four elements Year | Month,Date | Hour,Minute | Sec,Hundredths
  bits      a 16-bit word decoded through a {bit: text} map
  enum      an integer decoded through a {value: text} map
  bytes2    one word packed "8-bit, 8-bit" as written by commands (time set)

Mantissa-exponent encoding, derivation
--------------------------------------
For a value V > 0 the encoder looks for the smallest exponent e in the
allowed range such that m = V / 10^e is an integer with |m| <= 9999:

    m = V x 10^(-e),  e = e_min ... e_max,  accept the first e with
    m in Z and |m| <= m_max

so 120 -> (120, 0), 13 800 -> (1380, 1), 10 000 000 -> (1000, 4).  Values with
a fractional part (e.g. 120.5 V) cannot be stored when e_min = 0 and are
rejected with a clear message.

REFERENCES
----------
[1] Rockwell Automation, "Bulletin 1403 Ethernet Communications Card
    Installation Instructions," Pub. 1403-IN005A-EN-P, App. B, Tables B.2,
    B.10, B.14, B.20, B.29.

REVISION HISTORY
----------------
0.0.1  2026-12-04  Derived from ab_admin/codec.py 0.0.2; decoders only.
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import datetime
import math
from fractions import Fraction
from typing import Dict, List, Sequence, Tuple, Union

__version__ = "0.0.1"

Number = Union[int, float]


# %% ===========================================================================
#    MANTISSA / EXPONENT PAIRS
# =============================================================================
def decode_me(mantissa: Number, exponent: Number) -> float:
    """value = mantissa x 10^exponent (both may arrive as floats from F files)."""
    return float(mantissa) * (10.0 ** int(exponent))




# %% ===========================================================================
#    ENERGY COUNTERS (5 words, base 1000)
# =============================================================================
def decode_energy5(words: Sequence[Number]) -> float:
    """kWh / kVARh counter from 5 words (modulus 10^0, 10^3, 10^6, 10^9, 10^12)."""
    return float(sum(int(w) * (1000 ** i) for i, w in enumerate(words[:5])))




# %% ===========================================================================
#    PACKED BYTES AND TIME STAMPS
# =============================================================================
def unpack_bytes2(word: Number) -> Tuple[int, int]:
    """(high, low) = (value // 256, value % 256) of one packed word."""
    value = int(word) & 0xFFFF
    return value >> 8, value & 0xFF




def decode_timestamp(words: Sequence[Number]) -> Dict[str, object]:
    """Year | Month,Date | Hour,Minute | Seconds,Hundredths -> dict + ISO text.

    The year arrives as 1998...2097 in most tables; N32 documents 0...99,
    which is mapped to 2000 + year.  An invalid combination is reported in
    'iso' as text instead of raising (a meter with a flat RTC battery
    returns zeros).
    """
    year = int(words[0])
    month, day = unpack_bytes2(words[1])
    hour, minute = unpack_bytes2(words[2])
    second, hundredths = unpack_bytes2(words[3])
    if 0 <= year < 100:
        year += 2000
    out: Dict[str, object] = {"year": year, "month": month, "day": day, "hour": hour,
                              "minute": minute, "second": second, "hundredths": hundredths}
    try:
        stamp = datetime.datetime(year, month, day, hour, minute, second, hundredths * 10000)
        out["iso"] = stamp.isoformat(sep=" ", timespec="milliseconds")
    except ValueError:
        out["iso"] = "invalid ({0}-{1:02d}-{2:02d} {3:02d}:{4:02d}:{5:02d})".format(
            year, month, day, hour, minute, second)
    return out




# %% ===========================================================================
#    BIT FIELDS AND ENUMERATIONS
# =============================================================================
def decode_bits(word: Number, names: Dict[int, str]) -> List[str]:
    """Names of the set bits of a 16-bit word ({bit number: name})."""
    value = int(word) & 0xFFFF
    return [names.get(bit, "bit {0}".format(bit)) for bit in range(16) if value & (1 << bit)]


def decode_enum(value: Number, names: Dict[int, str]) -> str:
    """Text of an enumerated value, or 'unknown (<n>)'."""
    try:
        key = int(value)
    except (TypeError, ValueError):
        return "invalid ({0})".format(value)
    return names.get(key, "unknown ({0})".format(key))


def is_finite(value: object) -> bool:
    """True for a real, finite number (filters NaN/inf read from F files)."""
    return isinstance(value, (int, float)) and math.isfinite(float(value))


# %% ===========================================================================
#    SELF TEST (Spyder: run this cell)
# =============================================================================
if __name__ == "__main__":
    print(decode_me(2399, 0), decode_energy5([0, 0, 788, 3756, 3838]))
