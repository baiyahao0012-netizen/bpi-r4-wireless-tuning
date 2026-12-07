#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Raw L2 echo endpoint for the 2296-byte MTU test (run on Orin).

Receives 0x88B5 frames whose payload starts with b"MTUP" and returns a
0x88B6 frame with the Ethernet addresses swapped and the payload unchanged.
It does not parse RTC, does not call vLLM, and does not touch the RTC gateway.

Usage:
    sudo python3 l2_echo_orin.py --iface eno1
"""

import argparse
import socket
import struct
import sys

ETH_P_ALL = 3
REQ = 0x88B5
REP = 0x88B6
PREFIX = b"MTUP"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iface", default="eno1")
    ap.add_argument("--req", type=lambda x: int(x, 0), default=REQ)
    ap.add_argument("--rep", type=lambda x: int(x, 0), default=REP)
    args = ap.parse_args()

    s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW,
                      socket.htons(ETH_P_ALL))
    s.bind((args.iface, 0))
    print(f"l2_echo on {args.iface}: 0x{args.req:04x} -> 0x{args.rep:04x}",
          flush=True)
    try:
        while True:
            raw, addr = s.recvfrom(65535)
            if len(raw) < 14 + len(PREFIX):
                continue
            etype = struct.unpack("!H", raw[12:14])[0]
            if etype != args.req:
                continue
            payload = raw[14:]
            if not payload.startswith(PREFIX):
                continue
            # Swap dst/src, keep the body, change only the EtherType.
            out = raw[6:12] + raw[0:6] + struct.pack("!H", args.rep) + payload
            s.send(out)
            print(f"echo {len(raw)} B from {addr[0]}", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        s.close()


if __name__ == "__main__":
    main()
