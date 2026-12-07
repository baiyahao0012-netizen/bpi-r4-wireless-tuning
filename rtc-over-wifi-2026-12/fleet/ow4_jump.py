#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run commands / upload files on OW4 through OW1 (direct-tcpip jump).

OW4's management is reachable only from OW1's 192.168.2.x network.  OW1 runs
Dropbear and supports direct-tcpip; this helper opens a channel to OW4:22 and
speaks SSH through it.
"""

import argparse
import os
import socket
import threading
import time

import paramiko

KEY = os.path.expanduser("~/.ssh/id_ed25519_rtc_fleet")
OW1 = "192.168.240.11"
OW4 = "192.168.2.1"
OW4_PASSWORD = "12345678"


class Jump:
    def __init__(self, ow1=OW1, ow4=OW4, password=OW4_PASSWORD, key=KEY):
        self.t1 = paramiko.Transport((ow1, 22))
        pkey = paramiko.Ed25519Key.from_private_key_file(key)
        self.t1.connect(username="root", pkey=pkey)
        chan = self.t1.open_channel("direct-tcpip", (ow4, 22), ("127.0.0.1", 0))
        self._chan = chan
        self._pumps = []
        try:
            self.t2 = paramiko.Transport(chan)
            self.t2.connect(username="root", password=password)
        except Exception:
            # Fallback for Paramiko versions that cannot use a Channel as a
            # Transport socket: bridge it to a local socketpair.
            a, b = socket.socketpair()

            def pump(src, dst):
                while True:
                    try:
                        data = src.recv(4096)
                    except Exception:
                        break
                    if not data:
                        break
                    try:
                        dst.sendall(data)
                    except Exception:
                        break
                try:
                    dst.shutdown(socket.SHUT_WR)
                except Exception:
                    pass

            self._pumps = [
                threading.Thread(target=pump, args=(chan, a), daemon=True),
                threading.Thread(target=pump, args=(b, chan), daemon=True),
            ]
            for t in self._pumps:
                t.start()
            self.t2 = paramiko.Transport(b)
            self.t2.connect(username="root", password=password)

    def run(self, command, timeout=30):
        ch = self.t2.open_session()
        ch.settimeout(timeout)
        ch.exec_command(command)
        out = b""
        deadline = time.time() + timeout
        while True:
            while ch.recv_ready():
                out += ch.recv(65536)
            if ch.exit_status_ready():
                while ch.recv_ready():
                    out += ch.recv(65536)
                break
            if time.time() > deadline:
                break
            time.sleep(0.05)
        ch.close()
        return out.decode("utf-8", "replace")

    def upload(self, local, remote):
        data = open(local, "rb").read()
        ch = self.t2.open_session()
        ch.exec_command(f"cat > {remote} && chmod +x {remote}")
        ch.sendall(data)
        ch.shutdown_write()
        ch.recv_exit_status()
        ch.close()
        return len(data)

    def close(self):
        try:
            self.t2.close()
        except Exception:
            pass
        try:
            self.t1.close()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--upload", nargs=2, metavar=("LOCAL", "REMOTE"))
    ap.add_argument("command", nargs="*")
    args = ap.parse_args()
    j = Jump()
    try:
        if args.upload:
            n = j.upload(args.upload[0], args.upload[1])
            print(f"uploaded {n} bytes -> {args.upload[1]}")
        if args.command:
            print(j.run(" ".join(args.command)))
    finally:
        j.close()


if __name__ == "__main__":
    main()
