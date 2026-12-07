#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""AB Power Meter Admin - direct data-table access to Powermonitor II meters.

===============================================================================
 Title          : AB Power Meter Admin package (higher-access companion of the
                  AB Power Meter Monitor; the monitor itself is NOT changed)
 Filename       : ab_admin/__init__.py
 Version        : 0.7.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-07
 Language       : Python 3.7 - 3.12 (core: standard library only)
 Requires       : core - nothing; GUI - PySide6 + Qt.py (ab_admin_gui.py)
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - offline-verified against the CSP emulator;
                  run "ab_admin_cli.py probe" on ONE meter before anything else
===============================================================================

PACKAGE LAYOUT
--------------
  pccc.py            PCCC command encoding / decoding (DF1 command set)
  transport_csp.py   CSPv4 session on TCP 2222 ("AB Ethernet")
  codec.py           value encodings (mantissa/exponent, energy, time stamps)
  schema_pm2.py      every data table of Pub. 1403-IN005A App. B
  client.py          MeterAdminClient: read tables, plan and execute writes
  safety.py          tiers, password handling, backups, audit log
  commands.py        named N13 / N22 commands (set clock, clear min/max, ...)
  compare.py         cross-check against the monitor's web-page parser
  diag.py            inventory, offsets, websnap, bench, wiring (read only)
  batch.py           multi-meter write sessions, snapshot / restore
  waveform.py        oscillograph capture and .vszh5 recording
  clocksync.py       clock setting from an NTP-synchronised PC
  registry.py        per-meter settings (element base, clock sync / trim, names)
  gui_help.py        pop-up help texts of the GUI

Front ends: ab_admin_cli.py (command line) and ab_admin_gui.py (Qt GUI).

REVISION HISTORY
----------------
0.0.1  2026-12-03  First internal draft.
0.0.2  2026-12-03  Phase 0: diag module (inventory/offsets/websnap/bench); Python 3.7.
0.0.3  2026-12-03  Phase 0 fixes from the first real-meter run (MAC, ratios, offsets map).
0.1.0  2026-12-04  Phase 1: batch.py sessions/snapshot/restore, wiring check, GUI Meters tab.
0.2.0  2026-12-04  Phase 3: waveform.py recorder, CLI wave, GUI Waveform tab.
0.3.0  2026-12-04  clocksync.py: scheduled clock setting from an NTP-synchronised PC.
0.3.1  2026-12-04  waveform.py: one capture per meter at a time (cross-process lock).
0.4.0  2026-12-07  Real-meter fixes: element base measured (site cards = 0) and checked
                   before every write (the false "wrong password" rejections), registry.py
                   per-meter settings, per-meter passwords, waveform fs measured + RMS
                   check + legend names, clock trim / exclusion, Min/Max clamp, harmonics.
0.5.0  2026-12-07  Waveform time axis: capture time, local time (ISO 8601 + offset) or UTC.
0.6.0  2026-12-07  Pop-up help (tool tips + What's This) on every GUI control, column and cell
                   (texts in gui_help.py).
0.6.1  2026-12-07  vszh5_writer.py 0.0.32 -> master 0.0.33 (adds VeuszAppender.rename; additions
                   only - waveform recordings are unchanged).
0.7.0  2026-12-07  Real-meter feedback 2026-12-07: iso_axis.py (whole ISO-8601 instant on every
                   major tick, GUI and Veusz pages); 'Read settings' ticks the recorded
                   channels; Min/Max log reads no extra empty record (commands 0.4.1).
===============================================================================
"""

__version__ = "0.7.0"

__all__ = ["__version__"]
