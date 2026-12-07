#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Laptop Wi-Fi OBSS load generator for the impact test.

Uplink UDP flows plus optional HTTP downlink from OW4's uhttpd.  Bound to the
laptop Wi-Fi IP so the wired RTC path is not used.
"""

import argparse
import threading
import time
import urllib.request


def udp_worker(bind_ip, dest, port, mbps, payload, stop):
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind((bind_ip, 0))
    period = payload * 8.0 / (mbps * 1e6)
    nxt = time.perf_counter()
    sent = 0
    buf = b"\x5a" * payload
    while not stop.is_set():
        try:
            s.sendto(buf, (dest, port))
            sent += payload
        except OSError:
            pass
        nxt += period
        now = time.perf_counter()
        if nxt > now:
            time.sleep(nxt - now)
        elif now - nxt > 0.1:
            nxt = now
    s.close()
    return sent


def http_worker(url, stop, counter):
    while not stop.is_set():
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                while not stop.is_set():
                    data = resp.read(65536)
                    if not data:
                        break
                    counter[0] += len(data)
        except Exception:
            time.sleep(0.2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", required=True, help="laptop Wi-Fi source IP")
    ap.add_argument("--dest", default="192.168.2.1")
    ap.add_argument("--udp-flows", type=int, default=4)
    ap.add_argument("--udp-mbps", type=float, default=10.0)
    ap.add_argument("--http-url", default="http://192.168.2.1/obss.bin")
    ap.add_argument("--http-streams", type=int, default=1)
    ap.add_argument("--duration", type=float, default=30.0)
    ap.add_argument("--payload", type=int, default=1400)
    args = ap.parse_args()

    stop = threading.Event()
    http_bytes = [0]
    threads = []
    for i in range(args.udp_flows):
        t = threading.Thread(target=udp_worker,
                             args=(args.bind, args.dest, 5001 + i,
                                   args.udp_mbps, args.payload, stop),
                             daemon=True)
        t.start()
        threads.append(t)
    for _ in range(args.http_streams):
        t = threading.Thread(target=http_worker,
                             args=(args.http_url, stop, http_bytes),
                             daemon=True)
        t.start()
        threads.append(t)

    start = time.perf_counter()
    next_report = start + 5.0
    try:
        while time.perf_counter() - start < args.duration:
            time.sleep(0.2)
            now = time.perf_counter()
            if now >= next_report:
                elapsed = now - start
                print(f"[load] t={elapsed:.1f}s udp={args.udp_flows}x"
                      f"{args.udp_mbps:.0f}M http={http_bytes[0]*8/1e6/elapsed:.1f}M",
                      flush=True)
                next_report += 5.0
    finally:
        stop.set()
        elapsed = time.perf_counter() - start
        print(f"[load] done udp={args.udp_flows}x{args.udp_mbps:.0f}M "
              f"http_avg={http_bytes[0]*8/1e6/max(elapsed,1):.1f}Mbps "
              f"elapsed={elapsed:.1f}s", flush=True)


if __name__ == "__main__":
    main()
