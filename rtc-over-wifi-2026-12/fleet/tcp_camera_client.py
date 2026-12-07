#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Laptop-side TCP/WebSocket control client (no RTC over MAC).

Video H.264 access units and questions are sent over one WebSocket; answers
stream back as JSON.  TCP provides reliability/ordering; there is no app ACK,
bitmap or selective retransmission, so TCP HOL is part of the result.
"""

import argparse
import asyncio
from fractions import Fraction
import json
import os
import struct
import sys
import time

import av
import cv2
import numpy as np
import websockets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rtc_camera_client import load_questions, make_prompt, extract_answer, percentile


def make_encoder(width, height, fps, bitrate_kbps, gop):
    fps_int = max(1, int(round(fps)))
    enc_w = int(width) & ~1
    enc_h = int(height) & ~1
    enc = av.CodecContext.create("libx264", "w")
    enc.width = enc_w
    enc.height = enc_h
    enc.pix_fmt = "yuv420p"
    enc.time_base = Fraction(1, fps_int)
    enc.framerate = Fraction(fps_int, 1)
    enc.bit_rate = int(bitrate_kbps) * 1000
    enc.options = {
        "preset": "veryfast",
        "tune": "zerolatency",
        "g": str(max(1, int(gop))),
        "bf": "0",
        "x264-params": (f"keyint={max(1, int(gop))}:"
                        f"min-keyint={max(1, int(gop))}:"
                        f"scenecut=0:repeat-headers=1"),
    }
    enc.open()
    return enc


class TcpWebSocketClient:
    def __init__(self, args):
        self.args = args
        self.cap = cv2.VideoCapture(args.video)
        if not self.cap.isOpened():
            raise SystemExit(f"video {args.video} not available")
        self.source_fps = float(self.cap.get(cv2.CAP_PROP_FPS) or 25.0)
        self.source_w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1280)
        self.source_h = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 720)
        self.encoder = make_encoder(self.source_w, self.source_h,
                                    self.source_fps, args.target_bitrate,
                                    args.gop)
        self.enc_pts = 0
        self.frame_idx = 0
        self.latest_idx = None
        self.qid = 0
        self.qinfo = {}
        self.stop = False
        self.stats = {"frames": 0, "video_bytes": 0, "questions": 0,
                      "answers": 0, "ttft": [], "itl": [],
                      "answered": 0, "correct": 0, "format_ok": 0,
                      "send_block_ms": [], "answers_final": []}
        self.timeline = []
        self.dataset_questions = 0
        self.ws = None
        self.t_start_epoch = None
        self.t_end_epoch = None

    async def run(self):
        url = f"ws://{self.args.host}:{self.args.port}"
        print(f"[tcp] {url} video={self.args.video} "
              f"adaptive=False codec=h264", flush=True)
        async with websockets.connect(url, max_size=None,
                                      ping_interval=None) as ws:
            self.ws = ws
            reader = asyncio.create_task(self._reader())
            try:
                await self._dataset()
            finally:
                reader.cancel()
                try:
                    await reader
                except (asyncio.CancelledError, Exception):
                    pass
        self._finish()

    async def _reader(self):
        try:
            async for msg in self.ws:
                if isinstance(msg, str):
                    self._on_answer(json.loads(msg))
        except Exception as exc:
            if not self.stop:
                print(f"[tcp] reader stopped: {exc}", flush=True)

    def _on_answer(self, p):
        if p.get("type") != "answer":
            return
        qid = int(p.get("qid", 0))
        info = self.qinfo.get(qid)
        if info is None:
            return
        seq = int(p.get("seq", 0))
        flags = int(p.get("flags", 0))
        text = p.get("text", "")
        now = time.perf_counter_ns()
        if info["first"] is None:
            info["first"] = now
            ttft = (now - info["t0"]) / 1e6
            self.stats["ttft"].append(ttft)
            print(f"[qid {qid}] TTFT {ttft:.1f} ms", flush=True)
        if info["last"] is not None:
            self.stats["itl"].append((now - info["last"]) / 1e6)
        info["last"] = now
        info["chunks"] += 1
        if text:
            info["texts"][seq] = text
        self.stats["answers"] += 1
        if flags & 0x04:
            full = "".join(info["texts"][i] for i in sorted(info["texts"]))
            answer = extract_answer(full)
            gt = info.get("ground_truth")
            correct = bool(answer and gt and answer == gt)
            info["answer"] = answer
            info["correct"] = correct
            self.stats["answered"] += 1
            if answer:
                self.stats["format_ok"] += 1
            if correct:
                self.stats["correct"] += 1
            self.stats["answers_final"].append({
                "qid": qid, "question_id": info.get("question_id"),
                "ground_truth": gt, "answer": answer, "correct": correct,
                "ttft_ms": round((info["first"] - info["t0"]) / 1e6, 1)
                if info["first"] else None,
                "chunks": info["chunks"], "frame_idx": info.get("idx"),
                "model_ttft_ms": p.get("model_ttft_ms"),
                "used_frame_idx": p.get("used_frame_idx"),
                "requested_frame_idx": p.get("requested_frame_idx"),
                "frame_age_ms": p.get("frame_age_ms"),
                "jpeg_bytes": p.get("jpeg_bytes"),
            })
            print(f"[qid {qid}] {full}", flush=True)
            if gt:
                print(f"[qid {qid}] ground_truth={gt} answer={answer} "
                      f"correct={correct}", flush=True)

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
        pts = int((self.enc_pts - 1) * 1e6 / max(1.0, self.source_fps))
        payload = struct.pack("!IQ", idx, pts) + au
        t0 = time.perf_counter()
        await self.ws.send(payload)
        self.stats["send_block_ms"].append(
            (time.perf_counter() - t0) * 1000.0)
        self.latest_idx = idx
        self.stats["frames"] += 1
        self.stats["video_bytes"] += len(au)

    async def _ask(self, text, meta):
        if self.latest_idx is None:
            return
        self.qid += 1
        qid = self.qid
        t0 = time.perf_counter_ns()
        payload = {
            "type": "question", "qid": qid, "frame_idx": self.latest_idx,
            "text": text,
        }
        await self.ws.send(json.dumps(payload))
        self.qinfo[qid] = {
            "t0": t0, "first": None, "last": None, "chunks": 0,
            "texts": {}, "idx": self.latest_idx,
            "question_id": meta.get("question_id"),
            "ground_truth": meta.get("ground_truth"),
        }
        self.stats["questions"] += 1
        print(f"[qid {qid}] ask (frame {self.latest_idx}): "
              f"{text[:120]!r}", flush=True)

    async def _dataset(self):
        questions = load_questions(self.args.questions, self.args.sample,
                                   self.args.max_questions)
        if not questions:
            raise SystemExit("no questions loaded")
        self.dataset_questions = len(questions)
        print(f"[dataset] {len(questions)} questions fps={self.source_fps}",
              flush=True)
        start = time.monotonic()
        self.t_start_epoch = time.time()
        frame_no = 0
        next_q = 0
        next_sample = start + 1.0
        last_sample = (0, 0)
        last_q_time = questions[-1]["time_s"]
        stop_after = last_q_time + self.args.timeout
        if self.args.duration > 0:
            stop_after = min(stop_after, self.args.duration)
        try:
            while not self.stop:
                ok, bgr = self.cap.read()
                if not ok:
                    break
                video_time = frame_no / max(1e-9, self.source_fps)
                frame_no += 1
                due = start + video_time
                now = time.monotonic()
                if now < due:
                    await asyncio.sleep(min(0.05, due - now))
                await self._send_frame(bgr)
                while (next_q < len(questions)
                       and video_time >= questions[next_q]["time_s"]):
                    q = questions[next_q]
                    await self._ask(make_prompt(q), {
                        "question_id": q["id"],
                        "ground_truth": q["answer"],
                    })
                    next_q += 1
                now = time.monotonic()
                if now >= next_sample:
                    cur = (self.stats["frames"], self.stats["video_bytes"])
                    self.timeline.append({
                        "t": round(now - start, 2),
                        "fps": cur[0] - last_sample[0],
                        "kbps": round((cur[1] - last_sample[1]) * 8.0 / 1000.0, 1),
                        "target_kbps": self.args.target_bitrate,
                    })
                    last_sample = cur
                    next_sample += 1.0
                if now - start > stop_after:
                    break
        except KeyboardInterrupt:
            pass
        self.t_end_epoch = time.time()
        end = time.monotonic() + self.args.timeout
        while time.monotonic() < end and not self.stop:
            await asyncio.sleep(0.05)

    def _finish(self):
        self.stop = True
        self.cap.release()
        out = {
            "label": self.args.label,
            "transport": "tcp-websocket",
            "video": self.args.video,
            "source_fps": self.source_fps,
            "source_w": self.source_w,
            "source_h": self.source_h,
            "dataset_questions": self.dataset_questions,
            "target_kbps": self.args.target_bitrate,
            "t_start_epoch": self.t_start_epoch,
            "t_end_epoch": self.t_end_epoch,
            "video_codec": "h264",
            "h264_gop": self.args.gop,
            "obss_expected": self.args.obss_note or None,
            "stats": self.stats,
            "timeline": self.timeline,
        }
        if self.args.output:
            with open(self.args.output, "w", encoding="utf-8") as fh:
                json.dump(out, fh, ensure_ascii=False, indent=2)
            print(f"[out] {self.args.output}", flush=True)
        s = self.stats
        print("stats:", {k: v for k, v in s.items()
                          if k not in ("ttft", "itl", "answers_final",
                                       "send_block_ms")}, flush=True)
        if s["ttft"]:
            print(f"TTFT p50={percentile(s['ttft'],50):.1f}ms "
                  f"n={len(s['ttft'])}", flush=True)
        if s["itl"]:
            print(f"ITL p50={percentile(s['itl'],50):.2f}ms "
                  f"n={len(s['itl'])}", flush=True)
        if s["send_block_ms"]:
            print(f"send_block p50={percentile(s['send_block_ms'],50):.2f}ms "
                  f"p95={percentile(s['send_block_ms'],95):.2f}ms "
                  f"max={max(s['send_block_ms']):.2f}ms", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.240.20")
    ap.add_argument("--port", type=int, default=8765)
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
    ap.add_argument("--output", default=None)
    args = ap.parse_args()
    asyncio.run(TcpWebSocketClient(args).run())


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    main()
