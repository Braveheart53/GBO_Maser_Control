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
 Version        : 0.0.2 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-03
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

QAction = getattr(QtGui, "QAction", None) or getattr(QtWidgets, "QAction")   # Qt6 / Qt5 location
Signal = getattr(QtCore, "Signal", None) or getattr(QtCore, "pyqtSignal")

from ab_admin import __version__ as PKG_VERSION  # noqa: E402
from ab_admin import commands, compare, safety  # noqa: E402
from ab_admin.client import MeterAdminClient, TableReading  # noqa: E402
from ab_admin.schema_pm2 import TABLES, TIER_NAMES, MINMAX_PARAMETERS, get_table  # noqa: E402
from ab_admin.transport_csp import probe_ports  # noqa: E402

__version__ = "0.0.2"

logger = logging.getLogger("ABAdmin.gui")

#: Site meters (same names as the Grafana dashboard).
SITE_METERS: Dict[str, str] = {"10.16.130.50": "East Feeder and 40ft", "10.16.130.51": "GBT",
                               "10.16.130.52": "20m and 85-1 and Interferometer", "10.16.130.53": "140ft",
                               "10.16.130.54": "Main Site Feeder"}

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
#: Text colour per tier in the tables (same in both themes).
TIER_COLOUR = {1: "#2a7de1", 2: "#d08a00", 3: "#e64553"}
#: Console colours per log level.
LEVEL_COLOUR = {logging.DEBUG: "#7f849c", logging.INFO: "#4c8bf5", logging.WARNING: "#e5a50a",
                logging.ERROR: "#e64553", logging.CRITICAL: "#ff0000"}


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
        self.pw_edit: Optional[QtWidgets.QLineEdit] = None
        env_pw = os.environ.get(safety.ENV_PASSWORD)
        if needs_password and not env_pw:
            self.pw_edit = QtWidgets.QLineEdit()
            self.pw_edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
            self.pw_edit.setPlaceholderText("0 ... 9999 (not stored)")
            form.addRow("Unit password:", self.pw_edit)
        elif needs_password:
            form.addRow("Unit password:", QtWidgets.QLabel("from {0}".format(safety.ENV_PASSWORD)))
        layout.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox()
        self.ok_button = buttons.addButton("Execute", QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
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
            env = os.environ.get(safety.ENV_PASSWORD)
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
        help_menu = bar.addMenu("&Help")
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
        self.base_combo.addItems(["1 (manual default)", "0"])
        form.addRow("Element base:", self.base_combo)
        self.bytes_spin = QtWidgets.QSpinBox()
        self.bytes_spin.setRange(8, 236)
        self.bytes_spin.setValue(120)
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
        layout.addWidget(self.log_table)
        return tab

    def _build_diag_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        self.diag_text = QtWidgets.QPlainTextEdit()
        self.diag_text.setReadOnly(True)
        layout.addWidget(self.diag_text)
        return tab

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

    # -------------------------------------------------------------------------
    # %%% Client and background execution
    # -------------------------------------------------------------------------
    def current_ip(self) -> str:
        """IP from the combo (site entries carry the IP as item data)."""
        text = self.ip_combo.currentText().strip()
        return text.split()[0] if text else ""

    def client(self) -> MeterAdminClient:
        """Client for the current settings (re-created when they change)."""
        key = (self.current_ip(), self.port_spin.value(), 1 if self.base_combo.currentIndex() == 0 else 0,
               self.bytes_spin.value(), self.timeout_spin.value())
        if self._client is None or key != self._client_key:
            if self._client is not None:
                self._client.close()
            self._client = MeterAdminClient(key[0], key[1], element_base=key[2], max_bytes=key[3], timeout=key[4])
            self._client_key = key
        return self._client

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
                item.setData(QtCore.Qt.ItemDataRole.UserRole, fld.key)
                self.table_widget.setItem(r, c, item)
        # Column sizing: Name stretches, "New value" always visible with room to type.
        header = self.table_widget.horizontalHeader()
        mode = QtWidgets.QHeaderView.ResizeMode
        for col in (0, 2, 3, 4):
            header.setSectionResizeMode(col, mode.ResizeToContents)
        header.setSectionResizeMode(1, mode.Stretch)
        header.setSectionResizeMode(5, mode.Fixed)
        self.table_widget.setColumnWidth(5, 150)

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
            bases = compare.detect_element_base(client)
            for base in ("1", "0"):
                lines.append("  element_base {0}: {1}/3  {2}".format(
                    base, bases[base]["score"], "; ".join(bases[base]["notes"])))
            best = bases["best"] if bases["best"] is not None else "UNCLEAR - do not write"
            lines.append("  -> element base: {0}".format(best))
            if bases["best"] is not None:
                client.element_base = bases["best"]
                diag = client.read_table("N30").values
                for key in ("bulletin_number", "master_module_frn", "options_bit_field", "smart_communication_card_type",
                            "smart_communication_card_frn", "device_id", "block_write_error_block_size_id",
                            "block_write_error_parameter_number"):
                    lines.append("  {0:<38} {1}".format(diag[key].field.name, diag[key].text))
            safety.audit("probe", ip=client.ip, element_base=bases["best"])
            return "\n".join(lines)

        def done(text: str) -> None:
            self.diag_text.setPlainText(text)
            self.tabs.setCurrentIndex(3)
            if "element base: 0" in text:
                self.base_combo.setCurrentIndex(1)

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
