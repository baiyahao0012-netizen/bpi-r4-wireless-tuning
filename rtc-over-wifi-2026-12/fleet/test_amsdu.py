#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A-MSDU / A-MPDU aggregation probe for the RTC feedback path.

Send a burst of small 0x88B7 control frames with unique tags from the laptop
to Orin.  Count unique ENQ / ACK tags reported by the OW3 wifi_dscp agent:

  enq == sent and ack == sent  -> per-frame status (no harmful A-MSDU merging)
  ack < sent                   -> several MSDs share one MPDU status (A-MSDU)
  enq < sent                   -> trace events lost (buffer/agent overload)
"""

import argparse
import os
import queue
import socket
import struct
import sys
import threading
import time

import paramiko
from scapy.all import Ether, sendp
from scapy.arch.windows import get_windows_if_list

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rtc_proto as P

OW3 = "192.168.240.13"
KEY = os.path.expanduser("~/.ssh/id_ed25519_rtc_fleet")
ORIN_MAC = "4c:bb:47:4c:5f:34"
EVT_FMT = "<IHHQQIIHBBBBBBHH"


def pick_iface():
    for w in get_windows_if_list():
        desc = (w.get("description") or "").lower()
        if "realtek pcie gbe" in desc or "intel(r) ethernet" in desc:
            return r"\Device\NPF_" + w["guid"], w.get("mac")
    raise SystemExit("no wired Ethernet interface")


def ssh():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(OW3, username="root", key_filename=KEY, timeout=8,
              banner_timeout=8, auth_timeout=8, allow_agent=False,
              look_for_keys=False)
    return c


class Listener(threading.Thread):
    def __init__(self, port=9999):
        super().__init__(daemon=True)
        self.q = queue.Queue()
        self.stop = False
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.s.bind(("0.0.0.0", port))
        self.s.settimeout(0.5)

    def run(self):
        while not self.stop:
            try:
                data, _ = self.s.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(data) < struct.calcsize(EVT_FMT):
                continue
            (magic, ver, ln, t_mono, t_real, tag, ifindex, flen,
             direction, stage, acked, dropped, retry, tid, rate, res) = \
                struct.unpack(EVT_FMT, data)
            if magic == 0x52544346:
                self.q.put((direction, stage, tag, acked, dropped, retry))

    def close(self):
        self.stop = True
        self.s.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=100)
    ap.add_argument("--size", type=int, default=60)
    ap.add_argument("--gap", type=float, default=0.0)
    ap.add_argument("--wait", type=float, default=2.0)
    args = ap.parse_args()

    iface, src_mac = pick_iface()
    src = P.mac(src_mac)
    dst = P.mac(ORIN_MAC)
    print(f"iface={iface} src={src_mac} count={args.count} size={args.size}")

    listener = Listener()
    listener.start()

    c = ssh()
    c.exec_command("pkill -f '[r]tc_fb_agent' 2>/dev/null", timeout=10)
    time.sleep(0.5)
    c.exec_command("echo 0 > /sys/kernel/debug/tracing/tracing_on; "
                   "echo 0 > /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable; "
                   "echo > /sys/kernel/debug/tracing/trace", timeout=10)
    c.exec_command("setsid /tmp/rtc_fb_agent --dest 192.168.240.10:9999 "
                   ">/tmp/fb_amsdu.log 2>&1 </dev/null & echo ok", timeout=10)
    time.sleep(0.7)
    c.exec_command("echo 1 > /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable; "
                   "echo 1 > /sys/kernel/debug/tracing/tracing_on", timeout=10)
    time.sleep(0.3)

    payload = b"\x00" * max(0, args.size - 32)
    for tag in range(args.count):
        frame = (dst + src + struct.pack("!H", P.ETH_CTRL) +
                 P.RTCP.pack(b"RTCP", 1, 5, tag, 0) + payload)
        sendp(Ether(frame), iface=iface, verbose=False)
        if args.gap:
            time.sleep(args.gap)

    time.sleep(args.wait)
    c.exec_command("echo 0 > /sys/kernel/debug/tracing/tracing_on; "
                   "echo 0 > /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable; "
                   "pkill -f '[r]tc_fb_agent'", timeout=10)
    c.close()

    enq = set()
    ack_any = set()
    ack_ok = set()
    ack_fail = set()
    deq = set()
    while True:
        try:
            direction, stage, tag, acked, dropped, retry = listener.q.get_nowait()
        except queue.Empty:
            break
        if direction != 0:
            continue
        if stage == 0:
            enq.add(tag)
        elif stage == 1:
            deq.add(tag)
        elif stage == 2:
            ack_any.add(tag)
            (ack_ok if acked else ack_fail).add(tag)
    listener.close()

    sent = set(range(args.count))
    print(f"sent={len(sent)} enq={len(enq)} deq={len(deq)} "
          f"ack_any={len(ack_any)} ack_ok={len(ack_ok)} ack_fail={len(ack_fail)}")
    print(f"enq_missing={sorted(sent - enq)[:10]}... "
          f"ack_missing={sorted(sent - ack_any)[:10]}...")
    if len(enq) == len(sent) and len(ack_any) == len(sent):
        print("RESULT: per-frame ENQ/ACK status (no harmful A-MSDU merge)")
    elif len(enq) == len(sent):
        print("RESULT: ENQ complete but ACK statuses missing -> A-MSDU/batching")
    else:
        print("RESULT: ENQ lost -> trace buffer/agent overload")


if __name__ == "__main__":
    main()
