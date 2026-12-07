#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Upload the three aarch64 OBSS tools to OW1 and OW4."""

import os
import sys

import paramiko

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ow4_jump import Jump

KEY = os.path.expanduser("~/.ssh/id_ed25519_rtc_fleet")
OW1 = "192.168.240.11"
HERE = os.path.dirname(os.path.abspath(__file__))
BACKUPS = os.path.join(os.path.dirname(HERE), "backups")
FILES = ("udp_rate", "tcp_rate", "tcp_sink")


def main():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(OW1, username="root", key_filename=KEY, timeout=8,
              banner_timeout=8, auth_timeout=8, allow_agent=False,
              look_for_keys=False)
    sftp = c.open_sftp()
    for name in FILES:
        local = os.path.join(BACKUPS, name)
        if not os.path.exists(local):
            raise SystemExit(f"missing {local}")
        remote = "/tmp/" + name
        sftp.put(local, remote)
        sftp.chmod(remote, 0o755)
        print("OW1", remote, os.path.getsize(local))
    sftp.close()
    c.close()

    j = Jump()
    try:
        for name in FILES:
            local = os.path.join(BACKUPS, name)
            n = j.upload(local, "/tmp/" + name)
            print("OW4", "/tmp/" + name, n)
    finally:
        j.close()


if __name__ == "__main__":
    main()
