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
# %%%% 0.0.2: Diagnostics and clock read-back
Date: 2026-12-04
    - exchange() prints any datagram it ignores (VERBOSE), so an
      unexpected SETTIME answer format is visible instead of a bare
      timeout.
    - send_set_command(): a missing answer is a warning, not a crash.
    - read_module_clock(): FTP read of the newest ./Monitoring record
      time stamp (DD/MM/YY HH:MM:SS), since no UDP command returns the
      module clock [1, Table 1; Secs. 1.1.3, 6.5].

    [1] T4Science SA, T4S-Monitoring Network Software User Manual,
        T4S-MAN-0015, ver. 1.17, Jul. 19, 2022.
=============================================================================
"""
# %% Imports
import ftplib
import io
import re
import socket
import time

# %% Settings
SERVER_ADDRESS = "10.16.98.16"   # LAN module address; confirm per maser
SERVER_PORT = 14000              # UDP command port [1, Sec. 1.1.2]
LOCAL_ADDRESS = ""               # "" = all local interfaces
LOCAL_PORT = 14000               # local port the maser answers (0 = ephemeral)
TIMEOUT_S = 2.0
BUFFER_BYTES = 4096
VERBOSE = True                   # print datagrams that do not match
FTP_USER = "iMaser"              # factory default [1, Sec. 6.1]
FTP_PASSWORD = "ndcu"            # factory default [1, Sec. 6.1]
MONITORING_DIR = "Monitoring"    # record files [1, Sec. 6.5]
RECORD_STAMP = re.compile(rb"(\d{2}/\d{2}/\d{2})[ ;,\t]+(\d{2}:\d{2}:\d{2})")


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
            answer = payload.decode("ascii", errors="replace").strip()
            if sender[0] != maser_ip:
                if VERBOSE:
                    print(f"  (ignored datagram from {sender[0]}: {answer!r})")
                continue
            compact = answer.replace(" ", "")
            if compact.startswith("!" + key):
                raise MaserReplyError(f"maser rejected {key}: {answer!r}")
            if compact.startswith("$" + key):
                return answer
            if VERBOSE:
                print(f"  (unmatched answer while waiting for {key}: {answer!r})")
        raise TimeoutError(f"no answer to {key} within {timeout_s} s")
    finally:
        sock.close()


def send_set_command(command_text, timeout_s=5.0):
    """Send a SET command; warn (do not crash) if no answer arrives."""
    try:
        answer = exchange(command_text, timeout_s=timeout_s)
        print("Sent", command_text.strip(), "->", answer)
        return True
    except TimeoutError:
        print("Sent", command_text.strip(), f"-> no answer within {timeout_s} s "
              "(command may still have been applied; see read-back)")
        return False


def read_module_clock():
    """Return (file, 'DD/MM/YY HH:MM:SS') of the newest monitoring record."""
    with ftplib.FTP(SERVER_ADDRESS, timeout=10) as ftp:
        ftp.login(FTP_USER, FTP_PASSWORD)
        ftp.cwd(MONITORING_DIR)
        try:
            names = [n for n, _ in sorted(ftp.mlsd(),
                     key=lambda item: item[1].get("modify", ""))
                     if _.get("type") == "file"]
        except ftplib.error_perm:            # server without MLSD
            names = sorted(ftp.nlst())
        if not names:
            raise FileNotFoundError("no files in ./Monitoring")
        newest = names[-1]
        buffer = io.BytesIO()
        ftp.retrbinary(f"RETR {newest}", buffer.write)
    stamps = RECORD_STAMP.findall(buffer.getvalue())
    if not stamps:
        raise ValueError(f"no DD/MM/YY HH:MM:SS stamp found in {newest}")
    date_text, time_text = stamps[-1]
    return newest, f"{date_text.decode()} {time_text.decode()}"


def confirm(word):
    """Require the operator to type `word` exactly."""
    return input(f"Type {word} to proceed (anything else cancels): ").strip() == word
