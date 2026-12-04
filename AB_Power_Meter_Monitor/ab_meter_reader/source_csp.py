#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Read-only CSP source for the AB Power Meter Monitor: data tables -> web rows.

===============================================================================
 Title          : AB Meter Reader - CSP page source (read only)
 Filename       : ab_meter_reader/source_csp.py
 Version        : 0.0.1 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-04
 Modified       : 2026-12-04
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : ro_transport, ro_pccc, ro_codec, csp_web_map.json
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against the admin CSP emulator;
                  the map is the default one built from the 2026-12-03 websnap
===============================================================================

DESCRIPTION
-----------
The monitor reads 11 web pages per meter.  This module produces the SAME
rows - same "#N" index, same parameter name, same Python type - from the
meter's data tables over CSPv4 (TCP 2222), so ab_power_meter_monitor.py can
build its usual table dicts and nothing downstream (CSV, Veusz, Prometheus,
Grafana) sees a difference except the extra precision of the floats.

* READ ONLY: every request goes through ro_transport's frame guard, which
  refuses anything but typed reads, echo and diagnostic status.
* Whole-table reads only: each table is one reply (largest F20 = 136 B,
  limit 236 B), so the result does not depend on how the card treats the
  PCCC element offset (still being measured on the real meters).
* One CSP session per meter, kept open between polls; one automatic
  reconnect on failure (the card drops idle sockets after Keep Alive 30 s).
* Pages 6 and 10 are both N30: it is read once per poll (begin_poll()).

    reader = MeterReader("10.16.130.51")
    reader.begin_poll()
    rows = reader.page_rows(2)    # [("1", "Date", "12/30/2022"), ("3", "L1 Current", 53.0121...), ...]

REVISION HISTORY
----------------
0.0.1  2026-12-04  First version (Phase 1 of plan v0.0.5).
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import json
import os
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import ro_codec, ro_pccc
from .ro_transport import CspTransport

__version__ = "0.0.1"

#: Default map shipped with the package (see tools/build_default_map.py).
DEFAULT_MAP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "csp_web_map.json")

Row = Tuple[str, str, Any]


# %% ===========================================================================
#    MAP
# =============================================================================
def load_map(path: Optional[str] = None) -> Dict[str, Any]:
    """The web->CSP map (JSON); path defaults to the packaged csp_web_map.json."""
    with open(path or DEFAULT_MAP, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _words_ts(raw: Sequence[Any], element: int) -> Tuple[int, int, int, int, int, int]:
    """year, month, day, hour, minute, second from the 4 time-stamp elements (raw, not 'fixed')."""
    w = [int(v) for v in raw[element - 1:element + 3]]
    month, day = ro_codec.unpack_bytes2(w[1])
    hour, minute = ro_codec.unpack_bytes2(w[2])
    second, _hund = ro_codec.unpack_bytes2(w[3])
    return w[0], month, day, hour, minute, second


def _cast(value: Any, web_type: str) -> Any:
    """Make the value the same Python type the web text would give (_parse_cell_value)."""
    if web_type == "int":
        return int(value)                     # the web prints %d (C truncation toward zero)
    if web_type == "float":
        return float(value)
    return value


def decode_row(entry: Dict[str, Any], raw: Sequence[Any]) -> Any:
    """Value of one web row from the table's raw elements."""
    codec, el = entry["codec"], int(entry["element"])
    if codec == "float" or codec == "int":
        return _cast(raw[el - 1], entry["type"])
    if codec == "me":
        return _cast(ro_codec.decode_me(raw[el - 1], raw[el]), entry["type"])
    if codec == "energy5":
        return _cast(ro_codec.decode_energy5(raw[el - 1:el + 4]), entry["type"])
    if codec == "date":
        y, mo, d, _h, _mi, _s = _words_ts(raw, el)
        return "{0}/{1}/{2}".format(mo, d, y)          # web: 12/3/2026, 0/0/0 (no zero padding)
    if codec == "time":
        _y, _mo, _d, h, mi, s = _words_ts(raw, el)
        return "{0}:{1:02d}:{2:02d}".format(h, mi, s)  # web: 7:52:38, 0:00:00
    if codec == "mask":
        return "####"                                    # passwords are never shown
    raise ValueError("unknown codec {0!r}".format(codec))


# %% ===========================================================================
#    READER
# =============================================================================
class MeterReader:
    """Read-only CSP reader of one meter, producing monitor web-page rows.

    Parameters
    ----------
    ip : str                  meter address
    port : int                CSP port (2222)
    timeout : float           reply timeout, s
    connect_timeout : float   TCP connect timeout, s
    min_interval_s : float    pacing between requests, s (0.1 measured safe; bench decides lower)
    map_path : str            web->CSP map (default: packaged csp_web_map.json)
    """

    def __init__(self, ip: str, port: int = 2222, timeout: float = 8.0, connect_timeout: float = 8.0,
                 min_interval_s: float = 0.1, map_path: Optional[str] = None,
                 transport: Optional[CspTransport] = None) -> None:
        self.ip = ip
        self.map = load_map(map_path)
        self.link = transport or CspTransport(ip, port, connect_timeout=connect_timeout, reply_timeout=timeout,
                                              min_interval_s=min_interval_s)
        self._cache: Dict[str, List[Any]] = {}
        self._lock = threading.Lock()

    # -------------------------------------------------------------------------
    def close(self) -> None:
        """Close the CSP session."""
        self.link.close()

    def begin_poll(self) -> None:
        """Forget the tables read in the previous poll (N30 is shared by pages 6 and 10)."""
        with self._lock:
            self._cache = {}

    def read_table(self, key: str) -> List[Any]:
        """All elements of one table in ONE read (cached until begin_poll())."""
        with self._lock:
            if key in self._cache:
                return self._cache[key]
            info = self.map["tables"][key]
            size = ro_pccc.ELEMENT_BYTES[info["type"]]
            n_bytes = int(info["elements"]) * size
            reply = self.link.request(ro_pccc.build_slc_read, int(info["file"]), info["type"], 0, n_bytes)
            data = reply.data[:n_bytes]
            if len(data) < n_bytes:
                raise ro_pccc.PcccError("{0}: short reply ({1} of {2} bytes)".format(key, len(data), n_bytes))
            raw = ro_pccc.unpack_floats(data) if info["type"] == "F" else ro_pccc.unpack_words(data)
            self._cache[key] = raw
            return raw

    def page_rows(self, page: int) -> List[Row]:
        """(index text, parameter name, value) rows of one monitor page, from the data table."""
        spec = self.map["pages"][str(page)]
        raw = self.read_table(spec["table"])
        return [(e["index"], e["name"], decode_row(e, raw)) for e in spec["rows"]]

    def pages(self) -> List[int]:
        """Page numbers the map covers."""
        return sorted(int(p) for p in self.map["pages"])


# %% ===========================================================================
#    SELF TEST (Spyder: run this cell; offline)
# =============================================================================
if __name__ == "__main__":
    m = load_map()
    print(len(m["pages"]), "pages;", sum(len(p["rows"]) for p in m["pages"].values()), "rows")
    print(decode_row({"codec": "date", "element": 1, "type": "text"}, [2026.0, 12 * 256 + 3, 7 * 256 + 52, 38 * 256]))
