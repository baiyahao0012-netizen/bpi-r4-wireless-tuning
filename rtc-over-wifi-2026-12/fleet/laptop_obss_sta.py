#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Laptop-side 4th OBSS STA (Plan A).

Runs on the external USB Wi-Fi NIC (WLAN 3) associated to OW4 OBSS-LOAD.
Carries class 3 (OW4 -> laptop UDP video) and class 4 (laptop -> OW4 UDP video)
of the 9-class background.  All other classes stay on OW1's STA vifs.
"""

import argparse
import socket
import threading
import time


class LaptopObss:
    def __init__(self, args):
        self.args = args
        self.stop = False
        self.stats = {"dl_bytes": 0, "dl_pkts": 0, "ul_bytes": 0,
                      "ul_pkts": 0, "ul_err": 0}

    def dl_loop(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("0.0.0.0", self.args.dl_port))
        s.settimeout(0.5)
        print(f"laptop_obss dl :{self.args.dl_port}", flush=True)
        while not self.stop:
            try:
                data, _ = s.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            self.stats["dl_bytes"] += len(data)
            self.stats["dl_pkts"] += 1
        s.close()

    def ul_loop(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind((self.args.local_ip, 0))
        except OSError as exc:
            print(f"laptop_obss bind {self.args.local_ip}: {exc}", flush=True)
        payload = b"\x00" * self.args.pkt
        interval = (self.args.pkt * 8.0) / (self.args.rate_mbps * 1e6)
        print(f"laptop_obss ul {self.args.local_ip} -> "
              f"{self.args.peer}:{self.args.ul_port} @ "
              f"{self.args.rate_mbps} Mbps", flush=True)
        next_t = time.monotonic()
        while not self.stop:
            now = time.monotonic()
            if now < next_t:
                time.sleep(min(0.05, next_t - now))
                continue
            try:
                s.sendto(payload, (self.args.peer, self.args.ul_port))
                self.stats["ul_bytes"] += len(payload)
                self.stats["ul_pkts"] += 1
            except OSError:
                self.stats["ul_err"] += 1
            next_t += interval
        s.close()

    def run(self):
        t1 = threading.Thread(target=self.dl_loop, daemon=True)
        t2 = threading.Thread(target=self.ul_loop, daemon=True)
        t1.start()
        t2.start()
        t0 = time.monotonic()
        try:
            while time.monotonic() - t0 < self.args.seconds:
                time.sleep(5)
                print(f"laptop_obss t={time.monotonic()-t0:.0f}s "
                      f"dl={self.stats['dl_bytes']/1e6:.2f}MB "
                      f"ul={self.stats['ul_bytes']/1e6:.2f}MB", flush=True)
        finally:
            self.stop = True
            time.sleep(0.2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local-ip", default="192.168.2.126")
    ap.add_argument("--peer", default="192.168.2.1")
    ap.add_argument("--dl-port", type=int, default=6003)
    ap.add_argument("--ul-port", type=int, default=6103)
    ap.add_argument("--rate-mbps", type=float, default=0.3)
    ap.add_argument("--pkt", type=int, default=1400)
    ap.add_argument("--seconds", type=float, default=1800)
    args = ap.parse_args()
    LaptopObss(args).run()


if __name__ == "__main__":
    main()
