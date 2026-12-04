#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""CSPv4 ("AB Ethernet", TCP 2222) transport for PCCC frames.

===============================================================================
 Title          : AB Meter Reader - CSPv4 transport with READ-ONLY frame guard
 Filename       : ab_meter_reader/ro_transport.py
 Version        : 0.0.1 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-04
 Modified       : 2026-12-04
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : ab_admin.pccc
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against tests/ab_csp_emulator.py,
                  NOT YET against a real 1403-NENET card (run the probe first)
===============================================================================

DESCRIPTION
-----------
The 1403-NENET card talks to PLC-5/E and SLC 5/05 processors and to RSLinx's
"Ethernet devices" driver [1].  Those use CSPv4 ("Client Server Protocol",
called "AB Ethernet" / "AB/TCP" by third parties) on TCP port 2222 [2][3][4].
Rockwell never published CSPv4; the layout below follows the reverse-
engineered, hardware-validated description in [5]:

    [ CSPv4 header - 28 bytes ][ LSAP - 4 bytes (local form) ][ PCCC frame ]

    header (BIG ENDIAN):
      0  mode         1 B   0x01 request, 0x02 response
      1  submode      1 B   0x01 connection (register), 0x07 PCCC
      2  data_length  2 B   bytes after the header (LSAP + PCCC)
      4  conn_id      4 B   assigned by the device on register, echoed after
      8  status       4 B   0 = OK
     12  context     16 B   opaque; register needs 00 04 00 05 in bytes 12-15
    LSAP (local form):
      dst (1 B) control (1 B) src (1 B) form (1 B, 0x00 = local)

Session: open TCP, send a bare 28-byte "register" header (submode 0x01,
context prefix 00 04 00 05), read the 28-byte reply, keep its conn_id, then
exchange PCCC-submode frames.  One request is outstanding at a time (the
card is a small 10 Mbit/s co-processor); replies are matched by the PCCC TNS.

SAFETY / BEHAVIOUR
------------------
* Timeouts follow Rockwell's recommendation for this card: connect 15 s,
  reply 10 s ([1] App. C "Recommended PLC/SLC Ethernet channel settings").
* ``min_interval_s`` spaces requests (default 0.1 s, as recommended for the
  Powermonitor 3000 [4]) so the admin module never floods the card that the
  web-page monitor is also polling.
* One automatic reconnect on a broken socket; never retried silently for a
  write (client.py decides).

REFERENCES
----------
[1] Rockwell Automation, "Bulletin 1403 Ethernet Communications Card
    Installation Instructions," Pub. 1403-IN005A-EN-P, ch. 1, App. C.
[2] L. A. Linse, "Cellular to Allen-Bradley SLC5/05 on TCP 2222," Industrial
    Protocols over IP, Apr. 2007.
    http://iatip.blogspot.com/2007/04/cellular-to-allen-bradley-slc505-on-tcp.html
[3] Industrial Control Communications, Inc., "EtherNet/IP Client Driver
    Manual," Oct. 2014, sec. 1.1 (CSP = PCCC = "AB Ethernet").
    https://www.iccdesigns.com/products/millennium/documents/EtherNet%20IP%20Client.pdf
[4] Rockwell Automation, "Bulletin 1404 Powermonitor 3000 User Manual,"
    Pub. 1404-UM001F-EN-P, Nov. 2009, "Ethernet Communication Option"
    (CSP port 2222, CIP 44818, HTML 80; 100 ms between messages).
    https://literature.rockwellautomation.com/idc/groups/literature/documents/um/1404-um001_-en-p.pdf
[5] K. Kumajaya, "PCCCComm - CSPTransport.cs," GPL-3.0, 2026 (validated
    against RSLinx and a PLC-5/40E).  https://github.com/kumajaya/PCCCComm

REVISION HISTORY
----------------
0.0.1  2026-12-04  Derived from ab_admin/transport_csp.py 0.0.2; transact() refuses every
                   frame that is not a typed read (0x0F/0xA2), echo or diagnostic status.
===============================================================================
"""


# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import logging
import socket
import struct
import threading
import time
from typing import Dict, Iterable, List, Optional

from . import ro_pccc as pccc

__version__ = "0.0.1"

logger = logging.getLogger("ABAdmin.csp")

# %% ===========================================================================
#    CONSTANTS
# =============================================================================
DEFAULT_PORT = 2222
#: Rockwell's recommended timeouts for this card ([1] App. C).
DEFAULT_CONNECT_TIMEOUT_S = 15.0
DEFAULT_REPLY_TIMEOUT_S = 10.0

HEADER_LEN = 28
LSAP_LEN = 4
MODE_REQUEST = 0x01
MODE_RESPONSE = 0x02
SUBMODE_CONNECTION = 0x01
SUBMODE_PCCC = 0x07
LSAP_FORM_LOCAL = 0x00
#: Context prefix the register frame must carry (see [5]; all-zero is ignored
#: by real PLC-5 hardware).
REGISTER_CONTEXT = b"\x00\x04\x00\x05"

_HEADER = struct.Struct(">BBHII16s")   # mode, submode, length, conn_id, status, context


# %% ===========================================================================
#    EXCEPTIONS
# =============================================================================

# %% ===========================================================================
#    READ-ONLY FRAME GUARD
# =============================================================================
#: The only (CMD, FNC) pairs this package may send: SLC typed logical read with
#: three address fields, echo, diagnostic status.  Everything else - above all
#: the typed writes 0x0F/0xAA, 0x0F/0xAB, 0x0F/0x67 and 0x0F/0xAF - is refused
#: BEFORE a byte reaches the socket.
ALLOWED_FRAMES = frozenset({(0x0F, 0xA2), (0x06, 0x00), (0x06, 0x03)})


class ReadOnlyViolation(RuntimeError):
    """Raised when anything but a read / echo / diagnostic frame is about to be sent."""


def check_read_only(pccc_frame: bytes) -> None:
    """Raise ReadOnlyViolation unless ``pccc_frame`` is an allowed read-only request."""
    if len(pccc_frame) < 5 or (pccc_frame[0], pccc_frame[4]) not in ALLOWED_FRAMES:
        head = tuple(pccc_frame[:5]) if pccc_frame else ()
        raise ReadOnlyViolation("ab_meter_reader is read-only: frame CMD/FNC {0} refused".format(
            (head[0], head[4]) if len(head) == 5 else head))


class CspError(Exception):
    """Transport-level failure: connect, register, framing or timeout."""


# %% ===========================================================================
#    HELPERS
# =============================================================================
def build_header(mode: int, submode: int, data_length: int, conn_id: int, status: int = 0,
                 context: bytes = b"") -> bytes:
    """Pack one 28-byte CSPv4 header (big endian)."""
    return _HEADER.pack(mode, submode, data_length, conn_id, status, context.ljust(16, b"\x00")[:16])


def parse_header(raw: bytes) -> Dict[str, object]:
    """Unpack one 28-byte CSPv4 header into a dict."""
    mode, submode, length, conn_id, status, context = _HEADER.unpack(raw)
    return {"mode": mode, "submode": submode, "length": length, "conn_id": conn_id,
            "status": status, "context": context}


def _recv_exact(sock: socket.socket, count: int) -> bytes:
    """Read exactly ``count`` bytes or raise CspError (peer closed / timeout)."""
    chunks: List[bytes] = []
    remaining = count
    while remaining:
        try:
            chunk = sock.recv(remaining)
        except socket.timeout as exc:
            raise CspError("timed out waiting for the device reply") from exc
        if not chunk:
            raise CspError("connection closed by the device")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def probe_ports(host: str, ports: Iterable[int] = (2222, 44818, 80), timeout: float = 3.0
                ) -> Dict[int, Optional[str]]:
    """TCP connect test: {port: None if open, else the error text}.

    Read-only: only opens and closes a TCP connection, sends nothing.
    """
    result: Dict[int, Optional[str]] = {}
    for port in ports:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                result[port] = None
        except OSError as exc:
            result[port] = "{0}: {1}".format(type(exc).__name__, exc)
    return result


# %% ===========================================================================
#    TRANSPORT
# =============================================================================
class CspTransport:
    """One CSPv4 session to one device; thread-safe, one request at a time.

    Parameters
    ----------
    host : str
        Device IP address.
    port : int
        TCP port, default 2222.
    connect_timeout, reply_timeout : float
        Seconds (Rockwell recommends 15 / 10 for this card).
    lsap_control : int
        LSAP "control" byte.  RSLinx sends 0x05 [5]; the meaning is not
        documented.  The probe tries 0x05 first, then 0x00.
    dst, src : int
        LSAP station addresses (the card is a single station; 0 by default).
    min_interval_s : float
        Minimum spacing between requests (seconds).

    Use as a context manager::

        with CspTransport("10.16.130.50") as link:
            reply_frame = link.transact(pccc.build_echo(link.next_tns()))
    """

    def __init__(self, host: str, port: int = DEFAULT_PORT,
                 connect_timeout: float = DEFAULT_CONNECT_TIMEOUT_S,
                 reply_timeout: float = DEFAULT_REPLY_TIMEOUT_S,
                 lsap_control: int = 0x05, dst: int = 0, src: int = 0,
                 min_interval_s: float = 0.1) -> None:
        self.host = host
        self.port = int(port)
        self.connect_timeout = float(connect_timeout)
        self.reply_timeout = float(reply_timeout)
        self.lsap_control = int(lsap_control) & 0xFF
        self.dst = int(dst) & 0xFF
        self.src = int(src) & 0xFF
        self.min_interval_s = float(min_interval_s)
        self._sock: Optional[socket.socket] = None
        self._conn_id = 0
        self._tns = int(time.time()) & 0xFFFF        # start somewhere non-zero
        self._lock = threading.RLock()
        self._last_request = 0.0
        #: Count of request/reply exchanges (diagnostics).
        self.transactions = 0

    # -------------------------------------------------------------------------
    # %%% Session handling
    # -------------------------------------------------------------------------
    @property
    def connected(self) -> bool:
        """True while a registered session is open."""
        return self._sock is not None

    @property
    def conn_id(self) -> int:
        """Connection id assigned by the device at register time."""
        return self._conn_id

    def connect(self) -> int:
        """Open TCP and register the CSPv4 session; returns the connection id."""
        with self._lock:
            self.close()
            logger.debug("CSP connect %s:%d", self.host, self.port)
            try:
                sock = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
            except OSError as exc:
                raise CspError("cannot connect to {0}:{1} - {2}".format(self.host, self.port, exc)) from exc
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(self.reply_timeout)
            try:
                sock.sendall(build_header(MODE_REQUEST, SUBMODE_CONNECTION, 0, 0, 0, REGISTER_CONTEXT))
                head = parse_header(_recv_exact(sock, HEADER_LEN))
                if int(head["length"]):
                    _recv_exact(sock, int(head["length"]))      # discard any body
            except Exception:
                sock.close()
                raise
            if head["mode"] != MODE_RESPONSE or head["submode"] != SUBMODE_CONNECTION:
                sock.close()
                raise CspError("register: unexpected reply mode/submode {0}/{1}".format(
                    head["mode"], head["submode"]))
            if head["status"]:
                sock.close()
                raise CspError("register refused, status 0x{0:08X}".format(int(head["status"])))
            if not head["conn_id"]:
                sock.close()
                raise CspError("register: device returned connection id 0")
            self._sock = sock
            self._conn_id = int(head["conn_id"])
            logger.info("CSP session to %s:%d registered (conn id 0x%08X)", self.host, self.port, self._conn_id)
            return self._conn_id

    def close(self) -> None:
        """Close the socket (CSPv4 has no unregister message)."""
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.close()
                finally:
                    self._sock = None
                    self._conn_id = 0

    def __enter__(self) -> "CspTransport":
        self.connect()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -------------------------------------------------------------------------
    # %%% Requests
    # -------------------------------------------------------------------------
    def next_tns(self) -> int:
        """Next PCCC transaction number (1 ... 65535, wraps, never 0)."""
        with self._lock:
            self._tns = (self._tns % 0xFFFF) + 1
            return self._tns

    def _pace(self) -> None:
        """Sleep so consecutive requests are at least min_interval_s apart."""
        wait = self._last_request + self.min_interval_s - time.monotonic()
        if wait > 0:
            time.sleep(wait)

    def _exchange(self, pccc_frame: bytes) -> bytes:
        """Send one PCCC frame and return the PCCC reply frame (no retry)."""
        if self._sock is None:
            self.connect()
        assert self._sock is not None
        self._pace()
        lsap = bytes((self.dst, self.lsap_control, self.src, LSAP_FORM_LOCAL))
        packet = build_header(MODE_REQUEST, SUBMODE_PCCC, LSAP_LEN + len(pccc_frame), self._conn_id) + lsap + pccc_frame
        self._sock.sendall(packet)
        self._last_request = time.monotonic()
        want_tns = struct.unpack_from("<H", pccc_frame, 2)[0]
        deadline = time.monotonic() + self.reply_timeout
        while True:
            if time.monotonic() > deadline:
                raise CspError("no reply with TNS {0} within {1:.1f} s".format(want_tns, self.reply_timeout))
            head = parse_header(_recv_exact(self._sock, HEADER_LEN))
            body = _recv_exact(self._sock, int(head["length"])) if int(head["length"]) else b""
            if head["mode"] != MODE_RESPONSE or head["submode"] != SUBMODE_PCCC:
                logger.debug("CSP: ignoring frame mode %s submode %s", head["mode"], head["submode"])
                continue
            if head["status"]:
                raise CspError("device reported CSP status 0x{0:08X}".format(int(head["status"])))
            if len(body) < LSAP_LEN + 4:
                raise CspError("CSP reply too short ({0} bytes)".format(len(body)))
            if body[3] != LSAP_FORM_LOCAL:
                raise CspError("routed LSAP form 0x{0:02X} not supported".format(body[3]))
            frame = body[LSAP_LEN:]
            tns = struct.unpack_from("<H", frame, 2)[0]
            if tns != want_tns:
                logger.warning("CSP: discarding reply with TNS %d (waiting for %d)", tns, want_tns)
                continue
            self.transactions += 1
            return frame

    def transact(self, pccc_frame: bytes, retry: bool = True) -> bytes:
        """Send a PCCC request, return the raw PCCC reply frame.

        Parameters
        ----------
        pccc_frame : bytes
            Request built with :mod:`ab_admin.pccc` (TNS from :meth:`next_tns`).
        retry : bool
            Reconnect once and resend on a transport failure.  client.py
            passes ``retry=False`` for writes so a write is never sent twice
            behind the operator's back.
        """
        check_read_only(pccc_frame)                     # READ-ONLY guard: before any I/O
        with self._lock:
            try:
                return self._exchange(pccc_frame)
            except (CspError, OSError) as exc:
                self.close()
                if not retry:
                    raise CspError(str(exc)) from exc
                logger.warning("CSP %s: %s - reconnecting once", self.host, exc)
                return self._exchange(pccc_frame)

    def request(self, build, *args: object, retry: bool = True, **kwargs: object) -> pccc.PcccReply:
        """Build a request with a fresh TNS, send it, parse and check the reply.

        ``build`` is one of the ``pccc.build_*`` functions; its first argument
        (the TNS) is supplied here.  Raises :class:`pccc.PcccError` on a
        non-zero STS.
        """
        frame = build(self.next_tns(), *args, **kwargs)
        return pccc.parse_reply(self.transact(frame, retry=retry)).raise_for_status()


# %% ===========================================================================
#    SELF TEST (Spyder: run this cell; needs no network)
# =============================================================================
if __name__ == "__main__":
    raw = build_header(MODE_REQUEST, SUBMODE_CONNECTION, 0, 0, 0, REGISTER_CONTEXT)
    assert len(raw) == HEADER_LEN and parse_header(raw)["context"][:4] == REGISTER_CONTEXT
    print("transport_csp.py", __version__, "header self-test OK")
    print("closed-port probe of 127.0.0.1:", probe_ports("127.0.0.1", (2222,), 0.5))
