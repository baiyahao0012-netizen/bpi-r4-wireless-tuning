#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Response-direction test: Orin sends 0x88B6 frames to the laptop and uses
OW3 RX events (via rtc_fb_agent) as the end-to-end confirmation.

No OW1 5G ACK is used; this is the partial response direction:
  Orin -> OW1 -> 5G -> OW2 -> 2.4G -> OW3 -> laptop
  OW3 agent reports RX (tag) to Orin over UDP.

Run on Orin:
    python3 rtc_orin_send.py --count 20 --interval 0.02 --skip-every 10
"""

import argparse
import queue
import socket
import struct
import threading
import time

from rtc_state import ReliableSender

FMT = "<IHHQQIIHBBBBBBHH"
STAGES = {0: "ENQ", 1: "DEQ", 2: "ACK", 3: "RX"}


class Listener(threading.Thread):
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
                data, addr = self.sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(data) < struct.calcsize(FMT):
                continue
            (magic, ver, ln, t_mono, t_real, tag, ifindex, flen,
             direction, stage, acked, dropped, retry, tid, rate, res) = struct.unpack(FMT, data)
            if magic != 0x52544346:
                continue
            self.q.put({
                "tag": tag, "dir": direction, "stage": stage, "len": flen,
                "acked": acked, "dropped": dropped, "retry": retry,
            })

    def close(self):
        self.stop = True
        self.sock.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iface", default="eno1")
    ap.add_argument("--src", default="4c:bb:47:4c:5f:34")
    ap.add_argument("--dst", default="40:c2:ba:52:70:95")
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--interval", type=float, default=0.02)
    ap.add_argument("--skip-every", type=int, default=0)
    ap.add_argument("--wait", type=float, default=2.0)
    ap.add_argument("--port", type=int, default=9999)
    args = ap.parse_args()

    src = bytes.fromhex(args.src.replace(":", ""))
    dst = bytes.fromhex(args.dst.replace(":", ""))
    eth = struct.pack("!6s6sH", dst, src, 0x88B6)

    sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
    sock.bind((args.iface, 0))

    listener = Listener(args.port)
    listener.start()

    sender = ReliableSender(require_e2e=True, send_timeout=0.080, e2e_timeout=0.300)

    payload = b"orin-answer" + b"\x00" * 80

    def transmit(tag):
        hdr = struct.pack("!4sBBIQBB", b"RTCP", 1, 3, tag, time.time_ns(), 0, 0)
        sock.send(eth + hdr + payload)

    try:
        for tag in range(args.count):
            sender.send(tag, 1, b"x")
            if args.skip_every and tag % args.skip_every == 0:
                print(f"tag={tag} SKIP", flush=True)
            else:
                transmit(tag)

            while True:
                try:
                    evt = listener.q.get_nowait()
                except queue.Empty:
                    break
                sender.on_event(evt)
                if evt["stage"] == 3:
                    print(f"tag={evt['tag']} RX", flush=True)

            for t in sender.poll():
                print(f"RETX tag={t} attempts={sender.records[t].attempts}", flush=True)
                transmit(t)
            time.sleep(args.interval)

        end = time.time() + args.wait
        while time.time() < end:
            try:
                sender.on_event(listener.q.get_nowait())
            except queue.Empty:
                pass
            for t in sender.poll():
                print(f"RETX tag={t} attempts={sender.records[t].attempts}", flush=True)
                transmit(t)
            time.sleep(0.01)
    finally:
        listener.close()
        sock.close()

    print("stats:", sender.stats, flush=True)
    done = sum(1 for r in sender.records.values() if r.state.value == "done")
    print(f"done={done}/{args.count}", flush=True)


if __name__ == "__main__":
    main()
