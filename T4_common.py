# -*- coding: utf-8 -*-
"""
=============================================================================
# %% Header Info
Created on 2026-12-04
@author: William W. Wallace (NRAO/GBO)

# %%% Revisions (External.Internal.Working)
# %%%% 0.0.1: Shared UDP helpers for T4_SetNTP.py and T4_SetLocalTime.py
Date: 2026-12-04
    Same pattern as T4_Reboot.py 0.0.4: bind local UDP 14000, accept
    "$<cmd>" answers, raise on "!<cmd>" [1, Sec. 1.1.2].

    [1] T4Science SA, T4S-Monitoring Network Software User Manual,
        T4S-MAN-0015, ver. 1.17, Jul. 19, 2022.
=============================================================================
"""
# %% Imports
import socket
import time

# %% Settings
SERVER_ADDRESS = "10.16.98.16"   # LAN module address; confirm per maser
SERVER_PORT = 14000              # UDP command port [1, Sec. 1.1.2]
LOCAL_ADDRESS = ""               # "" = all local interfaces
LOCAL_PORT = 14000               # local port the maser answers (0 = ephemeral)
TIMEOUT_S = 2.0
BUFFER_BYTES = 4096


class MaserReplyError(RuntimeError):
    """The maser answered "!<command>" (rejected) [1, Sec. 1.1.2]."""


# %% Communication
def command_key(command_text):
    """'SETTIME=10:00:00;\\r\\n' -> 'SETTIME'; spaces removed."""
    return command_text.split(";")[0].split("=")[0].replace(" ", "")


def exchange(command_text, expect_reply=True, timeout_s=TIMEOUT_S):
    """Send one command; return the matching '$' answer (or None)."""
    maser_ip = socket.gethostbyname(SERVER_ADDRESS)
    key = command_key(command_text)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        if hasattr(socket, "SIO_UDP_CONNRESET"):
            sock.ioctl(socket.SIO_UDP_CONNRESET, False)
        sock.bind((LOCAL_ADDRESS, LOCAL_PORT))
        sock.sendto(command_text.encode("ascii"), (maser_ip, SERVER_PORT))
        if not expect_reply:
            return None
        deadline = time.monotonic() + timeout_s
        while (remaining_s := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining_s)
            try:
                payload, sender = sock.recvfrom(BUFFER_BYTES)
            except socket.timeout:
                break
            if sender[0] != maser_ip:
                continue
            answer = payload.decode("ascii", errors="replace").strip()
            compact = answer.replace(" ", "")
            if compact.startswith("!" + key):
                raise MaserReplyError(f"maser rejected {key}: {answer!r}")
            if compact.startswith("$" + key):
                return answer
        raise TimeoutError(f"no answer to {key} within {timeout_s} s")
    finally:
        sock.close()


def confirm(word):
    """Require the operator to type `word` exactly."""
    return input(f"Type {word} to proceed (anything else cancels): ").strip() == word
