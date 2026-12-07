#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Qt GUI of the AB Power Meter Admin module (direct data-table access).

===============================================================================
 Title          : AB Power Meter Admin - GUI
 Filename       : ab_admin_gui.py
 Version        : 0.7.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-07
 Language       : Python 3.7 - 3.12
 Requires       : PySide6 (6.6.x on Python 3.8, any 6.x on 3.12) through the
                  Qt.py abstraction layer (falls back to qtpy, then plain
                  PySide6); the ab_admin package (same folder)
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - smoke-tested offscreen against
                  tests/ab_csp_emulator.py on Python 3.8 and 3.12
===============================================================================

DESCRIPTION
-----------
Same look as the AB Power Meter Monitor GUI (dark/light theme from the View
menu, log console at the bottom), but talks to the meter's DATA TABLES over
CSPv4 instead of the web pages.  The monitor itself is not touched.

    left       meter (site list or any IP), connection options, access tier
    Tables     pick a table, read it (once or auto-refresh); in admin mode the
               "New value" column of writable fields is editable -> Plan ->
               confirmation dialog -> Execute
    Commands   named N13 commands (set clock, sync demand, harmonic channel ...)
    Logs       event / min-max / snapshot logs (selected with N22, tier 1)
    Diagnostics probe: ports, CSP session, element numbering, N30 identity
    Audit      the audit log (who changed what, when, result)

SAFETY IN THE GUI
-----------------
* Opens READ ONLY.  The access combo raises the tier for this window only;
  "T3 critical" is greyed out unless AB_ADMIN_ALLOW_CRITICAL=1 was set
  before the GUI started.
* Every write shows the full plan, asks the operator to TYPE the meter IP and
  (for password tables) the unit password in a masked field; the password is
  cleared from the widget right after use and never logged.
* Network work runs in a background thread; the window never freezes, and
  only one meter operation runs at a time.

MEMORY
------
No history is kept: each read replaces the table view, auto-refresh reads
in place, the console keeps at most 5000 lines.

REVISION HISTORY
----------------
0.0.1  2026-12-03  First internal draft.
0.0.2  2026-12-03  Verified on Python 3.7.12 (header only; code unchanged).
0.1.0  2026-12-04  Meters tab: read-only inventory of all site meters (MAC, ratios,
                   oscillograph type, firmware, clock skew, wiring check).
0.2.0  2026-12-04  Waveform tab: meter and channel tick boxes, capture now or on
                   a schedule, live pyqtgraph build-up per 48-point block,
                   recording to .vszh5, Stop / Abort always releases the hold.
0.3.0  2026-12-04  Meters tab: clock check (read only) and clock sync (T1) with
                   threshold and local / UTC.
0.4.0  2026-12-07  Element base 'auto' (measured; writes re-check it); one client
                   factory for every tab; 'Different password per meter' tick box;
                   Waveform tab uses the tick boxes at capture time (remembered),
                   settings re-read per capture, names in labels and legends;
                   harmonic channel select + read; draggable column widths;
                   'partial' explained in a tool tip; Qt.py multimedia warnings hidden.
0.5.0  2026-12-07  View > Waveform time axis (capture / local ISO 8601 / UTC) for the live
                   plots and the recording pages; exact redraw when a capture completes.
0.6.0  2026-12-07  Pop-up help everywhere: every control, label, tab, menu entry, combo
                   entry, column header and table cell has a tool tip / What's This text
                   (what it is, what it is for, how to use it); Help > What's This (Shift+F1).
0.7.0  2026-12-07  Waveform tab (real-meter feedback 2026-12-07): local / UTC time axes label
                   every major tick with the whole ISO-8601 instant
                   (2026-12-06T20:04:03.870-05:00; ab_admin/iso_axis.py) instead of
                   pyqtgraph's shortened "03.870"; 'Read settings' ticks exactly the
                   channels the ticked meters record (e.g. V3 + I3) and unticks the rest.
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import csv  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import threading  # noqa: E402
import traceback  # noqa: E402
from typing import Any, Callable, Dict, List, Optional  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("QT_PREFERRED_BINDING", "PySide6")


class _QtPyWarningFilter:
    """0.4.0: hide Qt.py's harmless 'ImportError(QtMultimedia...)' start-up lines.

    Qt.py tries every Qt module; PySide6 wheels without the multimedia DLLs
    print two warnings that mean nothing for this GUI.  Everything else on
    stderr passes through unchanged.
    """

    def __init__(self, stream: Any) -> None:
        self.stream = stream

    def write(self, text: str) -> int:
        if "Qt.py [warning]" in text and "QtMultimedia" in text:
            return len(text)
        return self.stream.write(text)

    def flush(self) -> None:
        self.stream.flush()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.stream, name)


_stderr = sys.stderr
sys.stderr = _QtPyWarningFilter(_stderr)    # type: ignore[assignment]
try:                                        # preferred: Qt.py abstraction layer
    from Qt import QtCore, QtGui, QtWidgets  # type: ignore
    QT_LAYER = "Qt.py"
except ImportError:                         # fall-backs: qtpy, then PySide6 itself
    try:
        os.environ.setdefault("QT_API", "pyside6")
        from qtpy import QtCore, QtGui, QtWidgets  # type: ignore
        QT_LAYER = "qtpy"
    except ImportError:
        from PySide6 import QtCore, QtGui, QtWidgets  # type: ignore
        QT_LAYER = "PySide6"
finally:
    sys.stderr = _stderr

QAction = getattr(QtGui, "QAction", None) or getattr(QtWidgets, "QAction")   # Qt6 / Qt5 location
Signal = getattr(QtCore, "Signal", None) or getattr(QtCore, "pyqtSignal")

from ab_admin import __version__ as PKG_VERSION  # noqa: E402
from ab_admin import clocksync, commands, compare, diag, gui_help, iso_axis, registry, safety, waveform  # noqa: E402
from ab_admin.client import MeterAdminClient, TableReading, block_name  # noqa: E402
from ab_admin.schema_pm2 import HARMONIC_CHANNEL, TABLES, TIER_NAMES, MINMAX_PARAMETERS, get_table  # noqa: E402
from ab_admin.transport_csp import probe_ports  # noqa: E402

__version__ = "0.7.0"

logger = logging.getLogger("ABAdmin.gui")

#: Site meters (same names as the Grafana dashboard).
SITE_METERS: Dict[str, str] = registry.SITE_METERS   # 0.4.0: one list (ab_admin/registry.py)

# %% ===========================================================================
#    THEMES (dark = the monitor's palette; light = Qt Fusion default)
# =============================================================================
DARK_STYLE = """
    QMainWindow, QWidget, QDialog { background-color: #1e1e2e; color: #cdd6f4; }
    QGroupBox { background-color: #181825; border: 1px solid #45475a; border-radius: 6px;
                margin-top: 10px; padding: 8px; color: #89b4fa; font-weight: bold; }
    QGroupBox::title { subcontrol-origin: margin; left: 10px; }
    QCheckBox, QLabel { color: #cdd6f4; background-color: transparent; }
    QPushButton { background-color: #313244; color: #cdd6f4; border: 1px solid #45475a;
                  border-radius: 4px; padding: 4px 10px; }
    QPushButton:hover { background-color: #45475a; }
    QPushButton:pressed { background-color: #585b70; }
    QPushButton:disabled { color: #6c7086; }
    QSpinBox, QDoubleSpinBox, QLineEdit { background-color: #313244; color: #cdd6f4;
                  border: 1px solid #45475a; border-radius: 3px; padding: 2px; }
    QTabWidget::pane { border: 1px solid #45475a; }
    QTabBar::tab { background: #313244; color: #cdd6f4; padding: 6px 14px; }
    QTabBar::tab:selected { background: #45475a; color: #89b4fa; }
    QPlainTextEdit { background-color: #181825; color: #a6e3a1; border: 1px solid #45475a;
                     font-family: "Courier New", monospace; font-size: 9pt; }
    QStatusBar { background: #181825; color: #a6adc8; }
    QMenuBar { background: #181825; color: #cdd6f4; }
    QMenuBar::item:selected { background: #313244; }
    QMenu { background: #1e1e2e; color: #cdd6f4; border: 1px solid #45475a; }
    QMenu::item:selected { background: #313244; }
    QComboBox { background-color: #313244; color: #cdd6f4; border: 1px solid #45475a;
                border-radius: 3px; padding: 2px 6px; }
    QComboBox QAbstractItemView { background: #1e1e2e; color: #cdd6f4; selection-background-color: #45475a; }
    QTableWidget, QListWidget { background-color: #181825; color: #cdd6f4; gridline-color: #313244;
                   border: 1px solid #45475a; }
    QHeaderView::section { background-color: #313244; color: #cdd6f4; border: 0px; padding: 2px 4px; }
    QSplitter::handle { background-color: #313244; }
    QCheckBox::indicator { width: 12px; height: 12px; border: 1px solid #7f849c; border-radius: 2px;
                  background-color: #313244; }
    QCheckBox::indicator:checked { background-color: #89b4fa; border-color: #89b4fa; }
"""
LIGHT_STYLE = ""
#: Inventory status texts (Meters tab tool tip; 0.4.0).
STATUS_HELP: Dict[str, str] = {
    "ok": "Every source answered: web index page (MAC), web page 0 (exact PT/CT floats) and the data tables.",
    "partial": "The data tables were read, but at least one web source failed (usually the index page with "
               "the MAC address, which the card serves slowly). Values from the tables are valid; the MAC "
               "column shows the last known MAC from the registry.",
    "not connected": "Neither the web pages nor the data tables answered (meter off line or not yet installed)."}
#: Text colour per tier in the tables (same in both themes).
TIER_COLOUR = {1: "#2a7de1", 2: "#d08a00", 3: "#e64553"}
#: Console colours per log level.
LEVEL_COLOUR = {logging.DEBUG: "#7f849c", logging.INFO: "#4c8bf5", logging.WARNING: "#e5a50a",
                logging.ERROR: "#e64553", logging.CRITICAL: "#ff0000"}


def value_fill_first(rows: List[tuple], window: Any) -> bool:
    """True the first time a table is shown WITH values (fit widths to the values once)."""
    has_values = any(str(v) for _f, v in rows)
    if has_values and not getattr(window, "_sized_with_values", False):
        window._sized_with_values = True
        return True
    return False


# %% ===========================================================================
#    BACKGROUND WORK (one meter operation at a time)
# =============================================================================
class _Bridge(QtCore.QObject):
    """Carries results from the worker thread to the GUI thread (queued signals)."""

    done = Signal(object, object)          # (callback, result)
    failed = Signal(object, object)        # (callback, exception text)
    log = Signal(int, str)


class _GuiLogHandler(logging.Handler):
    """Logging records -> console widget (thread safe through the bridge)."""

    def __init__(self, bridge: _Bridge) -> None:
        super().__init__(logging.INFO)
        self.bridge = bridge

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.bridge.log.emit(record.levelno, self.format(record))
        except RuntimeError:               # widget already gone at shutdown
            pass


# %% ===========================================================================
#    WRITE CONFIRMATION DIALOG
# =============================================================================
class ConfirmDialog(QtWidgets.QDialog):
    """Shows the plan; Execute only after the IP is typed (and password given)."""

    def __init__(self, parent: QtWidgets.QWidget, plan: safety.WritePlan, needs_password: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle("Confirm write to {0}".format(plan.ip))
        self.plan = plan
        layout = QtWidgets.QVBoxLayout(self)
        tier_text = TIER_NAMES.get(plan.tier, str(plan.tier))
        banner = QtWidgets.QLabel("<b>{0}</b> - this will change the meter.".format(tier_text))
        banner.setStyleSheet("color: {0};".format(TIER_COLOUR.get(plan.tier, "#cdd6f4")))
        layout.addWidget(banner)
        text = QtWidgets.QPlainTextEdit(plan.summary())
        text.setReadOnly(True)
        text.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)   # keep the columns aligned
        text.setMinimumSize(900, 220)
        layout.addWidget(text)
        form = QtWidgets.QFormLayout()
        self.ip_edit = QtWidgets.QLineEdit()
        self.ip_edit.setPlaceholderText("type {0}".format(plan.ip))
        form.addRow("Meter IP to confirm:", self.ip_edit)
        self.ip_edit.setToolTip("Type the meter's IP exactly ({0}) to enable Execute - a guard against "
                                "writing to the wrong meter.".format(plan.ip))
        text.setToolTip("The write plan: every parameter with its old and new value, the table, the tier "
                        "and warnings. Nothing has been sent yet.")
        self.pw_edit: Optional[QtWidgets.QLineEdit] = None
        env_pw = os.environ.get(safety.env_password_name(plan.ip)) or os.environ.get(safety.ENV_PASSWORD)
        if needs_password and not env_pw:
            self.pw_edit = QtWidgets.QLineEdit()
            self.pw_edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
            self.pw_edit.setPlaceholderText("0 ... 9999 (not stored)")
            self.pw_edit.setToolTip("Unit password of {0} (0 ... 9999, the same as on the Display Module). "
                                    "Used for this write only, never stored or logged.".format(plan.ip))
            form.addRow("Unit password ({0}):".format(plan.ip), self.pw_edit)
        elif needs_password:
            form.addRow("Unit password:", QtWidgets.QLabel("from {0}".format(safety.ENV_PASSWORD)))
        layout.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox()
        self.ok_button = buttons.addButton("Execute", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok_button.setToolTip("Execute: send the write once (never retried), then read the meter's "
                                  "write status and, for configuration tables, read back and compare.")
        buttons.addButton(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.ok_button.setEnabled(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.ip_edit.textChanged.connect(self._check)
        if self.pw_edit is not None:
            self.pw_edit.textChanged.connect(self._check)

    def _check(self) -> None:
        ok = self.ip_edit.text().strip() == self.plan.ip
        if self.pw_edit is not None:
            ok = ok and self.pw_edit.text().strip() != ""
        self.ok_button.setEnabled(ok)

    def take_password(self) -> Optional[int]:
        """Password as int (None if the table needs none); clears the field."""
        if self.pw_edit is None:
            env = os.environ.get(safety.env_password_name(self.plan.ip)) or os.environ.get(safety.ENV_PASSWORD)
            return safety.validate_password(env) if env else None
        try:
            return safety.validate_password(self.pw_edit.text())
        finally:
            self.pw_edit.clear()


# %% ===========================================================================
#    MAIN WINDOW
# =============================================================================
class AdminWindow(QtWidgets.QMainWindow):
    """Main window (see module docstring)."""

    def __init__(self, ip: str = "10.16.130.50", port: int = 2222) -> None:
        super().__init__()
        self.setWindowTitle("AB Power Meter Admin {0} - direct data-table access".format(__version__))
        self.resize(1280, 860)
        self._dark = False
        self._client: Optional[MeterAdminClient] = None
        self._client_key: Optional[tuple] = None
        self._busy = threading.Lock()                  # one meter operation at a time
        self._threads: List[threading.Thread] = []
        self._last_reading: Optional[TableReading] = None
        self._pending_plan: Optional[safety.WritePlan] = None
        self._bridge = _Bridge()
        self._bridge.done.connect(lambda cb, res: cb(res))
        self._bridge.failed.connect(self._on_failed)
        self._bridge.log.connect(self._append_log)
        self._log_handler = _GuiLogHandler(self._bridge)
        self._log_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s",
                                                         "%H:%M:%S"))
        logging.getLogger("ABAdmin").addHandler(self._log_handler)
        logging.getLogger("ABAdmin").setLevel(logging.INFO)
        self._build_menu()
        self._build_central(ip, port)
        self._install_help()                         # 0.6.0: pop-up help on every control
        self.setStatusBar(QtWidgets.QStatusBar())
        self.statusBar().showMessage("Read only.  Choose a meter and press Read, or run the Probe first.")
        self._auto_timer = QtCore.QTimer(self)
        self._auto_timer.timeout.connect(self._auto_read)
        app = QtWidgets.QApplication.instance()
        if app is not None and app.palette().window().color().lightness() < 128:
            self.apply_theme(True)

    # -------------------------------------------------------------------------
    # %%% Menus
    # -------------------------------------------------------------------------
    def _build_menu(self) -> None:
        bar = self.menuBar()
        file_menu = bar.addMenu("&File")
        for text, slot in (("Export table to &JSON ...", self._export_json), ("Export table to &CSV ...", self._export_csv),
                           ("Open &state folder (backups, audit)", self._open_state_dir), (None, None),
                           ("&Quit", self.close)):
            if text is None:
                file_menu.addSeparator()
                continue
            action = QAction(text, self)
            action.triggered.connect(slot)
            file_menu.addAction(action)
        view_menu = bar.addMenu("&View")
        self._act_theme = QAction("Switch to &Dark Theme", self)
        self._act_theme.triggered.connect(lambda: self.apply_theme(not self._dark))
        view_menu.addAction(self._act_theme)
        # 0.5.0: x axis of the waveform plots and of the recording's Veusz pages
        axis_menu = view_menu.addMenu("Waveform &time axis")
        axis_menu.setToolTipsVisible(True)
        self._axis_group = QtGui.QActionGroup(self) if hasattr(QtGui, "QActionGroup") else QtWidgets.QActionGroup(self)
        self._axis_actions: Dict[str, Any] = {}
        saved = str(QtCore.QSettings("NRAO-GBO", "AB-Power-Meter-Admin").value("wave/time_axis", "capture") or "capture")
        for key, text in waveform.TIME_AXES.items():
            act = QAction(text, self)
            act.setCheckable(True)
            act.setChecked(key == saved)
            act.setToolTip({"capture": "x = seconds from the first sample of each capture (0 ... 0.23 s for type 0).",
                            "local": "x = this PC's local date and time of every sample (NTP-disciplined PC "
                                     "clock at the trigger, minus the pretrigger cycles). Every major "
                                     "tick shows the whole instant, e.g. 2026-12-06T20:04:00.123-05:00.",
                            "utc": "x = UTC date and time of every sample (same source as local time); "
                                   "ticks e.g. 2026-12-07T01:04:00.123+00:00."}[key])
            act.triggered.connect(lambda _checked=False, k=key: self._set_time_axis(k))
            self._axis_group.addAction(act)
            axis_menu.addAction(act)
            self._axis_actions[key] = act
        self.time_axis = saved if saved in waveform.TIME_AXES else "capture"
        help_menu = bar.addMenu("&Help")
        whats = QAction("&What's This? (then click a control)", self)
        whats.setShortcut("Shift+F1")
        whats.setToolTip("Click a control after this for its full description.")
        whats.triggered.connect(lambda: QtWidgets.QWhatsThis.enterWhatsThisMode())
        help_menu.addAction(whats)
        for menu in (file_menu, view_menu, help_menu):
            menu.setToolTipsVisible(True)
        for text, slot in (("&Safety tiers", self._show_tiers), ("&About", self._show_about)):
            action = QAction(text, self)
            action.triggered.connect(slot)
            help_menu.addAction(action)

    # -------------------------------------------------------------------------
    # %%% Layout
    # -------------------------------------------------------------------------
    def _build_central(self, ip: str, port: int) -> None:
        vertical = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        horizontal = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        horizontal.addWidget(self._build_left(ip, port))
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._build_meters_tab(), "Meters")
        self.tabs.addTab(self._build_wave_tab(), "Waveform")
        self.tabs.addTab(self._build_tables_tab(), "Tables")
        self.tabs.addTab(self._build_commands_tab(), "Commands")
        self.tabs.addTab(self._build_logs_tab(), "Logs")
        self.tabs.addTab(self._build_diag_tab(), "Diagnostics")
        self.tabs.addTab(self._build_audit_tab(), "Audit")
        horizontal.addWidget(self.tabs)
        horizontal.setStretchFactor(1, 1)
        vertical.addWidget(horizontal)
        self.console = QtWidgets.QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(5000)          # memory bound
        vertical.addWidget(self.console)
        vertical.setStretchFactor(0, 4)
        vertical.setStretchFactor(1, 1)
        self.setCentralWidget(vertical)

    def _build_left(self, ip: str, port: int) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        column = QtWidgets.QVBoxLayout(panel)
        meter_box = QtWidgets.QGroupBox("Meter")
        form = QtWidgets.QFormLayout(meter_box)
        self.ip_combo = QtWidgets.QComboBox()
        self.ip_combo.setEditable(True)
        for addr, name in SITE_METERS.items():
            self.ip_combo.addItem("{0}  {1}".format(addr, name), addr)
        self.ip_combo.setEditText(ip)
        form.addRow("IP:", self.ip_combo)
        self.port_spin = QtWidgets.QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(port)
        form.addRow("CSP port:", self.port_spin)
        self.base_combo = QtWidgets.QComboBox()
        # 0.4.0: 'auto' = the base measured for this meter (registry); site cards = 0.
        # Every write re-checks it on the meter (MeterAdminClient.ensure_element_base).
        self.base_combo.addItem("auto (measured; site cards 0)", None)
        self.base_combo.addItem("0", 0)
        self.base_combo.addItem("1 (standard SLC)", 1)
        self.base_combo.setToolTip("Element numbering of the card. The site 1403-NENET cards count offsets "
                                   "from 1 (= element base 0); writes always verify it first.")
        form.addRow("Element base:", self.base_combo)
        self.bytes_spin = QtWidgets.QSpinBox()
        self.bytes_spin.setRange(8, 236)
        self.bytes_spin.setValue(236)            # 0.1.0: whole-table reads (offset behaviour unconfirmed)
        form.addRow("Max bytes/reply:", self.bytes_spin)
        self.timeout_spin = QtWidgets.QDoubleSpinBox()
        self.timeout_spin.setRange(1.0, 60.0)
        self.timeout_spin.setValue(10.0)
        form.addRow("Timeout [s]:", self.timeout_spin)
        column.addWidget(meter_box)

        access_box = QtWidgets.QGroupBox("Access")
        access = QtWidgets.QVBoxLayout(access_box)
        self.tier_combo = QtWidgets.QComboBox()
        for tier in range(4):
            self.tier_combo.addItem(TIER_NAMES[tier], tier)
        if os.environ.get(safety.ENV_ALLOW_CRITICAL) != "1":       # grey out T3
            model = self.tier_combo.model()
            item = model.item(3) if hasattr(model, "item") else None
            if item is not None:
                item.setEnabled(False)
        self.tier_combo.currentIndexChanged.connect(self._tier_changed)
        access.addWidget(self.tier_combo)
        self.tier_label = QtWidgets.QLabel("Read only - no writes possible.")
        self.tier_label.setWordWrap(True)
        access.addWidget(self.tier_label)
        self.pw_per_meter = QtWidgets.QCheckBox("Different password per meter")
        self.pw_per_meter.setToolTip("Off (default): one unit password for all meters.\nOn: one password per "
                                     "meter (asked per meter, or from AB_ADMIN_PASSWORD_<ip with underscores>).\n"
                                     "Passwords are never stored.")
        access.addWidget(self.pw_per_meter)
        column.addWidget(access_box)

        buttons = QtWidgets.QGroupBox("Actions")
        grid = QtWidgets.QVBoxLayout(buttons)
        self.btn_probe = QtWidgets.QPushButton("Probe meter (read only)")
        self.btn_probe.clicked.connect(self._probe)
        grid.addWidget(self.btn_probe)
        self.btn_disconnect = QtWidgets.QPushButton("Disconnect")
        self.btn_disconnect.clicked.connect(self._disconnect)
        grid.addWidget(self.btn_disconnect)
        column.addWidget(buttons)
        column.addStretch(1)
        panel.setMinimumWidth(300)
        return panel

    def _build_tables_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(tab)
        self.table_list = QtWidgets.QListWidget()
        for key, tbl in TABLES.items():
            item = QtWidgets.QListWidgetItem("{0}  {1}".format(key, tbl.title))
            item.setData(QtCore.Qt.ItemDataRole.UserRole, key)
            self.table_list.addItem(item)
        self.table_list.setMaximumWidth(270)
        self.table_list.currentItemChanged.connect(lambda *_: self._show_schema())
        layout.addWidget(self.table_list)
        right = QtWidgets.QVBoxLayout()
        row = QtWidgets.QHBoxLayout()
        self.btn_read = QtWidgets.QPushButton("Read")
        self.btn_read.clicked.connect(self._read_selected)
        row.addWidget(self.btn_read)
        self.auto_check = QtWidgets.QCheckBox("Auto-refresh every")
        self.auto_check.toggled.connect(self._toggle_auto)
        row.addWidget(self.auto_check)
        self.auto_spin = QtWidgets.QSpinBox()
        self.auto_spin.setRange(2, 3600)
        self.auto_spin.setValue(10)
        self.auto_spin.setSuffix(" s")
        row.addWidget(self.auto_spin)
        # 0.4.0: harmonic tables F23-F28 need a channel selected first (N13, tier 1)
        self.harm_combo = QtWidgets.QComboBox()
        for number, name in HARMONIC_CHANNEL.items():
            self.harm_combo.addItem(name, number)
        self.harm_btn = QtWidgets.QPushButton("Select channel + read F23-F28 (T1)")
        self.harm_btn.setToolTip("The harmonic tables read zero until a channel is selected with the N13 "
                                 "'harmonic channel' command (tier 1, unit password).")
        self.harm_btn.clicked.connect(self._read_harmonics)
        row.addWidget(self.harm_combo)
        row.addWidget(self.harm_btn)
        row.addStretch(1)
        self.btn_backup = QtWidgets.QPushButton("Backup table")
        self.btn_backup.clicked.connect(self._backup_current)
        row.addWidget(self.btn_backup)
        self.btn_plan = QtWidgets.QPushButton("Plan changes")
        self.btn_plan.clicked.connect(self._plan_changes)
        row.addWidget(self.btn_plan)
        right.addLayout(row)
        self.table_widget = QtWidgets.QTableWidget(0, 6)
        self.table_widget.setHorizontalHeaderLabels(["Param", "Name", "Value", "Unit", "Write tier", "New value"])
        self.table_widget.horizontalHeader().setStretchLastSection(False)
        self.table_widget.verticalHeader().setVisible(False)
        right.addWidget(self.table_widget)
        self.table_note = QtWidgets.QLabel("")
        self.table_note.setWordWrap(True)
        right.addWidget(self.table_note)
        layout.addLayout(right)
        self.table_list.setCurrentRow(3)                 # F14
        return tab

    def _build_commands_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        self.cmd_table = QtWidgets.QTableWidget(len(commands.COMMANDS), 3)
        self.cmd_table.setHorizontalHeaderLabels(["Command", "Tier", "Description"])
        self.cmd_table.verticalHeader().setVisible(False)
        for row, (name, tier, text) in enumerate(commands.command_help()):
            for col, value in enumerate((name, tier, text)):
                item = QtWidgets.QTableWidgetItem(value)
                item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable)
                spec = commands.COMMANDS[name]
                item.setForeground(QtGui.QColor(TIER_COLOUR[spec.tier]))
                self.cmd_table.setItem(row, col, item)
        self.cmd_table.resizeColumnsToContents()
        self.cmd_table.horizontalHeader().setStretchLastSection(True)
        self.cmd_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        layout.addWidget(self.cmd_table)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Argument:"))
        self.cmd_arg = QtWidgets.QLineEdit()
        self.cmd_arg.setPlaceholderText("e.g. 'L2 Voltage' for harmonic_channel, ISO time for set_time "
                                        "(empty = this PC's clock), 1-20 for select_setpoint")
        row.addWidget(self.cmd_arg)
        self.btn_cmd = QtWidgets.QPushButton("Plan + execute command ...")
        self.btn_cmd.clicked.connect(self._run_command)
        row.addWidget(self.btn_cmd)
        layout.addLayout(row)
        return tab

    def _build_logs_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        row = QtWidgets.QHBoxLayout()
        self.log_kind = QtWidgets.QComboBox()
        for label, log_id in (("Event log", 23), ("Min/Max log", 24), ("Snapshot V/I log", 54), ("Snapshot power log", 59)):
            self.log_kind.addItem(label, log_id)
        row.addWidget(self.log_kind)
        row.addWidget(QtWidgets.QLabel("records:"))
        self.log_count = QtWidgets.QSpinBox()
        self.log_count.setRange(1, 100)
        self.log_count.setValue(10)
        row.addWidget(self.log_count)
        row.addWidget(QtWidgets.QLabel("Min/Max first parameter:"))
        self.log_param = QtWidgets.QComboBox()
        for number, name in MINMAX_PARAMETERS.items():
            self.log_param.addItem("{0} {1}".format(number, name), number)
        row.addWidget(self.log_param)
        self.log_reverse = QtWidgets.QCheckBox("newest first")
        row.addWidget(self.log_reverse)
        self.btn_logs = QtWidgets.QPushButton("Read log (tier 1)")
        self.btn_logs.clicked.connect(self._read_logs)
        row.addWidget(self.btn_logs)
        row.addStretch(1)
        layout.addLayout(row)
        self.log_table = QtWidgets.QTableWidget(0, 0)
        self.log_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        layout.addWidget(self.log_table)
        return tab

    def _build_diag_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        self.diag_text = QtWidgets.QPlainTextEdit()
        self.diag_text.setReadOnly(True)
        layout.addWidget(self.diag_text)
        self.diag_tab = tab
        return tab

    # 0.1.0: read-only inventory of every meter --------------------------------------
    METER_COLUMNS = ["IP", "Status", "MAC", "PT ratio", "CT ratio", "Oscillograph type", "FRN", "Device ID",
                     "Meter clock", "Clock skew", "Wiring"]
    SITE_IPS = "10.16.130.50,10.16.130.51,10.16.130.52,10.16.130.53,10.16.130.54"

    def _build_meters_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Meters:"))
        self.meters_edit = QtWidgets.QLineEdit(self.SITE_IPS)
        self.meters_edit.setToolTip("Comma-separated IPs; meters not yet connected are listed as 'not connected'.")
        row.addWidget(self.meters_edit, 1)
        button = QtWidgets.QPushButton("Read inventory (read only)")
        button.clicked.connect(self._read_inventory)
        row.addWidget(button)
        layout.addLayout(row)
        # 0.3.0: clock sync from this (NTP-synchronised) PC
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Clock sync: threshold"))
        self.sync_threshold = QtWidgets.QDoubleSpinBox()
        self.sync_threshold.setRange(0.1, 3600.0)
        self.sync_threshold.setValue(clocksync.DEFAULT_THRESHOLD_S)
        self.sync_threshold.setSuffix(" s")
        row.addWidget(self.sync_threshold)
        self.sync_clock = QtWidgets.QComboBox()
        self.sync_clock.addItems(["local", "utc"])
        row.addWidget(self.sync_clock)
        b = QtWidgets.QPushButton("Check clocks (read only)")
        b.clicked.connect(lambda: self._clock_sync(execute=False))
        row.addWidget(b)
        b = QtWidgets.QPushButton("Sync clocks now (T1)")
        b.clicked.connect(lambda: self._clock_sync(execute=True))
        row.addWidget(b)
        row.addStretch(1)
        layout.addLayout(row)
        self.meters_table = QtWidgets.QTableWidget(0, len(self.METER_COLUMNS))
        self.meters_table.setHorizontalHeaderLabels(self.METER_COLUMNS)
        self.meters_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.meters_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        layout.addWidget(self.meters_table)
        note = QtWidgets.QLabel("MAC from the meter's web index page; ratios from the page-0 floats; wiring per "
                                "1403-IN001A Fig. 4.3 (negative PF = lagging, not a fault). Saved to "
                                "<state dir>/meters.json.")
        note.setWordWrap(True)
        layout.addWidget(note)
        return tab

    def _clock_sync(self, execute: bool) -> None:
        """Measure every listed meter's clock; with execute set the ones off by > threshold."""
        ips = [i.strip() for i in self.meters_edit.text().split(",") if i.strip()]
        threshold, clock = self.sync_threshold.value(), self.sync_clock.currentText()
        port, timeout = self.port_spin.value(), self.timeout_spin.value()
        policy, password = None, None
        if execute:
            policy = self.policy()
            try:
                policy.check(1)
            except safety.SafetyError as exc:
                QtWidgets.QMessageBox.warning(self, "Clock sync", "{0}\nSet the access level to T1.".format(exc))
                return
            text = ("Meters off by more than {0} s will be set to this PC's {1} time.\n"
                    "This PC should follow NTP.\n\nMeters: {2}").format(threshold, clock, ", ".join(ips))
            if QtWidgets.QMessageBox.question(self, "Confirm clock sync", text) != \
                    QtWidgets.QMessageBox.StandardButton.Yes:
                return
            try:
                password = self.passwords([ip for ip in ips if registry.clock_sync_allowed(ip)])
            except safety.SafetyError as exc:
                QtWidgets.QMessageBox.warning(self, "Clock sync", str(exc))
                return

        def work() -> List[Dict[str, Any]]:
            return clocksync.run(ips, self.make_client, policy, password, threshold, clock, execute=execute)

        def done(results: List[Dict[str, Any]]) -> None:
            lines = ["{0:<15} {1:<26} before {2:<22} after {3}{4}".format(
                r["ip"], r["action"], clocksync.skew_text(r.get("before", {}).get("skew_s")) if r.get("before") else "-",
                clocksync.skew_text(r.get("after", {}).get("skew_s")) if r.get("after") else "-",
                "   suggested trim {0:+.2f} s".format(r["suggested_trim_s"]) if r.get("suggested_trim_s") is not None
                else "") for r in results]
            logger.info("Clock sync (%s):\n%s", "executed" if execute else "check only", "\n".join(lines))
            QtWidgets.QMessageBox.information(self, "Clock sync", "\n".join(lines))

        self._run(work, done, "Clock sync" if execute else "Clock check")

    def _ask_password(self) -> Optional[str]:
        """Masked password dialog (None = cancelled)."""
        text, ok = QtWidgets.QInputDialog.getText(self, "Unit password", "Unit password (all meters):",
                                                  QtWidgets.QLineEdit.EchoMode.Password)
        return text if ok else None

    def _read_inventory(self) -> None:
        ips = [i.strip() for i in self.meters_edit.text().split(",") if i.strip()]
        port, timeout = self.port_spin.value(), self.timeout_spin.value()

        def work() -> List[Dict[str, Any]]:
            return diag.inventory(ips, factory=self.make_client)

        self._run(work, self._fill_meters, "Inventory")

    def _fill_meters(self, rows: List[Dict[str, Any]]) -> None:
        """One table row per meter (display rounding only; the registry keeps full values)."""
        self.meters_table.setRowCount(len(rows))
        fmt = lambda v: "" if v is None else ("{0:.7g}".format(v) if isinstance(v, float) else str(v))  # noqa: E731
        for i, r in enumerate(rows):
            n30 = r.get("n30", {})
            cells = [r["ip"], r["status"], r.get("mac", ""), fmt(r.get("pt_ratio")), fmt(r.get("ct_ratio")),
                     r.get("n11_text", {}).get("oscillograph_type", ""), fmt(n30.get("master_module_frn")),
                     fmt(n30.get("device_id")), r.get("meter_clock", ""), r.get("clock_skew_text", ""),
                     r.get("wiring_text", "")]
            cells[0] = registry.label(r["ip"])
            for j, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(str(text))
                if j == 10 and str(text).startswith("CHECK"):
                    item.setForeground(QtGui.QColor("#d9534f"))
                if j == 1:                               # 0.4.0: say WHY a meter is 'partial'
                    item.setToolTip(STATUS_HELP.get(str(text), "") +
                                    ("\n" + "\n".join(r.get("errors", [])) if r.get("errors") else ""))
                else:                                    # 0.6.0: column meaning on every cell
                    item.setToolTip(gui_help.METER_COLUMNS.get(self.METER_COLUMNS[j], "") +
                                    ("\nSource: {0}".format(r.get("mac_source")) if j == 2 and r.get("mac_source")
                                     else "") +
                                    ("\nSkew {0} s".format(r.get("clock_skew_s")) if j == 9 else ""))
                self.meters_table.setItem(i, j, item)
        self.meters_table.resizeColumnsToContents()

    # 0.2.0: waveform panel -------------------------------------------------------------
    WAVE_CHANNELS = ["V1", "I1", "V2", "I2", "V3", "I3", "I4"]

    def _build_wave_tab(self) -> QtWidgets.QWidget:
        """Meters and channels by tick box, capture now or on a schedule, live pyqtgraph, .vszh5."""
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        grid = QtWidgets.QGridLayout()
        grid.addWidget(QtWidgets.QLabel("Meters:"), 0, 0)
        self.wave_meter_boxes: Dict[str, Any] = {}
        self._qsettings = QtCore.QSettings("NRAO-GBO", "AB-Power-Meter-Admin")
        ticked = str(self._qsettings.value("wave/meters", "") or "").split(",")
        for i, ip in enumerate(self.SITE_IPS.split(",")):
            box = QtWidgets.QCheckBox(registry.label(ip))     # 0.4.0: name + IP; remembered ticks
            box.setChecked(ip in ticked)
            box.toggled.connect(self._wave_ticks_changed)
            self.wave_meter_boxes[ip] = box
            grid.addWidget(box, 0, 1 + i)
        self.wave_this_box = QtWidgets.QCheckBox("IP on the left")
        self.wave_this_box.setToolTip("Also capture the meter selected in the left panel (e.g. a test emulator).")
        grid.addWidget(self.wave_this_box, 0, 6)
        grid.addWidget(QtWidgets.QLabel("Channels:"), 1, 0)
        self.wave_chan_boxes: Dict[str, Any] = {}
        for i, name in enumerate(self.WAVE_CHANNELS):
            box = QtWidgets.QCheckBox(name)
            box.setChecked(name in ("V1", "I1"))
            self.wave_chan_boxes[name] = box
            grid.addWidget(box, 1, 1 + i)
        layout.addLayout(grid)
        row = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton("Read settings (read only)")
        b.clicked.connect(self._wave_settings)
        row.addWidget(b)
        row.addWidget(QtWidgets.QLabel("Capture #"))
        self.wave_capture_combo = QtWidgets.QComboBox()
        self.wave_capture_combo.addItems(["1", "2"])
        row.addWidget(self.wave_capture_combo)
        self.wave_now_btn = QtWidgets.QPushButton("Capture now")
        self.wave_now_btn.clicked.connect(lambda: self._wave_start(scheduled=False))
        row.addWidget(self.wave_now_btn)
        row.addWidget(QtWidgets.QLabel("every"))
        self.wave_every = QtWidgets.QSpinBox()
        self.wave_every.setRange(1, 1440)
        self.wave_every.setValue(15)
        self.wave_every.setSuffix(" min")
        row.addWidget(self.wave_every)
        row.addWidget(QtWidgets.QLabel("count"))
        self.wave_count = QtWidgets.QSpinBox()
        self.wave_count.setRange(1, 100000)
        self.wave_count.setValue(8)
        row.addWidget(self.wave_count)
        self.wave_sched_btn = QtWidgets.QPushButton("Start schedule")
        self.wave_sched_btn.clicked.connect(lambda: self._wave_start(scheduled=True))
        row.addWidget(self.wave_sched_btn)
        self.wave_stop_btn = QtWidgets.QPushButton("Stop / Abort")
        self.wave_stop_btn.setEnabled(False)
        self.wave_stop_btn.clicked.connect(self._wave_stop_now)
        row.addWidget(self.wave_stop_btn)
        row.addStretch(1)
        layout.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Record to:"))
        self.wave_out = QtWidgets.QLineEdit(os.path.join(safety.state_dir(), "waveforms.vszh5"))
        row.addWidget(self.wave_out, 1)
        browse = QtWidgets.QPushButton("Browse ...")
        browse.clicked.connect(self._wave_browse)
        row.addWidget(browse)
        layout.addLayout(row)
        self.wave_status = QtWidgets.QLabel("Read settings first. Captures send N13 commands (tier 1).")
        self.wave_status.setWordWrap(True)
        layout.addWidget(self.wave_status)
        self._wave_curves: Dict[Any, Any] = {}
        self._wave_info: Dict[str, Any] = {}
        self._wave_stop = threading.Event()
        self._wave_thread: Optional[threading.Thread] = None
        try:
            import pyqtgraph as pg                                 # live plots (optional)
            self._pg = pg
            self.wave_plot = pg.GraphicsLayoutWidget()
            self.wave_pv = self.wave_plot.addPlot(row=0, col=0, title="Voltage (V, primary)")
            self.wave_pa = self.wave_plot.addPlot(row=1, col=0, title="Current (A, primary)")
            for plot in (self.wave_pv, self.wave_pa):
                plot.showGrid(x=True, y=True, alpha=0.3)
                plot.addLegend(offset=(10, 10))
                plot.setLabel("bottom", "Time", units="s")
            layout.addWidget(self.wave_plot, 1)
            QtCore.QTimer.singleShot(0, self._apply_plot_axis)
        except Exception as exc:                                   # noqa: BLE001 - recording still works
            self._pg = None
            layout.addWidget(QtWidgets.QLabel("pyqtgraph not available ({0}) - recording only.".format(exc)), 1)
        return tab

    def _wave_ticks_changed(self, *_: Any) -> None:
        """Remember the ticked meters; settings read earlier no longer apply."""
        ticked = [ip for ip, box in self.wave_meter_boxes.items() if box.isChecked()]
        self._qsettings.setValue("wave/meters", ",".join(ticked))
        self._wave_info = {}

    def _wave_ips(self) -> List[str]:
        ips = [ip for ip, box in self.wave_meter_boxes.items() if box.isChecked()]
        if self.wave_this_box.isChecked() and self.current_ip() and self.current_ip() not in ips:
            ips.append(self.current_ip())
        return ips

    def _wave_factory(self, ip: str) -> MeterAdminClient:
        return self.make_client(ip)

    def _wave_browse(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Record to", self.wave_out.text(),
                                                        "Veusz HDF5 (*.vszh5)")
        if path:
            self.wave_out.setText(path)

    def _wave_settings(self) -> None:
        """Read the oscillograph settings (read only) and tick what the meters record.

        0.7.0: the channel tick boxes are set to the quantities the ticked meters
        actually record (e.g. type 0 with Ch-A = V3, Ch-B = I3 ticks V3 and I3);
        the others are unticked.  Nothing is written to a meter.
        """
        ips = self._wave_ips()

        def work() -> Dict[str, Any]:
            out = {}
            for ip in ips:
                try:
                    with self._wave_factory(ip) as meter:
                        st = waveform.osc_settings(meter)
                    out[ip] = {"settings": st, "channels": sorted(st["channels"])}
                except Exception as exc:                           # noqa: BLE001
                    out[ip] = {"error": str(exc)}
            return out

        def done(info: Dict[str, Any]) -> None:
            self._wave_info = info
            recorded = set()
            for i in info.values():
                for quantity in i.get("settings", {}).get("channels", {}).values():
                    recorded.add(str(quantity).split("#")[0])
            if recorded:
                for name, box in self.wave_chan_boxes.items():
                    box.setChecked(name in recorded)
            lines = []
            for ip, i in info.items():
                if "error" in i:
                    lines.append("{0}: NOT USED - {1}".format(ip, i["error"]))
                else:
                    st = i["settings"]
                    lines.append("{0}: type {1} ({2}), fs {3}{4}, capture: {5}".format(
                        ip, st["oscillograph_type"], st["type_text"], waveform.fs_text(st), "",
                        ", ".join("{0}={1}".format(waveform.CHANNELS[c], st["channels"][c]) for c in i["channels"])))
            if recorded:
                lines.append("Channel ticks set to what the meters record: {0}".format(
                    ", ".join(n for n in self.WAVE_CHANNELS if n in recorded)))
            self.wave_status.setText("\n".join(lines) or "No meter selected.")

        self._run(work, done, "Oscillograph settings")

    def _wave_start(self, scheduled: bool) -> None:
        # 0.4.0: the meters and channels are the tick boxes AT THIS MOMENT (0.3.x used the
        # list from the last 'Read settings', which ignored later tick changes).
        ips = self._wave_ips()
        names = [n for n, box in self.wave_chan_boxes.items() if box.isChecked()]
        if not ips or not names:
            self.wave_status.setText("Tick at least one meter and one channel.")
            return
        try:
            self.policy().check(1)
        except safety.SafetyError as exc:
            QtWidgets.QMessageBox.warning(self, "Waveform", "{0}\nSet the access level to T1 or higher.".format(exc))
            return
        every_s = self.wave_every.value() * 60.0 if scheduled else 0.0
        count = self.wave_count.value() if scheduled else 1
        text = ("Capture {0} on {1} meter(s):\n{2}\nchannels {3}\n\nEach capture sends N13 commands (tier 1): "
                "trigger, one channel select per channel, release.\nRecording to {4}").format(
            "{0} times every {1} min".format(count, self.wave_every.value()) if scheduled else "once now",
            len(ips), "\n".join(registry.label(ip) for ip in ips), ", ".join(names), self.wave_out.text())
        if QtWidgets.QMessageBox.question(self, "Confirm waveform capture", text) != \
                QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            pw = self.passwords(ips)
        except safety.SafetyError as exc:
            QtWidgets.QMessageBox.warning(self, "Waveform", str(exc))
            return
        policy = self.policy()
        out_path = self.wave_out.text()
        axis = self.time_axis
        capture_no = int(self.wave_capture_combo.currentText())
        times = waveform.schedule_times(None, every_s or 1.0, count)
        self._wave_stop.clear()
        self.wave_stop_btn.setEnabled(True)
        self.wave_now_btn.setEnabled(False)
        self.wave_sched_btn.setEnabled(False)
        lock = threading.Lock()

        def on_block(ip: str, fs: float, quantity: str, ch: int, pts: List[int], block: int, n: int, k: float) -> None:
            self._bridge.done.emit(self._wave_block, (ip, fs, quantity, ch, list(pts), block, n, k))

        def one(ip: str) -> None:
            try:
                with self._wave_factory(ip) as meter:
                    st = waveform.osc_settings(meter)              # read only; fresh for every capture
                    chans = waveform.resolve_channels(names, st)
                    live_fs = st["fs_hz"] or waveform.TYPE0_SPC * float(st["line_hz"] or 60.0)
                    cap = waveform.capture(
                        meter, policy, pw, chans, st, capture_no=capture_no,
                        on_block=lambda ch, pts, b, n: on_block(
                            ip, live_fs, st["channels"][ch], ch, pts, b, n,
                            waveform.scale_factor(st["channels"][ch], st)),
                        should_stop=self._wave_stop.is_set)
                self._bridge.done.emit(self._wave_final, (
                    ip, float(cap.settings["fs_hz"]), cap.t0_epoch,
                    {c["channel"]: c["scaled"] for c in cap.channels.values()}))
                with lock:
                    tag = waveform.append_vszh5(out_path, cap, time_axis=axis)
                logger.info("Waveform %s %s recorded (%s; fs %.1f Hz) -> %s", registry.label(ip), tag,
                            ", ".join("{0} {1} pts{2}".format(
                                c["quantity"], len(c["counts"]),
                                ", rms/F14 {0:.3f}".format(c["rms_ratio"]) if c.get("rms_ratio") else "")
                                for c in cap.channels.values()), cap.settings["fs_hz"], out_path)
                for w in cap.warnings:
                    logger.warning("Waveform %s: %s", ip, w)
            except Exception as exc:                               # noqa: BLE001 - per meter
                logger.error("Waveform %s: %s", registry.label(ip), exc)

        def worker() -> None:
            import datetime as _dt
            try:
                for when in times:
                    while not self._wave_stop.is_set() and _dt.datetime.now() < when:
                        self._wave_stop.wait(min(1.0, (when - _dt.datetime.now()).total_seconds()))
                    if self._wave_stop.is_set():
                        break
                    threads = [threading.Thread(target=one, args=(ip,), daemon=True) for ip in ips]
                    for t in threads:
                        t.start()
                    for t in threads:
                        t.join()
            finally:
                self._bridge.done.emit(self._wave_finished, None)

        self._wave_thread = threading.Thread(target=worker, name="ABAdmin-waveform", daemon=True)
        self._wave_thread.start()
        self.wave_status.setText("Capturing {0} ... (Stop / Abort releases the hold at once)".format(
            ", ".join(registry.label(ip) for ip in ips)))

    def _set_time_axis(self, key: str) -> None:
        """Menu: new time axis for the live plot, the next recordings and (on request) the file."""
        self.time_axis = key
        QtCore.QSettings("NRAO-GBO", "AB-Power-Meter-Admin").setValue("wave/time_axis", key)
        self._apply_plot_axis()
        self._redraw_wave_curves()
        path = self.wave_out.text() if hasattr(self, "wave_out") else ""
        if path and os.path.exists(path):
            ask = QtWidgets.QMessageBox.question(
                self, "Waveform time axis", "Re-draw the pages of the recording\n{0}\nwith '{1}'?\n"
                "(The data are not changed; all three time axes are stored in the file.)".format(
                    path, waveform.TIME_AXES[key]))
            if ask == QtWidgets.QMessageBox.StandardButton.Yes:
                try:
                    waveform.set_time_axis(path, key)
                    self._append_log(logging.INFO, "Recording re-drawn with '{0}': {1}".format(key, path))
                except Exception as exc:                            # noqa: BLE001 - e.g. file open in Veusz
                    QtWidgets.QMessageBox.warning(self, "Waveform time axis", str(exc))

    def _apply_plot_axis(self) -> None:
        """Bottom axis of the live plots: numbers (capture) or date/time (local, UTC)."""
        if getattr(self, "_pg", None) is None:
            return
        pg = self._pg
        for plot in (self.wave_pv, self.wave_pa):
            try:                                   # room for half of the last ISO label
                plot.layout.setContentsMargins(1, 1, 1 if self.time_axis == "capture" else 120, 1)
            except Exception:                      # noqa: BLE001 - cosmetic only
                pass
            if self.time_axis == "capture":
                axis = pg.AxisItem(orientation="bottom")
                plot.setAxisItems({"bottom": axis})
                plot.setLabel("bottom", "Time from the first sample", units="s")
            else:
                # 0.7.0: every major tick shows the whole ISO-8601 instant
                # (pyqtgraph's DateAxisItem showed only "03.870" on a 0.23 s capture).
                axis = iso_axis.make_axis(pg, "utc" if self.time_axis == "utc" else "local")
                plot.setAxisItems({"bottom": axis})
                plot.setLabel("bottom", iso_axis.label_for(self.time_axis))

    def _wave_x(self, n: int, fs: float, t0: Optional[float]) -> Any:
        """x values of n samples for the chosen time axis."""
        import numpy as np
        rel = np.arange(n) / float(fs or 1.0)
        return rel if (self.time_axis == "capture" or t0 is None) else t0 + rel

    def _redraw_wave_curves(self) -> None:
        for key, info in getattr(self, "_wave_data", {}).items():
            if key in self._wave_curves:
                self._wave_curves[key].setData(self._wave_x(len(info["y"]), info["fs"], info["t0"]), info["y"])

    def _wave_final(self, payload: tuple) -> None:
        """GUI thread: exact sample rate and start time once a capture is complete."""
        ip, cap_fs, t0, chans = payload
        for ch, y in chans.items():
            key = (ip, ch)
            if key in getattr(self, "_wave_data", {}):
                self._wave_data[key].update(fs=cap_fs, t0=t0, y=y)
        self._redraw_wave_curves()

    def _wave_block(self, payload: tuple) -> None:
        """GUI thread: redraw one channel as its blocks arrive."""
        ip, fs, quantity, ch, pts, block, n, k = payload
        self.wave_status.setText("{0} {1}: block {2}/{3}".format(ip, waveform.CHANNELS.get(ch, ch), block, n))
        if self._pg is None:
            return
        import numpy as np
        key = (ip, ch)
        plot = self.wave_pv if quantity.startswith("V") else self.wave_pa
        if key not in self._wave_curves:
            colours = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b", "#e377c2"]
            pen = self._pg.mkPen(colours[len(self._wave_curves) % len(colours)], width=1.5)
            self._wave_curves[key] = plot.plot([], [], pen=pen, name="{0} {1}".format(registry.label(ip), quantity))
        y = np.asarray(pts, dtype=float) * k
        if not hasattr(self, "_wave_data"):
            self._wave_data = {}
        old = self._wave_data.get(key, {})
        t0 = old.get("t0_live") if block > 1 else None
        if t0 is None:                                    # approximate until the capture is complete
            t0 = __import__("time").time() - len(y) / float(fs or 1.0)
        self._wave_data[key] = {"y": y, "fs": fs, "t0": t0, "t0_live": t0}
        self._wave_curves[key].setData(self._wave_x(len(y), fs, t0), y)

    def _wave_stop_now(self) -> None:
        self._wave_stop.set()
        self.wave_status.setText("Stopping - the running capture releases its hold ...")

    def _wave_finished(self, _result: Any) -> None:
        self.wave_stop_btn.setEnabled(False)
        self.wave_now_btn.setEnabled(True)
        self.wave_sched_btn.setEnabled(True)
        self.wave_status.setText("Done. Recording: {0}".format(self.wave_out.text()))

    def _build_audit_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        button = QtWidgets.QPushButton("Refresh audit log")
        button.clicked.connect(self._show_audit)
        layout.addWidget(button)
        self.audit_text = QtWidgets.QPlainTextEdit()
        self.audit_text.setReadOnly(True)
        layout.addWidget(self.audit_text)
        return tab

    # -------------------------------------------------------------------------
    # %%% Theme
    # -------------------------------------------------------------------------
    def apply_theme(self, dark: bool) -> None:
        """Switch between the monitor's dark palette and the Qt default."""
        self._dark = bool(dark)
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.setStyleSheet(DARK_STYLE if dark else LIGHT_STYLE)
        self._act_theme.setText("Switch to &Light Theme" if dark else "Switch to &Dark Theme")
        if getattr(self, "_pg", None) is not None:                 # 0.2.0: live plot follows the theme
            self.wave_plot.setBackground("#1e1e2e" if dark else "w")

    # -------------------------------------------------------------------------
    # %%% Client and background execution
    # -------------------------------------------------------------------------
    def _install_help(self) -> None:
        """0.6.0: tool tip + What's This on every control (texts in ab_admin/gui_help.py)."""
        def put(widget: Any, text: str) -> None:
            if widget is not None and text:
                widget.setToolTip(text)
                widget.setWhatsThis(text)
        for attr, text in gui_help.WIDGETS.items():
            put(getattr(self, attr, None), text)
        for widget in self.findChildren(QtWidgets.QWidget):
            text = widget.text() if isinstance(widget, (QtWidgets.QLabel, QtWidgets.QAbstractButton)) else ""
            if text in gui_help.TEXTS and not widget.toolTip():
                put(widget, gui_help.TEXTS[text])
            elif text and not widget.toolTip():
                for start, tip in gui_help.TEXTS_STARTING.items():
                    if text.startswith(start):
                        put(widget, tip)
        for i in range(self.tier_combo.count()):
            self.tier_combo.setItemData(i, gui_help.TIERS.get(int(self.tier_combo.itemData(i)), ""),
                                        QtCore.Qt.ItemDataRole.ToolTipRole)
        for i, key in enumerate(("auto", "0", "1")):
            self.base_combo.setItemData(i, gui_help.BASES[key], QtCore.Qt.ItemDataRole.ToolTipRole)
        for i in range(self.tabs.count()):
            name = self.tabs.tabText(i)
            self.tabs.setTabToolTip(i, {
                "Meters": "Inventory (MAC, ratios, firmware, clock, wiring) and clock check / sync of many "
                          "meters.",
                "Waveform": "Oscillograph captures of the ticked meters and channels: live plot and .vszh5 "
                            "recording (View > Waveform time axis).",
                "Tables": "Read any data table of the meter on the left; edit configuration tables.",
                "Commands": "N13 commands (clock, clears, channel selects ...).",
                "Logs": "Event, Min/Max and snapshot logs.",
                "Diagnostics": "Probe output.",
                "Audit": "Everything this tool did (audit.jsonl)."}.get(name, ""))
        for row in range(self.table_list.count()):
            item = self.table_list.item(row)
            tbl = get_table(item.data(QtCore.Qt.ItemDataRole.UserRole))
            item.setToolTip("{0} - {1} ({2}): {3} file {4}, {5} elements, {6}.{7}".format(
                tbl.key, tbl.title, tbl.ref, "floating-point" if tbl.ftype == "F" else "integer",
                tbl.file_no, tbl.n_elements, {"R": "read only", "RW": "read / write (configuration)",
                                               "W": "write only (command)"}.get(tbl.access, tbl.access),
                ("\n" + tbl.note) if tbl.note else ""))
        for table, helptexts in ((self.table_widget, gui_help.TABLE_COLUMNS),
                                 (self.cmd_table, gui_help.COMMAND_COLUMNS),
                                 (self.meters_table, gui_help.METER_COLUMNS)):
            for col in range(table.columnCount()):
                header = table.horizontalHeaderItem(col)
                if header is not None:
                    header.setToolTip(helptexts.get(header.text(), ""))
        for row in range(self.cmd_table.rowCount()):
            name_item = self.cmd_table.item(row, 0)
            spec = commands.COMMANDS.get(name_item.text()) if name_item else None
            if spec is not None:
                for col in range(3):
                    item = self.cmd_table.item(row, col)
                    if item is not None:
                        item.setToolTip("{0} ({1}): {2}".format(name_item.text(), TIER_NAMES[spec.tier], spec.help))
        for i in range(self.log_kind.count()):
            self.log_kind.setItemData(i, {
                23: "Event log: power-up, configuration and setpoint events with time stamps.",
                24: "Min/Max log: minimum and maximum of 84 parameters with their time stamps.",
                54: "Snapshot V/I log: periodic voltage / current snapshots.",
                59: "Snapshot power log: periodic power snapshots."}.get(int(self.log_kind.itemData(i)), ""),
                QtCore.Qt.ItemDataRole.ToolTipRole)
        for ip, box in self.wave_meter_boxes.items():
            put(box, "Capture {0}: tick to include this meter in 'Capture now' and the schedule (several "
                     "meters run in parallel). The ticks are remembered.".format(registry.label(ip)))
        for name, box in self.wave_chan_boxes.items():
            put(box, gui_help.CHANNELS.get(name, name))
        for action in self.findChildren(QAction):
            if action.text() in gui_help.MENU:
                action.setToolTip(gui_help.MENU[action.text()])
        self._act_theme.setToolTip("Switch between the dark and the light display theme.")

    def current_ip(self) -> str:
        """IP from the combo (site entries carry the IP as item data)."""
        text = self.ip_combo.currentText().strip()
        return text.split()[0] if text else ""

    def client(self) -> MeterAdminClient:
        """Client for the current settings (re-created when they change)."""
        key = (self.current_ip(), self.port_spin.value(), self.base_choice(),
               self.bytes_spin.value(), self.timeout_spin.value())
        if self._client is None or key != self._client_key:
            if self._client is not None:
                self._client.close()
            self._client = MeterAdminClient(key[0], key[1], element_base=key[2], max_bytes=key[3], timeout=key[4])
            self._client_key = key
        return self._client

    def base_choice(self) -> Optional[int]:
        """None (auto: registry / 0), 0 or 1 from the left panel."""
        return self.base_combo.currentData()

    def make_client(self, ip: str, port: Optional[int] = None) -> MeterAdminClient:
        """0.4.0: ONE factory for every tab (base, bytes, timeout from the left panel)."""
        if port is None:
            port = self.port_spin.value() if ip == self.current_ip() else 2222
        timeout = self.timeout_spin.value()
        return MeterAdminClient(ip, port, element_base=self.base_choice(), max_bytes=self.bytes_spin.value(),
                                timeout=timeout, connect_timeout=min(5.0, timeout))

    def passwords(self, ips: List[str]) -> Any:
        """One password (int) or a PasswordBook (tick box); raises SafetyError when cancelled."""
        def prompt(ip: str) -> Optional[str]:
            label = "Unit password ({0}):".format("all meters" if ip == "all meters" else registry.label(ip))
            text, ok = QtWidgets.QInputDialog.getText(self, "Unit password", label,
                                                      QtWidgets.QLineEdit.EchoMode.Password)
            return text if ok else None
        return safety.get_passwords(ips, per_meter=self.pw_per_meter.isChecked(), prompt=prompt)

    def policy(self) -> safety.SafetyPolicy:
        return safety.SafetyPolicy(int(self.tier_combo.currentData()))

    def _run(self, work: Callable[[], Any], on_done: Callable[[Any], None], label: str) -> bool:
        """Run ``work`` in a background thread; ``on_done(result)`` in the GUI thread."""
        if not self._busy.acquire(blocking=False):
            self.statusBar().showMessage("Busy - wait for the running meter operation.")
            return False
        self.statusBar().showMessage(label + " ...")

        def finished(result: Any) -> None:
            self.statusBar().showMessage(label + " - done.")
            on_done(result)

        def target() -> None:
            try:
                result = work()
                self._bridge.done.emit(finished, result)
            except Exception as exc:                     # noqa: BLE001 - shown to the operator
                logger.debug(traceback.format_exc())
                self._bridge.failed.emit(label, exc)
            finally:
                self._busy.release()

        thread = threading.Thread(target=target, name="ABAdmin-" + label, daemon=True)
        self._threads = [t for t in self._threads if t.is_alive()] + [thread]
        thread.start()
        return True

    def _on_failed(self, label: str, exc: Exception) -> None:
        text = "{0} failed: {1}: {2}".format(label, type(exc).__name__, exc)
        self._append_log(logging.ERROR, text)
        self.statusBar().showMessage(text)
        if isinstance(exc, (safety.SafetyError, ValueError)):
            QtWidgets.QMessageBox.warning(self, label, str(exc))

    def _append_log(self, level: int, text: str) -> None:
        colour = LEVEL_COLOUR.get(level, "#cdd6f4")
        self.console.appendHtml('<span style="color:{0}">{1}</span>'.format(
            colour, text.replace("&", "&amp;").replace("<", "&lt;")))

    def _disconnect(self) -> None:
        if self._client is not None:
            self._client.close()
        self._append_log(logging.INFO, "Disconnected.")

    def _tier_changed(self) -> None:
        tier = int(self.tier_combo.currentData())
        texts = {0: "Read only - no writes possible.",
                 1: "Operational commands allowed (set clock, clear min/max, logs ...).",
                 2: "Configuration writes allowed (demand, snapshot, setpoints without relays).",
                 3: "CRITICAL writes allowed: PT/CT, voltage mode, IP, relays, factory reset."}
        self.tier_label.setText(texts[tier])
        self.tier_label.setStyleSheet("color: {0};".format(TIER_COLOUR.get(tier, "")))
        safety.audit("gui-tier-changed", ip=self.current_ip(), tier=tier)
        self._show_schema()

    # -------------------------------------------------------------------------
    # %%% Tables tab
    # -------------------------------------------------------------------------
    def selected_table(self) -> str:
        item = self.table_list.currentItem()
        return item.data(QtCore.Qt.ItemDataRole.UserRole) if item is not None else "F14"

    def _show_schema(self) -> None:
        """Fill the table with the schema (no values) so the fields are visible before a read."""
        tbl = get_table(self.selected_table())
        self.table_note.setText("{0} - {1} ({2}), file {3}{4}, {5} elements. {6}".format(
            tbl.key, tbl.title, tbl.ref, tbl.ftype, tbl.file_no, tbl.n_elements, tbl.note))
        if self._last_reading is not None and self._last_reading.table.key == tbl.key:
            self._fill(self._last_reading)
            return
        if tbl.key in getattr(self, "_harmonics", {}):                  # 0.4.0: last harmonic read
            self._fill(self._harmonics[tbl.key])
            return
        fields = [f for f in tbl.fields if f.kind != "reserved"]
        self._fill_rows(tbl.key, [(f, "") for f in fields])

    def _fill_rows(self, table_key: str, rows: List[tuple]) -> None:
        tbl = get_table(table_key)
        tier = int(self.tier_combo.currentData())
        editable_table = tbl.access == "RW"
        self.table_widget.setRowCount(len(rows))
        for r, (fld, value_text) in enumerate(rows):
            cells = [fld.param, fld.name, value_text, fld.unit, TIER_NAMES[fld.tier] if fld.tier else "", ""]
            for c, text in enumerate(cells):
                item = QtWidgets.QTableWidgetItem(str(text))
                flags = QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsSelectable
                if c == 5 and editable_table and fld.writable and fld.kind != "password" and 0 < fld.tier <= tier:
                    flags |= QtCore.Qt.ItemFlag.ItemIsEditable
                    item.setToolTip("Enter a new value ({0}); enum fields accept the text or the number".format(
                        ", ".join("{0}={1}".format(k, v) for k, v in (fld.enum or {}).items())[:400] or fld.kind))
                item.setFlags(flags)
                if c == 1:                               # full name + manual note on hover
                    item.setToolTip("{0} (param {1}, element {2}){3}".format(
                        fld.name, fld.param, ",".join(str(e) for e in fld.elements),
                        "\n" + fld.note if fld.note else ""))
                if c == 4 and fld.tier:
                    item.setForeground(QtGui.QColor(TIER_COLOUR[fld.tier]))
                if c == 0:                               # 0.6.0: help on every cell
                    item.setToolTip("Parameter {0} of {1} ({2}); element(s) {3}".format(
                        fld.param, tbl.key, tbl.ref, ",".join(str(e) for e in fld.elements)))
                elif c == 2:
                    item.setToolTip("{0} = {1} {2}\nDecoded as {3}{4}".format(
                        fld.name, value_text or "(not read yet - press Read)", fld.unit,
                        {"float": "a 32-bit float", "int": "an integer", "enum": "a named choice",
                         "bits": "bit flags (hex + names)", "me": "mantissa x 10^exponent",
                         "energy5": "a 5-word energy counter (whole units)", "ts4": "a time stamp",
                         "password": "write-only password", "reserved": "reserved"}.get(fld.kind, fld.kind),
                        ("\n" + fld.note) if fld.note else ""))
                elif c == 3:
                    item.setToolTip("Unit of {0}: {1}".format(fld.name, fld.unit or "none (count / code)"))
                elif c == 4:
                    item.setToolTip(gui_help.TIERS.get(fld.tier, "") if fld.tier else "Read only parameter.")
                elif c == 5 and not (flags & QtCore.Qt.ItemFlag.ItemIsEditable):
                    item.setToolTip("Not editable: " + (
                        "read-only parameter" if not fld.writable else
                        "a command table - use the Commands / Logs tabs" if not editable_table else
                        "raise the access level to {0}".format(TIER_NAMES.get(fld.tier, fld.tier))))
                item.setData(QtCore.Qt.ItemDataRole.UserRole, fld.key)
                self.table_widget.setItem(r, c, item)
        # 0.4.0: every column can be dragged (Interactive).  Widths are fitted to the
        # contents only when another table is shown, so a dragged width survives
        # re-reads and auto-refresh.
        header = self.table_widget.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        if getattr(self, "_sized_table", None) != table_key or value_fill_first(rows, self):
            self.table_widget.resizeColumnsToContents()
            self.table_widget.setColumnWidth(1, max(260, min(self.table_widget.columnWidth(1), 520)))
            self.table_widget.setColumnWidth(2, max(140, min(self.table_widget.columnWidth(2), 360)))
            self._sized_table = table_key

    def _fill(self, reading: TableReading) -> None:
        values = reading.values
        self._fill_rows(reading.table.key, [(v.field, v.text) for v in values.values()])
        self.statusBar().showMessage("{0} read from {1} at {2} ({3:.2f} s)".format(
            reading.table.key, reading.ip, reading.read_utc, reading.duration_s))

    def read_table_blocking(self, key: str) -> TableReading:
        """Synchronous read used by tests and scripts (GUI thread)."""
        reading = self.client().read_table(key)
        self._last_reading = reading
        for row in range(self.table_list.count()):
            if self.table_list.item(row).data(QtCore.Qt.ItemDataRole.UserRole) == key:
                self.table_list.setCurrentRow(row)
        self._fill(reading)
        return reading

    def _read_selected(self) -> None:
        key = self.selected_table()
        if not get_table(key).readable:
            QtWidgets.QMessageBox.information(self, "Write-only table",
                                              "{0} is a command table: use the Commands / Logs tabs.".format(key))
            return
        client = self.client()

        def done(reading: TableReading) -> None:
            self._last_reading = reading
            if self.selected_table() == reading.table.key:
                self._fill(reading)

        self._run(lambda: client.read_table(key), done, "Read " + key)

    def _toggle_auto(self, on: bool) -> None:
        if on:
            self._auto_timer.start(self.auto_spin.value() * 1000)
        else:
            self._auto_timer.stop()

    def _auto_read(self) -> None:
        if get_table(self.selected_table()).readable and not self._busy.locked():
            self._read_selected()

    def _collect_changes(self) -> Dict[str, Any]:
        changes: Dict[str, Any] = {}
        for row in range(self.table_widget.rowCount()):
            item = self.table_widget.item(row, 5)
            if item is not None and item.text().strip():
                changes[item.data(QtCore.Qt.ItemDataRole.UserRole)] = item.text().strip()
        return changes

    def _plan_changes(self) -> None:
        key = self.selected_table()
        changes = self._collect_changes()
        if not changes:
            QtWidgets.QMessageBox.information(self, "Plan", "Enter new values in the 'New value' column first "
                                              "(raise the access tier to make fields editable).")
            return
        client = self.client()
        self._run(lambda: client.plan_table_write(key, changes), self._confirm_and_execute, "Plan " + key)

    # -------------------------------------------------------------------------
    # %%% Confirm / execute (shared by tables, commands and restore)
    # -------------------------------------------------------------------------
    def _confirm_and_execute(self, plan: safety.WritePlan) -> None:
        self._append_log(logging.INFO, "Plan:\n" + plan.summary())
        policy = self.policy()
        try:
            policy.check(plan.tier)
        except safety.SafetyError as exc:
            QtWidgets.QMessageBox.warning(self, "Not allowed", "{0}\n\n{1}".format(exc, plan.summary()))
            return
        needs_pw = get_table(plan.table_key).password_element is not None
        dialog = ConfirmDialog(self, plan, needs_pw)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            safety.audit("write-cancelled", ip=plan.ip, table=plan.table_key, description=plan.description)
            self._append_log(logging.WARNING, "Write cancelled - nothing was sent.")
            return
        try:
            password = dialog.take_password()
        except safety.SafetyError as exc:
            QtWidgets.QMessageBox.warning(self, "Password", str(exc))
            return
        client = self.client()

        def done(result: safety.WriteResult) -> None:
            level = logging.INFO if result.ok else logging.ERROR
            self._append_log(level, ("OK: " if result.ok else "FAILED: ") + result.message +
                             ("  backup: " + result.backup_path if result.backup_path else ""))
            box = QtWidgets.QMessageBox.information if result.ok else QtWidgets.QMessageBox.critical
            box(self, "Write result", result.message)
            self._show_audit()
            if not plan.is_command:
                self._read_selected_later()

        self._run(lambda: client.execute(plan, policy, password), done, "Execute " + plan.table_key)

    def _read_harmonics(self) -> None:
        """Select the harmonic channel (tier 1) and read F23-F28 (0.4.0)."""
        policy = self.policy()
        try:
            policy.check(1)
        except safety.SafetyError as exc:
            QtWidgets.QMessageBox.warning(self, "Harmonics", "{0}\nSet the access level to T1.".format(exc))
            return
        ip = self.current_ip()
        channel = int(self.harm_combo.currentData())
        if QtWidgets.QMessageBox.question(
                self, "Confirm", "Select harmonic channel '{0}' on {1} (N13 command, tier 1) and read "
                "F23-F28?".format(self.harm_combo.currentText(), registry.label(ip))) != \
                QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            password = self.passwords([ip])
        except safety.SafetyError as exc:
            QtWidgets.QMessageBox.warning(self, "Harmonics", str(exc))
            return
        client = self.client()

        def done(out: tuple) -> None:
            result, readings = out
            if not result.ok:
                self._append_log(logging.ERROR, "Harmonic channel selection failed: " + result.message)
                return
            self._harmonics = readings
            key = self.selected_table() if self.selected_table() in readings else "F25"
            self._last_reading = readings[key]
            for row in range(self.table_list.count()):
                if self.table_list.item(row).data(QtCore.Qt.ItemDataRole.UserRole) == key:
                    self.table_list.setCurrentRow(row)
            self._fill(readings[key])
            self._append_log(logging.INFO, "Harmonics of {0} read ({1}).".format(
                self.harm_combo.currentText(), ", ".join(readings)))

        self._run(lambda: commands.read_harmonics(client, policy, password, channel), done, "Harmonics")

    def _read_selected_later(self) -> None:
        QtCore.QTimer.singleShot(300, self._read_selected)

    # -------------------------------------------------------------------------
    # %%% Commands / logs / diagnostics / audit
    # -------------------------------------------------------------------------
    def _run_command(self) -> None:
        row = self.cmd_table.currentRow()
        if row < 0:
            QtWidgets.QMessageBox.information(self, "Command", "Select a command first.")
            return
        name = self.cmd_table.item(row, 0).text()
        arg_text = self.cmd_arg.text().strip()
        argument: Any = arg_text or None
        client = self.client()
        self._run(lambda: commands.plan_command(client, name, argument), self._confirm_and_execute, "Plan " + name)

    def _read_logs(self) -> None:
        policy = self.policy()
        if policy.allowed_tier < 1:
            QtWidgets.QMessageBox.information(self, "Logs", "Selecting a log writes N22: raise the access tier to "
                                              "'T1 operational' first.")
            return
        log_id = int(self.log_kind.currentData())
        count = self.log_count.value()
        first = int(self.log_param.currentData())
        forward = not self.log_reverse.isChecked()
        client = self.client()

        def done(out: tuple) -> None:
            result, records = out
            if not result.ok:
                self._append_log(logging.ERROR, "Log selection failed: " + result.message)
                return
            if not records:
                self.log_table.setRowCount(0)
                return
            keys = list(records[0].values)
            self.log_table.setColumnCount(len(keys))
            self.log_table.setHorizontalHeaderLabels([records[0].values[k].field.name for k in keys])
            for c, k in enumerate(keys):                 # 0.6.0: header help from the manual
                fld = records[0].values[k].field
                self.log_table.horizontalHeaderItem(c).setToolTip("{0} (param {1}){2}{3}".format(
                    fld.name, fld.param, " [{0}]".format(fld.unit) if fld.unit else "",
                    ("\n" + fld.note) if fld.note else ""))
            self.log_table.setRowCount(len(records))
            for r, rec in enumerate(records):
                for c, k in enumerate(keys):
                    self.log_table.setItem(r, c, QtWidgets.QTableWidgetItem(rec.values[k].text))
            self.log_table.resizeColumnsToContents()
            self._append_log(logging.INFO, "{0} log records read.".format(len(records)))

        self._run(lambda: commands.read_log(client, policy, log_id, count, forward, first), done, "Read log")

    def _probe(self) -> None:
        client = self.client()
        port = self.port_spin.value()

        def work() -> str:
            lines = ["Probe {0}:{1} - read only".format(client.ip, port)]
            for p, err in probe_ports(client.ip, (port, 44818, 80), 3.0).items():
                lines.append("  TCP {0:<6} {1}".format(p, "open" if err is None else "closed ({0})".format(err)))
            client.connect()
            echo = "OK" if client.echo() else "MISMATCH"
            lines.append("  CSP session conn id 0x{0:08X}; echo {1}".format(client.link.conn_id, echo))
            best = client.detect_element_base()          # 0.4.0: single-element test, saved per meter
            lines.append("  -> element base: {0}".format(
                best if best is not None else "UNCLEAR - writes will be refused"))
            if best is not None:
                lines.append("     (N30 offset 5 returned elements {0}; saved to the registry)".format(
                    "5-6: the card counts from 1" if best == 0 else "6-7: the card counts from 0"))
                client.element_base = best
                diag = client.read_table("N30").values
                for key in ("bulletin_number", "master_module_frn", "options_bit_field", "smart_communication_card_type",
                            "smart_communication_card_frn", "device_id", "real_time_clock_status",
                            "general_purpose_status_bits", "block_write_error_block_size_id",
                            "block_write_error_parameter_number"):
                    if key in diag:
                        lines.append("  {0:<38} {1}".format(diag[key].field.name, diag[key].text))
                lines.append("  (block write error size id {0} = {1})".format(
                    diag["block_write_error_block_size_id"].value,
                    block_name(int(diag["block_write_error_block_size_id"].value or 0))
                    if diag["block_write_error_block_size_id"].value else "no error"))
            safety.audit("probe", ip=client.ip, element_base=best)
            return "\n".join(lines)

        def done(text: str) -> None:
            self.diag_text.setPlainText(text)
            self.tabs.setCurrentIndex(self.tabs.indexOf(self.diag_tab))

        self._run(work, done, "Probe")

    def _show_audit(self) -> None:
        records = safety.read_audit(500)
        self.audit_text.setPlainText("\n".join(json.dumps(r, default=str) for r in records) or "(empty)")

    def _backup_current(self) -> None:
        key = self.selected_table()
        client = self.client()

        def work() -> str:
            reading = client.read_table(key)
            return safety.write_backup(client.ip, key, reading.raw, {k: v.text for k, v in reading.values.items()})

        self._run(work, lambda path: self._append_log(logging.INFO, "Backup written: " + path), "Backup " + key)

    # -------------------------------------------------------------------------
    # %%% File menu
    # -------------------------------------------------------------------------
    def _export_json(self) -> None:
        if self._last_reading is None:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export JSON", "{0}_{1}.json".format(
            self._last_reading.ip, self._last_reading.table.key), "JSON (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"ip": self._last_reading.ip, "table": self._last_reading.table.key,
                           "read_utc": self._last_reading.read_utc, "values": self._last_reading.as_dict()},
                          handle, indent=2, default=str)

    def _export_csv(self) -> None:
        if self._last_reading is None:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export CSV", "{0}_{1}.csv".format(
            self._last_reading.ip, self._last_reading.table.key), "CSV (*.csv)")
        if path:
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["param", "name", "value", "unit", "write_tier"])
                writer.writerows(self._last_reading.rows())

    def _open_state_dir(self) -> None:
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(safety.state_dir()))

    def _show_tiers(self) -> None:
        QtWidgets.QMessageBox.information(self, "Safety tiers", (
            "T0 read only - default.\n"
            "T1 operational - set clock, clear min/max / snapshot, sync demand, select harmonic or\n"
            "     oscillograph channel, select setpoint, read logs (N22).\n"
            "T2 configuration - demand, snapshot, oscillograph set-up, setpoints without relay or\n"
            "     energy actions, self test, status counters.\n"
            "T3 CRITICAL - voltage mode, PT/CT ratios, password, IP/subnet, KYZ pulse relay, relay\n"
            "     force, set kWh/kVARh, factory defaults.  Needs AB_ADMIN_ALLOW_CRITICAL=1.\n\n"
            "Every write: plan -> type the meter IP -> password -> backup -> write -> N30 check ->\n"
            "read-back -> audit log."))

    def _show_about(self) -> None:
        QtWidgets.QMessageBox.information(self, "About AB Power Meter Admin", (
            "AB Power Meter Admin {0} (package {1})\nNRAO / Green Bank Observatory\n\n"
            "Direct Powermonitor II data-table access over CSPv4 / PCCC (TCP 2222),\n"
            "per Rockwell Pub. 1403-IN005A-EN-P App. B.  The AB Power Meter Monitor\n"
            "is not changed by this tool.\n\nAuthor: W. Wallace\nPython {2}  |  Qt binding via {3}").format(
            __version__, PKG_VERSION, sys.version.split()[0], QT_LAYER))

    # -------------------------------------------------------------------------
    # %%% Close
    # -------------------------------------------------------------------------
    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt override
        self._auto_timer.stop()
        if self._client is not None:
            self._client.close()
        logging.getLogger("ABAdmin").removeHandler(self._log_handler)
        event.accept()


# %% ===========================================================================
#    ENTRY POINT
# =============================================================================
def launch(run_event_loop: bool = True, ip: str = "10.16.130.50", port: int = 2222) -> Any:
    """Create the window; run the event loop unless ``run_event_loop`` is False (tests)."""
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    window = AdminWindow(ip, port)
    window.show()
    if not run_event_loop:
        return window
    return app.exec() if hasattr(app, "exec") else app.exec_()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="AB Power Meter Admin GUI")
    parser.add_argument("--ip", default="10.16.130.50")
    parser.add_argument("--port", type=int, default=2222)
    args = parser.parse_args()
    sys.exit(launch(True, args.ip, args.port))
