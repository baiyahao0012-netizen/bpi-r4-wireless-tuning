#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Receive rtc_fb_agent UDP events and print them.

Works on Linux (Orin) and Windows; the agent sends a 44-byte packed struct.
"""

import argparse
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rtc_fb_events import (STAGE_NAMES, parse, parse_heartbeat,
                           role_name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=9999)
    ap.add_argument("--count", type=int, default=0, help="0 = run until timeout")
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument("--role", default="all",
                    choices=("all", "ow3", "ow1_5g", "ow2_ap"))
    args = ap.parse_args()
    role_filter = None if args.role == "all" else {
        "ow3": 1, "ow1_5g": 2, "ow2_ap": 3}[args.role]

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((args.bind, args.port))
    s.settimeout(1.0)
    print(f"listening on {args.bind}:{args.port}", flush=True)

    n = 0
    start = time.time()
    while time.time() - start < args.timeout:
        try:
            data, addr = s.recvfrom(2048)
        except socket.timeout:
            continue
        hb = parse_heartbeat(data)
        if hb is not None:
            n += 1
            print(
                f"{n:4d} HB   role={role_name(hb['role']):7s} "
                f"agent={hb['agent_id']} seq={hb['seq']} "
                f"enq={hb['enq']} deq={hb['deq']} "
                f"ack_ok={hb['ack_ok']} ack_fail={hb['ack_fail']} "
                f"dropped={hb['dropped']} orphan={hb['orphan']} "
                f"from={addr[0]}",
                flush=True,
            )
            if args.count and n >= args.count:
                break
            continue
        evt = parse(data)
        if evt is None:
            print(f"short/bad packet {len(data)} from {addr}", flush=True)
            continue
        if role_filter is not None and evt["role"] != role_filter:
            continue
        n += 1
        print(
            f"{n:4d} {STAGE_NAMES.get(evt['stage'], evt['stage']):3s} "
            f"role={role_name(evt['role']):7s} dir={evt['dir']} "
            f"tag={evt['tag']:10d} len={evt['frame_len']} "
            f"acked={evt['acked']} retry={evt['retry']} "
            f"dropped={evt['dropped']} seq={evt['seq']} "
            f"agent={evt['agent_id']} t_real={evt['t_real']} "
            f"from={addr[0]}",
            flush=True,
        )
        if args.count and n >= args.count:
            break

    print(f"total={n}", flush=True)
    s.close()


if __name__ == "__main__":
    main()
