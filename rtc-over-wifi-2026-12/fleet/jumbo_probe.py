#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Probe the end-to-end path MTU before attempting 2296-byte RTC L2 frames.

This uses ICMP with DF, so it measures the IP path MTU, not the raw 0x88B5
frame size.  A 2296-byte Ethernet frame needs an IP MTU of at least 2282
(2296 - 14); the ICMP payload is 4/8 bytes smaller depending on IPv4/IPv6.
The result is a fast go/no-go before changing jumbo settings on OW1/OW2/OW3.

Usage:
    python jumbo_probe.py --dst 192.168.240.20
    python jumbo_probe.py --dst 192.168.240.20 --start-l2 1500 --end-l2 2300
"""

import argparse
import platform
import subprocess


def ping_df(dst, payload, count, timeout):
    system = platform.system().lower()
    if system == "windows":
        cmd = ["ping", "-n", str(count), "-f", "-l", str(payload),
               "-w", str(int(timeout * 1000)), dst]
    else:
        cmd = ["ping", "-c", str(count), "-M", "do", "-s", str(payload),
               "-W", str(int(timeout)), dst]
    try:
        p = subprocess.run(cmd, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=timeout * count + 2)
        return p.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dst", default="192.168.240.20",
                    help="far end of the wired/Wi-Fi path (Orin)")
    ap.add_argument("--start-l2", type=int, default=1400)
    ap.add_argument("--end-l2", type=int, default=2300)
    ap.add_argument("--step", type=int, default=50)
    ap.add_argument("--count", type=int, default=2)
    ap.add_argument("--timeout", type=float, default=1.0)
    args = ap.parse_args()

    print(f"path-MTU probe to {args.dst}: L2 size -> ICMP payload, DF=on")
    best = None
    for l2 in range(args.start_l2, args.end_l2 + 1, args.step):
        payload = l2 - 14 - 20 - 8  # Ethernet + IPv4 + ICMP
        ok = ping_df(args.dst, payload, args.count, args.timeout)
        print(f"  L2 {l2:4d}  payload {payload:4d}  {'OK' if ok else 'FAIL'}")
        if ok:
            best = l2
    print(f"largest successful L2 estimate: {best if best else 'none'}")
    if best is not None and best < 2296:
        print("2296-byte RTC L2 is NOT reachable without jumbo changes.")
    elif best is not None:
        print("path may carry 2296-byte L2; still verify OW2 bridge and raw frames.")


if __name__ == "__main__":
    main()
