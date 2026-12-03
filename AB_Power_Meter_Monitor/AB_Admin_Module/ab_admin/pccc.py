#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""PCCC message encoding / decoding for the Powermonitor II admin module.

===============================================================================
 Title          : AB Power Meter Admin - PCCC command layer
 Filename       : ab_admin/pccc.py
 Version        : 0.0.2 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-03
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : nothing beyond the standard library
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against tests/ab_csp_emulator.py,
                  NOT YET against a real 1403-NENET card
===============================================================================

DESCRIPTION
-----------
PCCC ("Programmable Controller Communication Commands") is the Allen-Bradley
command set carried by DF1 (serial), by CSPv4 (TCP port 2222, see
transport_csp.py) and, encapsulated, by EtherNet/IP.  The 1403-NENET Ethernet
card of the Powermonitor II "emulates an SLC 500" [1], so it answers the SLC
data-table commands:

    SLC protected typed logical READ  with 3 address fields   CMD 0x0F  FNC 0xA2
    SLC protected typed logical WRITE with 3 address fields   CMD 0x0F  FNC 0xAA

plus the generic diagnostic status request (CMD 0x06, FNC 0x03) used by the
probe to identify the device.  Frame layout (DF1 "application layer") [2][3]:

    request : CMD STS TNS_lo TNS_hi FNC DATA...
    reply   : CMD|0x40 STS TNS_lo TNS_hi [EXT_STS if STS == 0xF0] DATA...

SLC read request data   : [byte size][file no][file type][element][sub-element]
SLC write request data  : [byte size][file no][file type][element][sub-element][data]
(file no / element / sub-element are 1 byte, or 0xFF + 2 bytes little endian
when >= 255.)  All multi-byte DATA are LITTLE ENDIAN: 16-bit integers for N
files, IEEE-754 single precision (low word first) for F files [3].

Nothing in this module touches the network; it only builds and parses bytes,
so it is fully unit-tested offline.

REFERENCES
----------
[1] Rockwell Automation, "Bulletin 1403 Ethernet Communications Card
    Installation Instructions," Pub. 1403-IN005A-EN-P, ch. 1 and App. B.
[2] Rockwell Automation, "DF1 Protocol and Command Set Reference Manual,"
    Pub. 1770-6.5.16, Oct. 1996, ch. 6-7.  [Online]. Available:
    https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/1770-rm516_-en-p.pdf
[3] Rockwell Automation, "Logix 5000 Controllers Data Access," Pub.
    1756-PM020, "SLC Communication Commands" (FNC A1/A2/A9/AA formats).
    https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm020_-en-p.pdf
[4] K. Kumajaya, "PCCCComm - PCCC Communication Library for .NET," GPL-3.0,
    2026 (status-code table cross-check).  https://github.com/kumajaya/PCCCComm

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

import struct
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

__version__ = "0.0.2"

# %% ===========================================================================
#    CONSTANTS
# =============================================================================
#: Command byte of PLC-5 / SLC typed commands (request); reply = CMD | 0x40.
CMD_TYPED = 0x0F
#: Command byte of the diagnostic commands (diagnostic status, echo).
CMD_DIAGNOSTIC = 0x06
#: Bit set by the responder in the reply's CMD byte.
REPLY_BIT = 0x40

#: Function code: SLC protected typed logical read, 3 address fields.
FNC_SLC_READ3 = 0xA2
#: Function code: SLC protected typed logical write, 3 address fields.
FNC_SLC_WRITE3 = 0xAA
#: Function code: diagnostic status (CMD 0x06).
FNC_DIAG_STATUS = 0x03
#: Function code: echo / diagnostic loop-back (CMD 0x06).
FNC_ECHO = 0x00

#: SLC file-type codes used by the Powermonitor II tables [2] ch. 7.
FILE_TYPE: Dict[str, int] = {"B": 0x85, "N": 0x89, "F": 0x8A}
#: Bytes per element for the file types above.
ELEMENT_BYTES: Dict[str, int] = {"B": 2, "N": 2, "F": 4}

#: STS value meaning "extended status byte follows".
STS_EXTENDED = 0xF0

#: Largest data block in one SLC typed read / write reply (bytes) [2][4].
#: The 1403-NENET may support less; client.py uses a smaller default.
MAX_DATA_BYTES = 236

# %% ===========================================================================
#    STATUS CODES ([2] ch. 6 "STS and EXT STS"; cross-checked with [4])
# =============================================================================
#: Local (link-layer) and remote STS codes.  The low nibble = local error,
#: the high nibble = remote error.
STS_TEXT: Dict[int, str] = {
    0x00: "Success",
    0x01: "Destination node is out of buffer space",
    0x02: "Cannot guarantee delivery (link layer)",
    0x03: "Duplicate token holder detected",
    0x04: "Local port is disconnected",
    0x05: "Application layer timed out waiting for a response",
    0x06: "Duplicate node detected",
    0x07: "Station is offline",
    0x08: "Hardware fault",
    0x10: "Illegal command or format (address may not exist / file too short)",
    0x20: "Host has a problem and will not communicate",
    0x30: "Remote node host is missing, disconnected or shut down",
    0x40: "Host could not complete the function due to a hardware fault",
    0x50: "Addressing problem or memory-protect rungs",
    0x60: "Function not allowed due to command protection selection",
    0x70: "Processor is in Program mode",
    0x80: "Compatibility-mode file missing or communication-zone problem",
    0x90: "Remote node cannot buffer the command",
    0xA0: "Wait ACK (1775-KA buffer full)",
    0xB0: "Remote node problem due to download",
    0xC0: "Wait ACK (1775-KA buffer full)",
    0xF0: "Error code in the EXT STS byte",
}

#: Extended status codes (valid when STS == 0xF0).
EXT_STS_TEXT: Dict[int, str] = {
    0x01: "A field has an illegal value",
    0x02: "Fewer levels specified in the address than the minimum",
    0x03: "More levels specified in the address than the system supports",
    0x04: "Symbol not found",
    0x05: "Symbol is of improper format",
    0x06: "Address does not point to something usable",
    0x07: "File is wrong size",
    0x08: "Cannot complete request, situation has changed since the start",
    0x09: "Data or file is too large",
    0x0A: "Transaction size plus word address is too large",
    0x0B: "Access denied, improper privilege",
    0x0C: "Condition cannot be generated - resource is not available",
    0x0D: "Condition already exists - resource is already available",
    0x0E: "Command cannot be executed",
    0x0F: "Histogram overflow",
    0x10: "No access",
    0x11: "Illegal data type",
    0x12: "Invalid parameter or invalid data",
    0x13: "Address reference exists to deleted area",
    0x14: "Command execution failure for unknown reason",
    0x15: "Data conversion error",
    0x16: "Scanner not able to communicate with 1771 rack adapter",
    0x17: "Type mismatch",
    0x18: "1771 module response was not valid",
    0x19: "Duplicate label",
    0x1A: "File is open; another node owns it",
    0x1B: "Another node is the program owner",
    0x1E: "Data-table element protection violation",
    0x1F: "Temporary internal problem",
    0x22: "Remote rack fault",
    0x23: "Timeout",
    0x24: "Unknown error",
}


def describe_status(sts: int, ext_sts: Optional[int] = None) -> str:
    """Human-readable text of a PCCC STS (and EXT STS) pair.

    Parameters
    ----------
    sts : int
        STS byte of the reply.
    ext_sts : int, optional
        EXT STS byte (only meaningful when ``sts == 0xF0``).
    """
    if sts == STS_EXTENDED and ext_sts is not None:
        return "EXT STS 0x{0:02X}: {1}".format(ext_sts, EXT_STS_TEXT.get(ext_sts, "unknown extended status"))
    # Remote errors use the high nibble, local errors the low nibble.
    text = STS_TEXT.get(sts) or STS_TEXT.get(sts & 0xF0) or STS_TEXT.get(sts & 0x0F)
    return "STS 0x{0:02X}: {1}".format(sts, text or "unknown status")


# %% ===========================================================================
#    EXCEPTIONS AND REPLY OBJECT
# =============================================================================
class PcccError(Exception):
    """A PCCC reply carried a non-zero status, or a frame was malformed."""

    def __init__(self, message: str, sts: Optional[int] = None, ext_sts: Optional[int] = None) -> None:
        super().__init__(message)
        self.sts = sts
        self.ext_sts = ext_sts


@dataclass
class PcccReply:
    """Parsed PCCC reply.

    Attributes
    ----------
    cmd : int       reply command byte (request CMD | 0x40)
    sts : int       status byte (0 = success)
    tns : int       transaction number echoed from the request
    ext_sts : int or None   extended status (only when sts == 0xF0)
    data : bytes    reply data (read data; empty for writes)
    """

    cmd: int
    sts: int
    tns: int
    ext_sts: Optional[int]
    data: bytes

    @property
    def ok(self) -> bool:
        """True when the responder reported success."""
        return self.sts == 0

    def raise_for_status(self) -> "PcccReply":
        """Raise :class:`PcccError` unless the reply reports success; else return self."""
        if not self.ok:
            raise PcccError(describe_status(self.sts, self.ext_sts), self.sts, self.ext_sts)
        return self


# %% ===========================================================================
#    FRAME BUILDING
# =============================================================================
def encode_address_field(value: int) -> bytes:
    """One SLC logical-address field: 1 byte (0 ... 254) or 0xFF + uint16 LE.

    Raises
    ------
    ValueError
        For negative values or values above 65535.
    """
    if value < 0 or value > 0xFFFF:
        raise ValueError("address field out of range: {0}".format(value))
    if value < 0xFF:
        return bytes((value,))
    return b"\xff" + struct.pack("<H", value)


def build_request(cmd: int, tns: int, fnc: Optional[int], data: bytes = b"") -> bytes:
    """PCCC request bytes: CMD STS(0) TNS(LE) [FNC] DATA.

    Parameters
    ----------
    cmd : int           command byte (0x0F typed, 0x06 diagnostic)
    tns : int           transaction number 0 ... 65535 (echoed in the reply)
    fnc : int or None   function byte (always present for CMD 0x06 / 0x0F)
    data : bytes        command-specific data
    """
    head = struct.pack("<BBH", cmd & 0xFF, 0, tns & 0xFFFF)
    return head + (bytes((fnc & 0xFF,)) if fnc is not None else b"") + bytes(data)


def build_slc_read(tns: int, file_no: int, file_type: str, element: int, n_bytes: int,
                   sub_element: int = 0) -> bytes:
    """SLC protected typed logical read with 3 address fields (FNC 0xA2).

    Parameters
    ----------
    tns : int           transaction number
    file_no : int       data-file number, e.g. 14 for F14
    file_type : str     'N', 'F' or 'B'
    element : int       PCCC element index (0-based, see client.element_base)
    n_bytes : int       number of data bytes to read (1 ... MAX_DATA_BYTES)
    sub_element : int   sub-element (0 for N/F words)
    """
    if not 0 < n_bytes <= 0xFF:
        raise ValueError("byte count must be 1 ... 255, got {0}".format(n_bytes))
    body = (bytes((n_bytes,)) + encode_address_field(file_no) + bytes((FILE_TYPE[file_type],)) +
            encode_address_field(element) + encode_address_field(sub_element))
    return build_request(CMD_TYPED, tns, FNC_SLC_READ3, body)


def build_slc_write(tns: int, file_no: int, file_type: str, element: int, payload: bytes,
                    sub_element: int = 0) -> bytes:
    """SLC protected typed logical write with 3 address fields (FNC 0xAA).

    ``payload`` is the little-endian data block (see :func:`pack_words`,
    :func:`pack_floats`).
    """
    if not 0 < len(payload) <= 0xFF:
        raise ValueError("payload must be 1 ... 255 bytes, got {0}".format(len(payload)))
    body = (bytes((len(payload),)) + encode_address_field(file_no) + bytes((FILE_TYPE[file_type],)) +
            encode_address_field(element) + encode_address_field(sub_element) + bytes(payload))
    return build_request(CMD_TYPED, tns, FNC_SLC_WRITE3, body)


def build_diagnostic_status(tns: int) -> bytes:
    """Diagnostic status request (CMD 0x06, FNC 0x03); reply format is device specific."""
    return build_request(CMD_DIAGNOSTIC, tns, FNC_DIAG_STATUS)


def build_echo(tns: int, data: bytes = b"ABADMIN") -> bytes:
    """Echo / loop-back request (CMD 0x06, FNC 0x00): the device returns ``data``."""
    return build_request(CMD_DIAGNOSTIC, tns, FNC_ECHO, data)


# %% ===========================================================================
#    FRAME PARSING
# =============================================================================
def parse_reply(frame: bytes) -> PcccReply:
    """Parse a PCCC reply frame (starting at the CMD byte).

    Raises
    ------
    PcccError
        If the frame is shorter than CMD STS TNS (4 bytes) or is not a reply.
    """
    if len(frame) < 4:
        raise PcccError("PCCC reply too short ({0} bytes)".format(len(frame)))
    cmd, sts, tns = struct.unpack_from("<BBH", frame, 0)
    if not cmd & REPLY_BIT:
        raise PcccError("frame is not a PCCC reply (CMD 0x{0:02X})".format(cmd))
    pos = 4
    ext_sts: Optional[int] = None
    if sts == STS_EXTENDED and len(frame) > pos:
        ext_sts = frame[pos]
        pos += 1
    return PcccReply(cmd=cmd, sts=sts, tns=tns, ext_sts=ext_sts, data=bytes(frame[pos:]))


def parse_request(frame: bytes) -> Dict[str, object]:
    """Parse a PCCC REQUEST frame (used by the emulator and the tests).

    Returns a dict with cmd, sts, tns, fnc and, for SLC typed read/write,
    n_bytes, file_no, file_type_code, element, sub_element and payload.
    """
    if len(frame) < 5:
        raise PcccError("PCCC request too short")
    cmd, sts, tns, fnc = struct.unpack_from("<BBHB", frame, 0)
    out: Dict[str, object] = {"cmd": cmd, "sts": sts, "tns": tns, "fnc": fnc}
    pos = 5
    if cmd == CMD_TYPED and fnc in (FNC_SLC_READ3, FNC_SLC_WRITE3):

        def field() -> int:
            nonlocal pos
            first = frame[pos]
            pos += 1
            if first != 0xFF:
                return first
            value = struct.unpack_from("<H", frame, pos)[0]
            pos += 2
            return value

        out["n_bytes"] = frame[pos]
        pos += 1
        out["file_no"] = field()
        out["file_type_code"] = frame[pos]
        pos += 1
        out["element"] = field()
        out["sub_element"] = field()
        out["payload"] = bytes(frame[pos:])
    else:
        out["payload"] = bytes(frame[pos:])
    return out


def build_reply(request: Dict[str, object], sts: int = 0, data: bytes = b"",
                ext_sts: Optional[int] = None) -> bytes:
    """Reply frame for a parsed request (emulator side)."""
    head = struct.pack("<BBH", (int(request["cmd"]) | REPLY_BIT) & 0xFF, sts & 0xFF, int(request["tns"]) & 0xFFFF)
    if sts == STS_EXTENDED:
        head += bytes(((ext_sts or 0) & 0xFF,))
    return head + bytes(data)


# %% ===========================================================================
#    DATA PACKING (little endian)
# =============================================================================
def pack_words(values: Sequence[int]) -> bytes:
    """Signed 16-bit integers -> little-endian bytes (N files).

    Values must be in -32768 ... 32767; 32768 ... 65535 are accepted and
    stored as their two's-complement bit pattern (bit-field words).
    """
    out = bytearray()
    for value in values:
        value = int(value)
        if not -0x8000 <= value <= 0xFFFF:
            raise ValueError("16-bit word out of range: {0}".format(value))
        out += struct.pack("<H", value & 0xFFFF)
    return bytes(out)


def unpack_words(data: bytes) -> List[int]:
    """Little-endian bytes -> signed 16-bit integers (N files)."""
    count = len(data) // 2
    return list(struct.unpack("<{0}h".format(count), data[:count * 2]))


def pack_floats(values: Sequence[float]) -> bytes:
    """Floats -> IEEE-754 single precision, little endian (F files)."""
    return struct.pack("<{0}f".format(len(values)), *[float(v) for v in values])


def unpack_floats(data: bytes) -> List[float]:
    """Little-endian IEEE-754 singles -> floats (F files)."""
    count = len(data) // 4
    return list(struct.unpack("<{0}f".format(count), data[:count * 4]))


# %% ===========================================================================
#    SELF TEST (Spyder: run this cell)
# =============================================================================
if __name__ == "__main__":
    request = build_slc_read(0x1234, 14, "F", 0, 120)
    parsed = parse_request(request)
    assert parsed["file_no"] == 14 and parsed["n_bytes"] == 120 and parsed["element"] == 0
    reply = parse_reply(build_reply(parsed, data=pack_floats([1.5, -2.0])))
    assert reply.ok and unpack_floats(reply.data) == [1.5, -2.0]
    bad = parse_reply(build_reply(parsed, sts=STS_EXTENDED, ext_sts=0x06))
    print("error text:", describe_status(bad.sts, bad.ext_sts))
    print("pccc.py", __version__, "self-test OK")
