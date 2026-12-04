#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Proof that ab_meter_reader is read only, and that its rows fit the monitor.

===============================================================================
 Title          : AB Meter Reader - read-only and row-shape tests
 Filename       : tests/test_reader_readonly.py
 Version        : 0.0.1 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Created        : 2026-12-04
 Modified       : 2026-12-04
 Language       : Python 3.7 - 3.12 (unittest)
 Requires       : ../AB_Admin_Module (its CSP emulator) for the live tests
 Licence        : GPL-3.0-or-later
===============================================================================

1. STATIC: no module of the package defines a write builder or carries a
   write function code (0xAA, 0xAB, 0x67, 0xAF) as a number.
2. GUARD: a forged typed-write frame raises ReadOnlyViolation and the
   emulator never sees it.
3. SOAK: 200 polls of all 11 pages against the emulator: the emulator's
   write counter stays 0; every page gives exactly the mapped rows with the
   mapped Python types.

REVISION HISTORY
----------------
0.0.1  2026-12-04  First version.
===============================================================================
"""
import ast
import glob
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
ADMIN = os.path.join(ROOT, "AB_Admin_Module")
if not os.path.isdir(ADMIN):                                   # local layout: sibling folder
    ADMIN = os.path.join(os.path.dirname(ROOT), "AB_Admin_Module")
sys.path.insert(0, ADMIN)
sys.path.insert(0, os.path.join(ADMIN, "tests"))

import ab_meter_reader  # noqa: E402
from ab_meter_reader import ro_pccc  # noqa: E402
from ab_meter_reader.ro_transport import ReadOnlyViolation  # noqa: E402

WRITE_FNC = {0xAA, 0xAB, 0x67, 0xAF}


class TestStatic(unittest.TestCase):
    def test_no_write_builders_or_codes(self):
        pkg = os.path.dirname(ab_meter_reader.__file__)
        for path in glob.glob(os.path.join(pkg, "**", "*.py"), recursive=True):
            tree = ast.parse(open(path, encoding="utf-8").read())
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    self.assertNotIn("write", node.name.lower(), "{0}: {1}".format(path, node.name))
                if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
                    self.assertNotIn(node.value, WRITE_FNC, "{0}: constant {1}".format(path, node.value))
        self.assertFalse(hasattr(ro_pccc, "build_slc_write"))


try:
    import ab_csp_emulator as emu  # noqa: E402
except Exception as exc:                                         # noqa: BLE001
    emu = None
    EMU_ERROR = str(exc)


@unittest.skipIf(emu is None, "admin emulator not found")
class TestLive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = emu.MeterModel("127.0.0.1", password=1234)
        cls.server, _ = emu.start_emulator(port=0, model=cls.model)
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def reader(self):
        r = ab_meter_reader.MeterReader("127.0.0.1", self.port, min_interval_s=0.0, timeout=3.0)
        self.addCleanup(r.close)
        return r

    def test_guard_blocks_forged_write(self):
        r = self.reader()
        seen = self.server.requests_seen
        forged = ro_pccc.build_request(0x0F, 7, 0xA0 | 0x0A, b"\x02\x0b\x89\x00\x00\x01\x00")  # 0xAA typed write
        with self.assertRaises(ReadOnlyViolation):
            r.link.transact(forged)
        self.assertEqual(self.server.requests_seen, seen)
        self.assertEqual(self.server.writes_seen, 0)

    def test_soak_rows_and_types(self):
        r = self.reader()
        types = {"int": int, "float": float, "text": str}
        for _ in range(200):
            r.begin_poll()
            for page in r.pages():
                rows = r.page_rows(page)
                spec = r.map["pages"][str(page)]["rows"]
                self.assertEqual([x[0] for x in rows], [e["index"] for e in spec])
                for (idx, name, value), e in zip(rows, spec):
                    self.assertIsInstance(value, types[e["type"]], (page, idx, name, value))
        self.assertEqual(self.server.writes_seen, 0, "reader must never write")


if __name__ == "__main__":
    unittest.main(verbosity=2)
