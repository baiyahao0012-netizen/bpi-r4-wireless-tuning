#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Simulation-baseline client: UDP video + WebSocket/TCP text.

Video: H.264 access units fragmented into UDP datagrams (no app ACK/RTX).
Text: questions and streaming answers over WebSocket/TCP.
"""

import argparse
import asyncio
import os
import socket
import struct
import sys
import time

import av
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tcp_camera_client import TcpWebSocketClient
from rtc_video_udp import RtcVideoSenderUdp


class UdpVideoTcpTextClient(TcpWebSocketClient):
    def __init__(self, args):
        super().__init__(args)
        self.video_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.video_sock.bind(("0.0.0.0", 0))
        # Simulation rtc-video-ac="vi": mark the video path AC_VI (the DSCP
        # also lets OW3's ingress filter select the VI band on the air hop).
        try:
            self.video_sock.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, 0xB8)
        except OSError:
            pass
        self.video_addr = (args.host, args.video_port)
        self.stats["video_packets"] = 0
        self.stats["video_frames_sent"] = 0
        self.stats["frags"] = 0
        self.rtc = None
        if getattr(args, "rtc_video", True):
            # Full RTC stack over UDP (sim SOTA arm): FEC + bitmap + PTO.
            self.rtc = RtcVideoSenderUdp(
                self.video_sock, self.stats,
                fec_group=args.fec_group, fec_count=args.fec_count,
                pto_ms=args.video_pto_ms,
                pto_interval_ms=args.video_pto_interval_ms,
                pto_max_rounds=args.video_pto_max_rounds,
                max_rounds=args.video_max_rounds)
            self.rtc.set_peer(self.video_addr)
            self.rtc.start()

    async def _send_frame(self, bgr):
        try:
            frame = av.VideoFrame.from_ndarray(
                np.ascontiguousarray(bgr), format="bgr24")
            frame = frame.reformat(width=self.encoder.width,
                                   height=self.encoder.height,
                                   format="yuv420p")
            frame.pts = self.enc_pts
            frame.time_base = self.encoder.time_base
            self.enc_pts += 1
            packets = self.encoder.encode(frame)
        except Exception as exc:
            print(f"h264 encode error: {exc}", flush=True)
            return
        if not packets:
            return
        au = b"".join(bytes(p) for p in packets)
        if not au:
            return
        self.frame_idx += 1
        idx = self.frame_idx & 0xFFFF
        if self.rtc is not None:
            t0 = time.perf_counter()
            self.rtc.send_frame(
                au, pts_us=int((self.enc_pts - 1) * 1e6 /
                               max(1.0, getattr(self, 'source_fps', 0) or 25.0)))
            self.stats["send_block_ms"].append(
                (time.perf_counter() - t0) * 1000.0)
            self.latest_idx = idx
            return
        payload = 1400
        total = (len(au) + payload - 1) // payload
        if total > 2048:
            return
        t0 = time.perf_counter()
        for fi in range(total):
            chunk = au[fi * payload:(fi + 1) * payload]
            pkt = struct.pack("!IHH", idx, fi, total) + chunk
            self.video_sock.sendto(pkt, self.video_addr)
            self.stats["video_packets"] += 1
        self.stats["send_block_ms"].append(
            (time.perf_counter() - t0) * 1000.0)
        self.latest_idx = idx
        self.stats["frames"] += 1
        self.stats["video_frames_sent"] += 1
        self.stats["frags"] += total
        self.stats["video_bytes"] += len(au)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.240.20")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--video-port", type=int, default=9998)
    ap.add_argument("--video", required=True)
    ap.add_argument("--questions", required=True)
    ap.add_argument("--sample", type=int, default=1)
    ap.add_argument("--max-questions", type=int, default=0)
    ap.add_argument("--duration", type=float, default=0.0)
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--target-bitrate", type=int, default=6000)
    ap.add_argument("--gop", type=int, default=50)
    ap.add_argument("--label", default="")
    ap.add_argument("--obss-note", default="")
    ap.add_argument("--rtc-video", dest="rtc_video", action="store_true",
                    default=True,
                    help="carry video with the full RTC stack (FEC/bitmap/"
                         "PTO/RTX over UDP), matching the sim SOTA arm "
                         "(default)")
    ap.add_argument("--plain-video", dest="rtc_video", action="store_false",
                    help="legacy bare UDP fragments without FEC/ACK/RTX")
    ap.add_argument("--fec-group", type=int, default=10)
    ap.add_argument("--fec-count", type=int, default=1)
    ap.add_argument("--video-pto-ms", type=float, default=50.0)
    ap.add_argument("--video-pto-interval-ms", type=float, default=15.0)
    ap.add_argument("--video-pto-max-rounds", type=int, default=2)
    ap.add_argument("--video-max-rounds", type=int, default=3)
    ap.add_argument("--output", default=None)
    args = ap.parse_args()
    asyncio.run(UdpVideoTcpTextClient(args).run())


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    main()
