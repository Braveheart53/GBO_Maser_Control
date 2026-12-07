#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Safety layer of the admin module: tiers, password, backups, audit, locks.

===============================================================================
 Title          : AB Power Meter Admin - write safety
 Filename       : ab_admin/safety.py
 Version        : 0.4.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-07
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : ab_admin.schema_pm2
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - unit tested offline
===============================================================================

DESCRIPTION
-----------
Every change to a meter goes through the same sequence (client.execute):

  1. PLAN      a WritePlan lists every changed field (old -> new), the
               resulting tier and warnings - nothing is sent yet (dry run).
  2. POLICY    SafetyPolicy.check(tier): the session must have been opened
               with a high enough tier; tier 3 additionally needs the
               environment variable AB_ADMIN_ALLOW_CRITICAL=1.
  3. CONFIRM   the front end makes the operator type the meter's IP address.
  4. LOCK      one writer per meter (lock file, also across processes).
  5. BACKUP    the table as read just before the write -> JSON file.
  6. WRITE     one block write, never retried automatically.
  7. VERIFY    N30 "Block Write Error Status" (0 = OK) and a read-back diff.
  8. AUDIT     one JSON line per attempt (who, when, what, result).

PASSWORD
--------
The meter's unit password (0 ... 9999) is needed for writes to N11, N12, N13
and N31.  It is taken from the environment variable AB_ADMIN_PASSWORD or
asked for interactively, is held only in a local variable while the write
is built, and is NEVER logged, written to a backup or to the audit log, and
never accepted on the command line (it would show in the process list and
the shell history).

FILES
-----
State folder (default ~/.ab_admin, override with AB_ADMIN_HOME):
    backups/<ip>_<table>_<UTC stamp>.json   one per write
    audit.jsonl                             append-only audit log
    locks/<ip>.lock                         writer lock (removed after use)

REVISION HISTORY
----------------
0.0.1  2026-12-03  First internal draft.
0.0.2  2026-12-03  Verified on Python 3.7.12 (header only; code unchanged).
0.4.0  2026-12-07  Per-meter passwords: PasswordBook, get_passwords(), resolve_password();
                   variables AB_ADMIN_PASSWORD_<ip with underscores>.
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import contextlib
import datetime
import getpass
import json
import os
import socket
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence

from .schema_pm2 import TIER_NAMES

__version__ = "0.4.0"

#: Environment variable that must be "1" before tier-3 (critical) writes.
ENV_ALLOW_CRITICAL = "AB_ADMIN_ALLOW_CRITICAL"
#: Environment variable holding the unit password (optional).
ENV_PASSWORD = "AB_ADMIN_PASSWORD"
#: Environment variable overriding the state folder.
ENV_HOME = "AB_ADMIN_HOME"
#: A lock file older than this is considered stale (crashed writer).
LOCK_STALE_S = 600.0


# %% ===========================================================================
#    EXCEPTIONS
# =============================================================================
class SafetyError(Exception):
    """A write was refused by the safety policy (nothing was sent)."""


# %% ===========================================================================
#    STATE FOLDER
# =============================================================================
def state_dir() -> str:
    """Folder for backups, audit log and locks (created on demand)."""
    base = os.environ.get(ENV_HOME) or os.path.join(os.path.expanduser("~"), ".ab_admin")
    for sub in ("backups", "locks"):
        os.makedirs(os.path.join(base, sub), exist_ok=True)
    return base


def _utc_stamp() -> str:
    """Compact UTC time stamp for file names (YYYYMMDDTHHMMSSZ)."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def utc_iso() -> str:
    """UTC time as ISO 8601 with Z."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


# %% ===========================================================================
#    POLICY
# =============================================================================
@dataclass
class SafetyPolicy:
    """Highest tier this session may write.

    Attributes
    ----------
    allowed_tier : int
        0 = read only (default), 1 = operational, 2 = configuration,
        3 = critical (also needs AB_ADMIN_ALLOW_CRITICAL=1).
    """

    allowed_tier: int = 0

    def critical_enabled(self) -> bool:
        """True when tier 3 is unlocked by the environment."""
        return os.environ.get(ENV_ALLOW_CRITICAL, "") == "1"

    def effective_tier(self) -> int:
        """allowed_tier, capped at 2 unless critical writes are enabled."""
        return self.allowed_tier if self.allowed_tier < 3 or self.critical_enabled() else 2

    def check(self, tier: int) -> None:
        """Raise SafetyError unless a write of ``tier`` is allowed."""
        if tier <= 0:
            raise SafetyError("nothing to write (plan has no writable change)")
        if tier == 3 and not self.critical_enabled():
            raise SafetyError("{0} writes are locked: set {1}=1 in the environment AND open the session "
                              "with tier 3".format(TIER_NAMES[3], ENV_ALLOW_CRITICAL))
        if tier > self.allowed_tier:
            raise SafetyError("this write needs {0}; the session allows {1}".format(
                TIER_NAMES[tier], TIER_NAMES[self.allowed_tier]))


# %% ===========================================================================
#    PASSWORD (never stored, never logged)
# =============================================================================
def validate_password(value: Any) -> int:
    """Return the password as int 0 ... 9999 or raise SafetyError."""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise SafetyError("the unit password is a number 0 ... 9999") from None
    if not 0 <= number <= 9999:
        raise SafetyError("the unit password is a number 0 ... 9999")
    return number


def get_password(prompt: Optional[Callable[[], Optional[str]]] = None) -> int:
    """Unit password from AB_ADMIN_PASSWORD, else from ``prompt`` (or getpass).

    ``prompt`` lets the GUI supply a masked dialog; it returns None if the
    operator cancels (-> SafetyError).
    """
    env = os.environ.get(ENV_PASSWORD)
    if env is not None and env != "":
        return validate_password(env)
    if prompt is None:
        text = getpass.getpass("Unit password (0 ... 9999, not echoed): ")
    else:
        text = prompt()
    if text is None:
        raise SafetyError("write cancelled (no password)")
    return validate_password(text)


# 0.4.0: different password per meter (option; default = one password for all).
#: Per-meter environment variable: AB_ADMIN_PASSWORD_10_16_130_51 (dots -> underscores).
def env_password_name(ip: str) -> str:
    """Name of the per-meter password variable of ``ip``."""
    return ENV_PASSWORD + "_" + str(ip).strip().replace(".", "_").replace(":", "_")


class PasswordBook(dict):
    """{ip: password} with an optional default for meters not listed.

    Passed wherever a single password used to go; ``MeterAdminClient.execute``
    picks the entry of its own meter.  Never written to disk or logs (the
    repr hides the values).
    """

    def __init__(self, entries: Optional[Dict[str, int]] = None, default: Optional[int] = None) -> None:
        super().__init__({k: validate_password(v) for k, v in (entries or {}).items()})
        self.default = None if default is None else validate_password(default)

    def for_ip(self, ip: str) -> Optional[int]:
        """Password of ``ip`` (its own entry, else the default, else None)."""
        return self.get(ip, self.default)

    def __repr__(self) -> str:                               # never show the values
        return "PasswordBook({0} meters{1})".format(len(self), ", default" if self.default is not None else "")

    __str__ = __repr__


def resolve_password(password: Any, ip: str) -> Optional[int]:
    """int / PasswordBook / {ip: pw} / None -> the password of one meter."""
    if password is None:
        return None
    if isinstance(password, PasswordBook):
        return password.for_ip(ip)
    if isinstance(password, dict):
        return password.get(ip, password.get("*"))
    return password


def get_passwords(ips: Sequence[str], per_meter: bool = False,
                  prompt: Optional[Callable[[str], Optional[str]]] = None) -> Any:
    """One password for all meters (default) or one per meter.

    per_meter False -> int (get_password: AB_ADMIN_PASSWORD or one prompt).
    per_meter True  -> PasswordBook: for every IP the variable
    AB_ADMIN_PASSWORD_<ip with underscores>, else a prompt naming the meter
    (``prompt(ip)`` in the GUI, getpass on the console).
    """
    if not per_meter:
        return get_password(None if prompt is None else (lambda: prompt("all meters")))
    book = PasswordBook()
    for ip in ips:
        env = os.environ.get(env_password_name(ip))
        if env:
            book[ip] = validate_password(env)
            continue
        text = getpass.getpass("Unit password of {0} (0 ... 9999, not echoed): ".format(ip)) \
            if prompt is None else prompt(ip)
        if text is None:
            raise SafetyError("write cancelled (no password for {0})".format(ip))
        book[ip] = validate_password(text)
    return book


# %% ===========================================================================
#    PLAN / RESULT OBJECTS
# =============================================================================
@dataclass
class Change:
    """One field change of a plan (values in engineering units)."""

    key: str
    name: str
    param: str
    old: Any
    new: Any
    old_words: List[Any]
    new_words: List[Any]
    tier: int


@dataclass
class WritePlan:
    """A complete, not-yet-sent write (dry run).

    ``words_after`` holds the full block to write EXCEPT the password, which
    client.execute inserts at ``password_element`` at the last moment.
    """

    ip: str
    table_key: str
    description: str
    changes: List[Change]
    words_before: List[Any]
    words_after: List[Any]
    tier: int
    password_element: Optional[int]
    is_command: bool = False
    warnings: List[str] = field(default_factory=list)
    created_utc: str = field(default_factory=utc_iso)

    def summary(self) -> str:
        """Plain-text summary (also shown in the GUI confirmation dialog)."""
        lines = ["Meter {0}  table {1}  -  {2}".format(self.ip, self.table_key, self.description),
                 "Required tier: {0}".format(TIER_NAMES.get(self.tier, self.tier))]
        for ch in self.changes:
            if self.is_command:             # command blocks start from zeros: "old" means nothing
                lines.append("  {0:<6} {1:<42} = {2!s:<24} [{3}]".format(
                    ch.param, ch.name[:42], ch.new, TIER_NAMES.get(ch.tier, ch.tier)))
            else:
                lines.append("  {0:<6} {1:<42} {2!s:>16} -> {3!s:<16} [{4}]".format(
                    ch.param, ch.name[:42], ch.old, ch.new, TIER_NAMES.get(ch.tier, ch.tier)))
        for text in self.warnings:
            lines.append("  " + text)
        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        """JSON-safe dict (contains no password)."""
        return asdict(self)


@dataclass
class WriteResult:
    """Outcome of client.execute."""

    ok: bool
    message: str
    write_status: Optional[List[int]] = None        # N30 elements 36, 37 after the write
    verified: Optional[bool] = None                 # read-back matches (RW tables)
    mismatches: List[str] = field(default_factory=list)
    backup_path: Optional[str] = None


# %% ===========================================================================
#    BACKUP AND AUDIT
# =============================================================================
def write_backup(ip: str, table_key: str, words: List[Any], decoded: Dict[str, Any]) -> str:
    """Save the table as read before a write; returns the file path.

    The password element reads as -1 on the meter, so a backup never contains
    the password.
    """
    path = os.path.join(state_dir(), "backups", "{0}_{1}_{2}.json".format(
        ip.replace(":", "_"), table_key, _utc_stamp()))
    payload = {"ip": ip, "table": table_key, "saved_utc": utc_iso(), "words": words, "decoded": decoded,
               "tool": "ab_admin " + __version__}
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, default=str)
    return path


def read_backup(path: str) -> Dict[str, Any]:
    """Load a backup written by :func:`write_backup`."""
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    for key in ("ip", "table", "words"):
        if key not in data:
            raise ValueError("not an ab_admin backup file (missing '{0}')".format(key))
    return data


def _scrub(obj: Any) -> Any:
    """Remove anything that looks like a password from an audit record."""
    if isinstance(obj, dict):
        return {k: ("***" if "password" in str(k).lower() else _scrub(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub(v) for v in obj]
    return obj


def audit(event: str, **details: Any) -> str:
    """Append one JSON line to audit.jsonl; returns the log path.

    Every record carries UTC time, OS user, host name and the event name.
    Password-like keys are replaced by '***' before writing.
    """
    path = os.path.join(state_dir(), "audit.jsonl")
    record = {"utc": utc_iso(), "user": getpass.getuser(), "host": socket.gethostname(), "event": event}
    record.update(_scrub(details))
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, default=str) + "\n")
    return path


def read_audit(limit: int = 200) -> List[Dict[str, Any]]:
    """Last ``limit`` audit records (newest last)."""
    path = os.path.join(state_dir(), "audit.jsonl")
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as handle:
        lines = handle.readlines()[-limit:]
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


# %% ===========================================================================
#    WRITER LOCK (one writer per meter, across processes)
# =============================================================================
@contextlib.contextmanager
def meter_lock(ip: str) -> Iterator[str]:
    """Exclusive lock file per meter; raises SafetyError if another writer holds it.

    A lock older than LOCK_STALE_S (crashed writer) is taken over.
    """
    path = os.path.join(state_dir(), "locks", "{0}.lock".format(ip.replace(":", "_")))
    try:
        if os.path.exists(path) and time.time() - os.path.getmtime(path) > LOCK_STALE_S:
            os.remove(path)
        handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SafetyError("another write to {0} is in progress (lock {1})".format(ip, path)) from None
    try:
        os.write(handle, "{0} pid {1}\n".format(utc_iso(), os.getpid()).encode())
        os.close(handle)
        yield path
    finally:
        with contextlib.suppress(OSError):
            os.remove(path)


# %% ===========================================================================
#    SELF TEST (Spyder: run this cell; writes only into a temporary folder)
# =============================================================================
if __name__ == "__main__":
    import tempfile
    os.environ[ENV_HOME] = tempfile.mkdtemp(prefix="ab_admin_selftest_")
    policy = SafetyPolicy(allowed_tier=2)
    policy.check(1)
    try:
        policy.check(3)
    except SafetyError as exc:
        print("refused as expected:", exc)
    with meter_lock("10.0.0.1"):
        try:
            with meter_lock("10.0.0.1"):
                pass
        except SafetyError as exc:
            print("second writer refused:", exc)
    audit("selftest", ip="10.0.0.1", password=1234)
    assert read_audit()[-1]["password"] == "***"
    print("safety.py", __version__, "self-test OK in", os.environ[ENV_HOME])
