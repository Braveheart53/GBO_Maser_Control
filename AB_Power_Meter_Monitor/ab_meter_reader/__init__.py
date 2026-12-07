#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
"""ab_meter_reader - READ-ONLY CSPv4/PCCC reader of the Powermonitor II data tables.

===============================================================================
 Title          : AB Meter Reader (package)
 Filename       : ab_meter_reader/__init__.py
 Version        : 0.0.2 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Created        : 2026-12-04
 Modified       : 2026-12-04
 Language       : Python 3.7 - 3.12 (standard library only)
 Licence        : GPL-3.0-or-later
===============================================================================

The monitor (ab_power_meter_monitor.py 1.8.0+) uses this package for its
DATA_SOURCE = "csp" / "shadow" modes.  It contains NO write builder, and its
transport refuses every frame except typed reads (CMD 0x0F / FNC 0xA2), echo
and diagnostic status (tests/test_reader_readonly.py proves both).  All write
commands live only in the separate AB_Admin_Module.

Modules
    ro_pccc        PCCC read / echo / diagnostic frames and reply parsing
    ro_transport   CSPv4 session + READ-ONLY frame guard
    ro_codec       decoders (mantissa/exponent, energy, time stamps)
    source_csp     MeterReader: data tables -> the monitor's web-page rows
    compare        web rows vs. CSP rows (shadow mode, map verification)
    csp_web_map.json  web row "#N" -> table element map
    tools/         build_default_map.py, verify_map.py

REVISION HISTORY
----------------
0.0.1  2026-12-04  First version (Phase 1 of plan v0.0.5).
0.0.2  2026-12-07  compare: truncated / known verdicts, time rows, per-page live tolerance;
                   map: known_diff (Fiber Loop Back) and energy notes.
===============================================================================
"""
from .ro_transport import ReadOnlyViolation, check_read_only  # noqa: F401
from .source_csp import MeterReader, load_map  # noqa: F401

__version__ = "0.0.2"
__all__ = ["MeterReader", "ReadOnlyViolation", "check_read_only", "load_map", "__version__"]
