#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Live integration test: RTC frames + OW3 wifi_dscp feedback + state machine.

It sends tagged 0x88B5 frames from the laptop to the Orin l2echo over the
real RTC path, receives rtc_fb_agent events from OW3 over UDP, and drives
fleet/rtc_state.ReliableSender.

Run on the laptop (Scapy/Npcap + paramiko):

    python rtc_live_test.py --count 50 --interval 0.02 --skip-every 10

--skip-every N deliberately does not transmit every Nth tag, to exercise the
timeout-driven retransmission path.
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
from scapy.all import Ether, Raw, sendp
from scapy.arch.windows import get_windows_if_list

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rtc_state import ReliableSender

OW3 = "192.168.240.13"
KEY = os.path.expanduser("~/.ssh/id_ed25519_rtc_fleet")
ORIN_MAC = "4c:bb:47:4c:5f:34"
LAPTOP_IP = "192.168.240.10"
ETH_REQ = 0x88B5
FMT = "<IHHQQIIHBBBBBBHH"
STAGES = {0: "ENQ", 1: "DEQ", 2: "ACK", 3: "RX"}


def pick_iface():
    for w in get_windows_if_list():
        desc = (w.get("description") or "").lower()
        if "realtek pcie gbe" in desc or "intel(r) ethernet" in desc:
            return r"\Device\NPF_" + w["guid"], w.get("mac")
    raise SystemExit("no wired Ethernet interface found")


def make_frame(dst_mac, src_mac, tag, payload=None):
    if payload is None:
        payload = b"rtc-live-test" + b"\x00" * 80  # avoid runt frames
    hdr = struct.pack("!4sBBIQ", b"RTCP", 1, 1, tag, time.perf_counter_ns())
    return Ether(dst=dst_mac, src=src_mac, type=ETH_REQ) / Raw(hdr + payload)


class EventListener(threading.Thread):
    def __init__(self, port=9999):
        super().__init__(daemon=True)
        self.q = queue.Queue()
        self.stop = False
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", port))
        self.sock.settimeout(0.5)

    def run(self):
        while not self.stop:
            try:
                data, _ = self.sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                if self.stop:
                    break
                raise
            if len(data) < struct.calcsize(FMT):
                continue
            (magic, ver, ln, t_mono, t_real, tag, ifindex, flen,
             direction, stage, acked, dropped, retry, tid, rate, res) = struct.unpack(FMT, data)
            if magic != 0x52544346:
                continue
            self.q.put({
                "t_mono": t_mono, "t_real": t_real, "tag": tag,
                "dir": direction, "stage": stage, "len": flen,
                "acked": acked, "dropped": dropped, "retry": retry,
            })

    def close(self):
        self.stop = True
        self.sock.close()


def ssh_ow3():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(OW3, username="root", key_filename=KEY, timeout=8,
              banner_timeout=8, auth_timeout=8, allow_agent=False,
              look_for_keys=False)
    return c


def ow3_start(c):
    c.exec_command("echo 0 > /sys/kernel/debug/tracing/tracing_on; "
                   "echo 0 > /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable; "
                   "echo > /sys/kernel/debug/tracing/trace; "
                   "pkill -f rtc_fb_agent 2>/dev/null; rm -f /tmp/fb_live.log; sleep 0.3; "
                   "setsid /tmp/rtc_fb_agent --verbose --role ow3 "
                   "--filter1 all --dest 192.168.240.10:9999 "
                   ">/tmp/fb_live.log 2>&1 </dev/null & echo ok", timeout=10)
    time.sleep(0.7)
    c.exec_command("echo 1 > /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable; "
                   "echo 1 > /sys/kernel/debug/tracing/tracing_on", timeout=10)


def ow3_stop(c):
    c.exec_command("echo 0 > /sys/kernel/debug/tracing/tracing_on; "
                   "echo 0 > /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable; "
                   "pkill -f rtc_fb_agent", timeout=10)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=50)
    ap.add_argument("--interval", type=float, default=0.02)
    ap.add_argument("--skip-every", type=int, default=0,
                    help="do not transmit tags divisible by this value")
    ap.add_argument("--wait", type=float, default=2.0)
    args = ap.parse_args()

    iface, src_mac = pick_iface()
    print(f"iface={iface} src={src_mac}")

    listener = EventListener()
    listener.start()

    ow3 = ssh_ow3()
    ow3_start(ow3)
    time.sleep(0.5)

    sender = ReliableSender(require_e2e=True, send_timeout=0.080, e2e_timeout=0.300)
    sent_frames = {}

    def transmit(tag):
        pkt = make_frame(ORIN_MAC, src_mac, tag)
        sendp(pkt, iface=iface, verbose=False)
        sent_frames[tag] = pkt

    try:
        for tag in range(args.count):
            sender.send(tag, 0, b"x")
            if args.skip_every and tag % args.skip_every == 0:
                print(f"tag={tag} SKIP (simulated local drop)")
            else:
                transmit(tag)

            # process events + timers
            while True:
                try:
                    evt = listener.q.get_nowait()
                except queue.Empty:
                    break
                before = sender.records.get(evt["tag"])
                sender.on_event(evt)
                if evt["stage"] in (2, 3) and before is not None:
                    print(f"tag={evt['tag']} {STAGES[evt['stage']]} "
                          f"acked={evt['acked']} dropped={evt['dropped']} "
                          f"retry={evt['retry']}")

            for tag2 in sender.poll():
                print(f"RETX tag={tag2} attempts={sender.records[tag2].attempts}")
                transmit(tag2)

            time.sleep(args.interval)

        # drain
        end = time.time() + args.wait
        while time.time() < end:
            try:
                evt = listener.q.get_nowait()
                sender.on_event(evt)
            except queue.Empty:
                pass
            for tag2 in sender.poll():
                print(f"RETX tag={tag2} attempts={sender.records[tag2].attempts}")
                transmit(tag2)
            time.sleep(0.01)
    finally:
        ow3_stop(ow3)
        ow3.close()
        listener.close()

    print("\n===== state =====")
    print("stats:", sender.stats)
    done = sum(1 for r in sender.records.values() if r.state.value == "done")
    print(f"done={done}/{args.count} records={len(sender.records)}")


if __name__ == "__main__":
    main()
