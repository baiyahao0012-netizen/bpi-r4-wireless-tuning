#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Orin gateway for the simulation baseline: UDP video + WebSocket/TCP text.

Video: H.264 access units fragmented into UDP datagrams (frame_idx, frag_idx,
frag_total, payload).  No application ACK/RTX; UDP loss is visible as incomplete
frames.
Text: WebSocket/TCP JSON questions and streaming answers.
"""

import argparse
import asyncio
import os
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, "/tmp/rtc_demo/pyav_pkgs")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import websockets

from tcp_gateway_orin import TcpGateway
from rtc_video_udp import RtcVideoReceiverUdp


class UdpGateway(TcpGateway):
    def __init__(self, args):
        super().__init__(args)
        self.video_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.video_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.video_sock.bind(("0.0.0.0", args.video_port))
        self.video_sock.settimeout(0.5)
        self.udp_frames = {}
        self.udp_lock = threading.Lock()
        self.stats["udp_packets"] = 0
        self.stats["udp_incomplete"] = 0
        self.rtc_rx = None
        if getattr(args, "rtc_video", True):
            # Same RTC stack as the L2 gateway, transported over UDP
            # (sim SOTA arm): FEC recovery, bitmap/PTO, encode deadline.
            self.rtc_rx = RtcVideoReceiverUdp(
                self.video_sock, self.stats,
                deadline_ms=getattr(args, "video_deadline_ms", 100.0),
                on_au=self.decode_au)

    def udp_loop(self):
        print(f"udp video :{self.args.video_port}", flush=True)
        while True:
            try:
                data, addr = self.video_sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(data) < 8:
                continue
            idx, fi, ft = struct.unpack("!IHH", data[:8])
            payload = data[8:]
            with self.udp_lock:
                st = self.udp_frames.get(idx)
                if st is None:
                    st = {"total": ft, "parts": {}, "first": time.time()}
                    self.udp_frames[idx] = st
                st["parts"][fi] = payload
                self.stats["udp_packets"] += 1
                if len(st["parts"]) == st["total"]:
                    au = b"".join(st["parts"][i]
                                   for i in sorted(st["parts"]))
                    self.udp_frames.pop(idx, None)
                    self.decode_au(idx, au)
                else:
                    # drop old incomplete frames
                    if len(self.udp_frames) > 128:
                        old = min(self.udp_frames)
                        self.udp_frames.pop(old, None)
                        self.stats["udp_incomplete"] += 1

    async def handler(self, ws, path=None):
        loop = asyncio.get_running_loop()
        print("udp/ws gateway text client connected", flush=True)
        self.log({"event": "connect", "ts": round(time.time(), 3)})
        async for msg in ws:
            if not isinstance(msg, str):
                continue
            try:
                q = __import__("json").loads(msg)
            except Exception:
                continue
            if q.get("type") == "question":
                threading.Thread(target=self.answer,
                                 args=(ws, loop, q), daemon=True).start()
        self.log({"event": "disconnect", "ts": round(time.time(), 3)})
        print("udp/ws gateway text client disconnected", flush=True)

    async def main(self):
        if self.rtc_rx is not None:
            self.rtc_rx.start()
        else:
            threading.Thread(target=self.udp_loop, daemon=True).start()
        print(f"udp/ws gateway udp:{self.args.video_port} "
              f"ws://0.0.0.0:{self.args.port} vLLM {self.args.vllm}",
              flush=True)
        async with websockets.serve(self.handler, "0.0.0.0",
                                    self.args.port, max_size=None):
            await asyncio.Future()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video-port", type=int, default=9998)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--model", default="qwen2.5-vl-3b-instruct")
    ap.add_argument("--vllm", default="http://127.0.0.1:8000")
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--jpeg-quality", type=int, default=85)
    ap.add_argument("--http-timeout", type=float, default=120.0)
    ap.add_argument("--system-prompt", default=(
        "You are a multiple-choice visual question answering system. "
        "Always begin your response with exactly 'Answer: X' on its own line, "
        "where X is one of A, B, C, or D. Do not write anything before that "
        "line and never omit it. After the answer line, briefly explain your "
        "reasoning based on the image."
    ))
    ap.add_argument("--ledger", default="/tmp/rtc_udp_gateway_ledger.jsonl")
    ap.add_argument("--video-deadline-ms", type=float, default=100.0)
    ap.add_argument("--rtc-video", dest="rtc_video", action="store_true",
                    default=True,
                    help="RTC stack over UDP (FEC/bitmap/PTO), sim SOTA arm")
    ap.add_argument("--plain-video", dest="rtc_video", action="store_false",
                    help="legacy bare fragment reassembly, no FEC/ACK")
    args = ap.parse_args()
    gw = UdpGateway(args)
    try:
        asyncio.run(gw.main())
    except KeyboardInterrupt:
        pass
    finally:
        print("stats:", gw.stats, flush=True)


if __name__ == "__main__":
    main()
