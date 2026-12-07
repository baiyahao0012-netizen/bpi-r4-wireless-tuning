#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L2 echo responder for the compute side (Linux / Jetson Orin).

Listens for custom EtherType 0x88B5 frames and echoes them back as 0x88B6.
No IP/UDP/TCP is involved. Use together with probe/l2ping_win.py on the laptop.

    sudo python3 l2echo.py --iface eth0

Frame:
    Ethernet(14) + magic "RTCP"(4) + ver(1) + type(1) + seq(4) + t_send_ns(8) + payload
"""

import argparse
import os
import socket
import struct
import sys
import time

MAGIC = b"RTCP"
VER = 1
TYPE_REQ = 1
TYPE_REP = 2
ETH_REQ = 0x88B5
ETH_REP = 0x88B6
HDR = struct.Struct("!4sBBIQ")  # magic, ver, type, seq, t_send_ns
ETH_P_ALL = 0x0003


def list_interfaces():
    out = []
    for name in sorted(os.listdir("/sys/class/net")):
        if name == "lo":
            continue
        try:
            with open(f"/sys/class/net/{name}/address", "r", encoding="ascii") as fh:
                mac = fh.read().strip()
        except OSError:
            continue
        out.append((name, mac))
    return out


def iface_mac(iface):
    with open(f"/sys/class/net/{iface}/address", "r", encoding="ascii") as fh:
        return bytes.fromhex(fh.read().strip().replace(":", ""))


def auto_iface():
    # Prefer a wired-looking interface. Skip virtual/wireless devices that are
    # common on Jetson (docker0, l4tbr0, wlan0, ...).
    names = [n for n, _ in list_interfaces()]
    skip = ("lo", "docker", "veth", "br-", "virbr", "l4tbr", "wl", "wlan", "tailscale", "zt")
    for pref in ("eth", "enp", "enP", "end", "eno"):
        for n in names:
            if n.startswith(pref) and not n.startswith(skip):
                return n
    for n in names:
        if not n.startswith(skip):
            return n
    return names[0] if names else None


def main():
    ap = argparse.ArgumentParser(description="L2 0x88B5 echo responder")
    ap.add_argument("--iface", default="", help="interface name (default: auto)")
    ap.add_argument("--quiet", action="store_true", help="only print errors/summary")
    args = ap.parse_args()

    if not hasattr(socket, "AF_PACKET"):
        print("AF_PACKET is Linux-only. Run this on the Orin.", file=sys.stderr)
        return 2

    iface = args.iface or auto_iface()
    if not iface:
        print("no interface found; pass --iface", file=sys.stderr)
        return 2
    mac = iface_mac(iface)

    s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(ETH_P_ALL))
    s.bind((iface, 0))
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
    except OSError:
        pass
    s.settimeout(1.0)

    print(f"[l2echo] iface={iface} mac={mac.hex(':')} listening ethertype=0x88B5")
    print("[l2echo] Ctrl-C to stop")

    count = 0
    total_bytes = 0
    last = time.monotonic()
    last_count = 0
    try:
        while True:
            try:
                frame, addr = s.recvfrom(65535)
            except socket.timeout:
                frame = None
            now = time.monotonic()
            if now - last >= 1.0:
                rate = (count - last_count) / (now - last)
                if not args.quiet:
                    print(f"[l2echo] echoed={count} rate={rate:.1f}/s bytes={total_bytes}")
                last, last_count = now, count
            if not frame or len(frame) < 14 + HDR.size:
                continue
            dst, src = frame[0:6], frame[6:12]
            ethertype = struct.unpack("!H", frame[12:14])[0]
            if ethertype != ETH_REQ:
                continue
            if dst != mac and dst != b"\xff" * 6:
                continue
            magic, ver, typ, seq, ts = HDR.unpack(frame[14:14 + HDR.size])
            if magic != MAGIC or ver != VER or typ != TYPE_REQ:
                continue
            payload = frame[14 + HDR.size:]
            reply = (
                src + mac + struct.pack("!H", ETH_REP) +
                HDR.pack(MAGIC, VER, TYPE_REP, seq, ts) + payload
            )
            try:
                s.send(reply)
                count += 1
                total_bytes += len(reply)
            except OSError as exc:
                print(f"[l2echo] send error: {exc}", file=sys.stderr)
    except KeyboardInterrupt:
        pass
    finally:
        s.close()
        print(f"[l2echo] done echoed={count} bytes={total_bytes}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
