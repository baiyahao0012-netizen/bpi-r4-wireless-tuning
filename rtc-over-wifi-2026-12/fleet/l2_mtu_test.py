#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Exact raw-L2 MTU test for the RTC-over-MAC path.

Run on the laptop while `l2_echo_orin.py` runs on Orin.  Sends 0x88B5
frames of increasing Ethernet size and waits for the echoed 0x88B6 frame.
This tests the actual OW3 -> OW2 bridge -> OW1 -> Orin L2 path, unlike
jumbo_probe.py which only tests the IP path MTU.

Usage:
    python l2_mtu_test.py --dst-mac 4c:bb:47:4c:5f:34
    python l2_mtu_test.py --start-l2 1500 --end-l2 2300 --step 50
"""

import argparse
import os
import platform
import socket
import struct
import sys
import time

from scapy.all import AsyncSniffer, Ether, Raw, conf, get_if_hwaddr, sendp
from scapy.arch.windows import get_windows_if_list

PREFIX = b"MTUP"
REQ = 0x88B5
REP = 0x88B6


def pick_iface():
    if platform.system().lower() == "windows":
        for w in get_windows_if_list():
            desc = (w.get("description") or "").lower()
            if "realtek pcie gbe" in desc or "intel(r) ethernet" in desc:
                return r"\Device\NPF_" + w["guid"]
    return conf.iface


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iface", default=None)
    ap.add_argument("--dst-mac", default="4c:bb:47:4c:5f:34")
    ap.add_argument("--start-l2", type=int, default=1500)
    ap.add_argument("--end-l2", type=int, default=2300)
    ap.add_argument("--step", type=int, default=50)
    ap.add_argument("--count", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=0.6)
    args = ap.parse_args()

    iface = args.iface or pick_iface()
    src = get_if_hwaddr(iface)
    token = os.urandom(4)
    seen = set()

    def on_pkt(pkt):
        if pkt.haslayer(Raw):
            data = bytes(pkt[Raw])
            if data.startswith(PREFIX) and len(data) >= 12:
                if data[8:12] == token:
                    seen.add(struct.unpack("!I", data[4:8])[0])

    sniffer = AsyncSniffer(iface=iface, filter="ether proto 0x88b6",
                           prn=on_pkt, store=False)
    sniffer.start()
    print(f"iface={iface} src={src} dst={args.dst_mac} token={token.hex()}",
          flush=True)
    time.sleep(0.2)

    best = None
    try:
        for l2 in range(args.start_l2, args.end_l2 + 1, args.step):
            payload_len = l2 - 14
            header = PREFIX + struct.pack("!I", l2) + token
            payload = header + b"\x00" * max(0, payload_len - len(header))
            frame = Ether(dst=args.dst_mac, src=src, type=REQ) / Raw(payload)
            seen.discard(l2)
            try:
                sendp([frame] * args.count, iface=iface, verbose=False)
            except Exception as exc:
                print(f"  L2 {l2:4d}  FAIL  send: {exc}", flush=True)
                continue
            deadline = time.time() + args.timeout
            while time.time() < deadline and l2 not in seen:
                time.sleep(0.02)
            ok = l2 in seen
            print(f"  L2 {l2:4d}  {'OK' if ok else 'FAIL'}", flush=True)
            if ok:
                best = l2
    finally:
        sniffer.stop()

    print(f"largest echoed L2: {best if best else 'none'}")
    if best is not None and best < 2296:
        print("2296-byte RTC L2 is NOT reachable on this path.")
    elif best is not None:
        print("2296-byte RTC L2 reached the echo endpoint.")


if __name__ == "__main__":
    main()
