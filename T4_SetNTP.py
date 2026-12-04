# -*- coding: utf-8 -*-
"""
=============================================================================
# %% Header Info
Created on 2026-12-04
@author: William W. Wallace (NRAO/GBO)

# %%% Revisions (External.Internal.Working)
# %%%% 0.0.1: Set the T4 NTP server (SRVNTP) in ConfigUser.cfg
Date: 2026-12-04
    There is no UDP command for the NTP server. Per [1, Secs. 3, 6.3, 6.4]:
    FTP in -> Embedded_soft -> get ConfigUser.cfg -> edit SRVNTP ->
    delete -> upload -> send REBOOT;. This script does exactly that,
    keeps a time-stamped local backup, verifies the upload by reading
    it back, and asks for typed confirmation before writing or rebooting.

# %%%%% Notes
    - Choices: sadira.gb.nrao.edu (default), 192.33.116.115, 192.33.116.1.
      Use an IP if the maser's DNS= entry cannot resolve the host name.
    - FTP login iMaser / ndcu is the factory default [1, Sec. 6.1];
      change FTP_USER/FTP_PASSWORD if your site changed it.
    - Line endings and all other entries are preserved byte-for-byte.
    - The NTP sync happens at start-up and then daily [1, Sec. 6.3].
    Run from Spyder or:
        python T4_SetNTP.py [maser_address] [ntp_server]

    [1] T4Science SA, T4S-Monitoring Network Software User Manual,
        T4S-MAN-0015, ver. 1.17, Jul. 19, 2022.
=============================================================================
"""
# %% Imports
import datetime
import ftplib
import io
import pathlib
import re
import sys

import T4_common as t4

# %% Settings
NTP_CHOICES = ("sadira.gb.nrao.edu", "192.33.116.115", "192.33.116.1")
DEFAULT_NTP = NTP_CHOICES[0]
FTP_USER = "iMaser"          # factory default [1, Sec. 6.1]
FTP_PASSWORD = "ndcu"        # factory default [1, Sec. 6.1]
CONFIG_DIR = "Embedded_soft"
CONFIG_NAME = "ConfigUser.cfg"
BACKUP_DIR = pathlib.Path("T4_config_backups")
SRVNTP_PATTERN = re.compile(rb"^(\s*SRVNTP\s*=)[^;\r\n]*(;)", re.MULTILINE)


# %% FTP helpers
def find_config_name(ftp):
    """Return the config file name as stored (case may differ)."""
    for name in ftp.nlst():
        if name.lower() == CONFIG_NAME.lower():
            return name
    raise FileNotFoundError(f"{CONFIG_NAME} not found in {CONFIG_DIR}")


def download(ftp, name):
    buffer = io.BytesIO()
    ftp.retrbinary(f"RETR {name}", buffer.write)
    return buffer.getvalue()


def choose_server():
    if len(sys.argv) > 2:
        return sys.argv[2]
    for index, server in enumerate(NTP_CHOICES, 1):
        print(f"  {index}: {server}{'  (default)' if index == 1 else ''}")
    pick = input("NTP server [1]: ").strip() or "1"
    return NTP_CHOICES[int(pick) - 1] if pick.isdigit() else pick


# %% Main
def main():
    if len(sys.argv) > 1:
        t4.SERVER_ADDRESS = sys.argv[1]
    ntp_server = choose_server()
    print(f"Maser: {t4.SERVER_ADDRESS}   new SRVNTP: {ntp_server}")

    with ftplib.FTP(t4.SERVER_ADDRESS, timeout=10) as ftp:
        ftp.login(FTP_USER, FTP_PASSWORD)
        ftp.cwd(CONFIG_DIR)
        name = find_config_name(ftp)
        original = download(ftp, name)

        BACKUP_DIR.mkdir(exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = BACKUP_DIR / f"{name}.{stamp}.bak"
        backup_path.write_bytes(original)
        print(f"Backup saved: {backup_path}")

        if SRVNTP_PATTERN.search(original):
            updated = SRVNTP_PATTERN.sub(
                lambda m: m.group(1) + ntp_server.encode() + m.group(2),
                original, count=1)
        else:  # entry absent: append using the file's own line ending
            newline = b"\r\n" if b"\r\n" in original else b"\n"
            updated = original.rstrip(b"\r\n") + newline + \
                f"SRVNTP={ntp_server};".encode() + newline
        old_line = (SRVNTP_PATTERN.search(original) or [b"(none)"])[0]
        print(f"Old: {old_line.decode(errors='replace').strip()}")
        print(f"New: SRVNTP={ntp_server};")
        if updated == original:
            print("Already set; nothing to change.")
            return 0
        if not t4.confirm("WRITE"):
            print("Cancelled; maser unchanged.")
            return 1

        ftp.delete(name)                      # [1, Sec. 6.4]
        ftp.storbinary(f"STOR {name}", io.BytesIO(updated))
        if download(ftp, name) != updated:
            ftp.storbinary(f"STOR {name}", io.BytesIO(original))
            raise RuntimeError("read-back mismatch; original restored")
        print("Uploaded and verified.")

    print("A REBOOT is required to load the new setting [1, Sec. 6.4].")
    if not t4.confirm("REBOOT"):
        print("Not rebooted; new SRVNTP loads at next reboot/power-up.")
        return 0
    t4.exchange("REBOOT;\r\n", expect_reply=False)  # no answer [1, Table 1]
    print("REBOOT sent. Wait >= 30 s, then check the module time.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
