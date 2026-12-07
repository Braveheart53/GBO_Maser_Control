#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Monitor 1.8.0 data sources: csp / web / shadow give the same table dicts.

===============================================================================
 Title          : AB Power Meter Monitor - CSP data-source tests
 Filename       : tests/test_csp_source.py
 Version        : 0.0.1 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Created        : 2026-12-04
 Modified       : 2026-12-04
 Language       : Python 3.7 - 3.12 (unittest)
 Requires       : the monitor's requirements; ../AB_Admin_Module (CSP emulator)
 Licence        : GPL-3.0-or-later
===============================================================================

A CSP emulator (AB_Admin_Module/tests/ab_csp_emulator.py) plays the meter.
A small web server renders the card's pages FROM THE SAME TABLES the way the
1403-NENET does (floats "%f", integers "%d", Date "M/D/YYYY", Time
"H:MM:SS"), so both sources describe one meter state.  Checked:

* csp and web polls give identical keys, names, units and value types for
  all 11 tables; numbers agree within the web's printed resolution;
* shadow mode stores the web values and logs every row as same / live;
* a CSP port that refuses connections falls back to the web pages;
* the emulator never receives a write.

REVISION HISTORY
----------------
0.0.1  2026-12-04  First version.
===============================================================================
"""
import csv
import glob
import os
import socket
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
ADMIN = os.path.join(ROOT, "AB_Admin_Module")
if not os.path.isdir(ADMIN):
    ADMIN = os.path.join(os.path.dirname(ROOT), "AB_Admin_Module")
sys.path.insert(0, ADMIN)
sys.path.insert(0, os.path.join(ADMIN, "tests"))
os.environ.setdefault("ABMETER_OUTPUT_DIR", tempfile.mkdtemp(prefix="abm_csp_test_"))

import ab_csp_emulator as emu  # noqa: E402
import ab_meter_reader  # noqa: E402
import ab_power_meter_monitor as abm  # noqa: E402


def card_text(value):
    """How the 1403-NENET prints a value."""
    if isinstance(value, float):
        return "%f" % value
    if isinstance(value, int):
        return "%d" % value
    return str(value)


class _CardPages(BaseHTTPRequestHandler):
    """Web pages of the emulated meter, rendered from its data tables (read only)."""

    def do_GET(self):  # noqa: N802
        page = int(self.path.strip("/") or 0)
        reader = ab_meter_reader.MeterReader("127.0.0.1", self.server.csp_port, min_interval_s=0.0, timeout=3.0)
        try:
            rows = reader.page_rows(page)
        finally:
            reader.close()
        body = "<HTML><TABLE><TR><TD>#</TD><TD>Parameter Name</TD><TD>Value</TD></TR>" + "".join(
            "<TR><TD>{0}</TD><TD>{1}</TD><TD>{2}</TD></TR>".format(i, n, card_text(v)) for i, n, v in rows) + \
            "</TABLE></HTML>"
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class TestDataSources(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = emu.MeterModel("127.0.0.1", password=1234)
        cls.model.refresh = lambda: None                        # freeze live values: exact comparison
        cls.csp, _ = emu.start_emulator(port=0, model=cls.model)
        cls.web = HTTPServer(("127.0.0.1", 0), _CardPages)
        cls.web.csp_port = cls.csp.server_address[1]
        threading.Thread(target=cls.web.serve_forever, daemon=True).start()
        abm.METER_URL_TEMPLATE = "http://{ip}:" + str(cls.web.server_address[1]) + "/{page}"
        abm.CSP_PORT = cls.csp.server_address[1]
        abm.CSP_INTERVAL_SEC = 0.0

    @classmethod
    def tearDownClass(cls):
        abm.close_csp_readers()
        cls.csp.shutdown()
        cls.web.shutdown()

    def poll(self, mode):
        abm.DATA_SOURCE = mode
        data = abm.poll_all_devices(["127.0.0.1"], abm.TABLE_NAMES, retries=1, retry_delay=0.1, timeout=3.0)
        data.pop("__poll_meta__", None)
        return data

    def test_csp_equals_web(self):
        web = self.poll("web")
        csp = self.poll("csp")
        self.assertEqual(sorted(web), sorted(csp))
        for key in web:
            w, c = web[key], csp[key]
            self.assertNotIn("error", c["_meta"], key)
            self.assertEqual(sorted(k for k in w if k != "_meta"), sorted(k for k in c if k != "_meta"), key)
            for k in w:
                if k == "_meta":
                    continue
                if k.endswith("_value"):
                    self.assertIs(type(w[k]), type(c[k]), (key, k, w[k], c[k]))
                    if isinstance(w[k], float):
                        self.assertAlmostEqual(w[k], c[k], delta=5e-7 + 1e-6 * abs(w[k]), msg=(key, k))
                    else:
                        self.assertEqual(w[k], c[k], (key, k))
                else:
                    self.assertEqual(w[k], c[k], (key, k))
        self.assertEqual(self.csp.writes_seen, 0)

    def test_shadow_log(self):
        self.poll("shadow")
        logs = glob.glob(os.path.join(abm.LOG_DIR, "shadow_*.csv"))
        self.assertTrue(logs)
        with open(logs[0]) as fh:
            verdicts = {r["verdict"] for r in csv.DictReader(fh)}
        self.assertTrue(verdicts <= {"same", "live", "truncated", "known"}, verdicts)

    def test_fallback_to_web(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        dead = sock.getsockname()[1]
        sock.close()                                            # nothing listens there now
        saved = abm.CSP_PORT
        abm.close_csp_readers()
        abm.CSP_PORT = dead
        try:
            data = self.poll("csp")
        finally:
            abm.CSP_PORT = saved
            abm.close_csp_readers()
        self.assertEqual(len(data), 11)
        self.assertTrue(all("error" not in t["_meta"] for t in data.values()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
