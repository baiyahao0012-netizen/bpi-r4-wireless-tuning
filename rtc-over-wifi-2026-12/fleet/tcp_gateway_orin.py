#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Orin-side TCP/WebSocket gateway for the non-RTC-MAC control group.

One WebSocket connection carries:
  client -> gateway: binary H.264 access units, JSON questions
  gateway -> client: JSON answer chunks (qid/seq/flags/text)

TCP provides reliability and ordering; there is no application ACK/bitmap or
selective retransmission.  TCP head-of-line blocking is therefore part of the
measurement.
"""

import argparse
import asyncio
import base64
import io
import json
import os
import struct
import sys
import threading
import time

sys.path.insert(0, "/tmp/rtc_demo/pyav_pkgs")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import av
import requests
import websockets
from PIL import Image


class TcpGateway:
    def __init__(self, args):
        self.args = args
        self.decoder = av.CodecContext.create("h264", "r")
        self.frames = {}
        self.order = []
        self.lock = threading.Lock()
        self.send_lock = threading.Lock()
        self.stats = {"video_frames": 0, "video_decoded": 0,
                      "video_errors": 0, "questions": 0,
                      "answer_chunks": 0, "jpeg_bytes": 0}
        self.ledger = (open(args.ledger, "a", encoding="utf-8")
                       if args.ledger else None)

    def log(self, obj):
        if self.ledger:
            self.ledger.write(json.dumps(obj, ensure_ascii=False) + "\n")
            self.ledger.flush()

    def decode_au(self, idx, data):
        t0 = time.time()
        try:
            frames = self.decoder.decode(av.Packet(data))
        except Exception as exc:
            self.stats["video_errors"] += 1
            self.log({"event": "video_error", "idx": idx,
                      "error": str(exc)[:160]})
            return
        if not frames:
            return
        img = frames[-1].to_image()
        with self.lock:
            self.frames[idx] = {"img": img, "jpeg": None, "done": time.time()}
            if idx not in self.order:
                self.order.append(idx)
            while len(self.order) > 8:
                old = self.order.pop(0)
                self.frames.pop(old, None)
        self.stats["video_frames"] += 1
        self.stats["video_decoded"] += 1
        self.log({"event": "video_frame", "idx": idx, "bytes": len(data),
                  "ts": round(time.time(), 3),
                  "decode_ms": round((time.time() - t0) * 1000.0, 2)})

    def get_frame(self, requested):
        with self.lock:
            st = self.frames.get(requested)
            if st is None:
                for i in reversed(self.order):
                    st = self.frames.get(i)
                    if st is not None:
                        requested = i
                        break
            if st is None:
                return None, None, None
            if st["jpeg"] is None:
                buf = io.BytesIO()
                st["img"].save(buf, format="JPEG",
                               quality=self.args.jpeg_quality)
                st["jpeg"] = buf.getvalue()
            return requested, st["jpeg"], (time.time() - st["done"]) * 1000.0

    def answer(self, ws, loop, q):
        qid = int(q.get("qid", 0))
        requested = int(q.get("frame_idx", 0))
        text = q.get("text", "")
        t1 = time.time()
        self.stats["questions"] += 1
        used, jpeg, age = self.get_frame(requested)
        if jpeg is None:
            payload = {"type": "answer", "qid": qid, "seq": 0,
                       "flags": 0x05, "text": "（没有可用画面）",
                       "model_ttft_ms": -1, "used_frame_idx": None,
                       "requested_frame_idx": requested,
                       "frame_age_ms": None, "jpeg_bytes": 0,
                       "jpeg_quality": self.args.jpeg_quality}
            self._send(ws, loop, payload)
            return
        b64 = base64.b64encode(jpeg).decode("ascii")
        payload = {
            "model": self.args.model,
            "messages": [
                {"role": "system", "content": self.args.system_prompt},
                {"role": "user", "content": [
                    {"type": "image_url",
                     "image_url": {"url": "data:image/jpeg;base64," + b64}},
                    {"type": "text", "text": text},
                ]},
            ],
            "max_tokens": self.args.max_tokens,
            "temperature": 0,
            "stream": True,
        }
        url = self.args.vllm.rstrip("/") + "/v1/chat/completions"
        t2 = None
        seq = 0
        out = []
        try:
            resp = requests.post(url, json=payload, stream=True,
                                 timeout=(5, self.args.http_timeout))
            for line in resp.iter_lines(decode_unicode=False):
                if not line or not line.startswith(b"data: "):
                    continue
                data = line[6:].strip()
                if data == b"[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except Exception:
                    continue
                choices = obj.get("choices") or []
                if not choices:
                    continue
                delta = (choices[0].get("delta") or {}).get("content")
                if not delta:
                    continue
                if t2 is None:
                    t2 = time.time_ns()
                flags = 0x01 if seq == 0 else 0x02
                self._send(ws, loop, {
                    "type": "answer", "qid": qid, "seq": seq,
                    "flags": flags, "text": delta,
                    "model_ttft_ms": round((t2 - t1 * 1e9) / 1e6, 1),
                    "used_frame_idx": used,
                    "requested_frame_idx": requested,
                    "frame_age_ms": round(age, 1) if age is not None else None,
                    "jpeg_bytes": len(jpeg),
                    "jpeg_quality": self.args.jpeg_quality,
                })
                out.append(delta)
                seq += 1
        except Exception as exc:
            self.log({"event": "vllm_error", "qid": qid,
                      "error": str(exc)[:200]})
            self._send(ws, loop, {
                "type": "answer", "qid": qid, "seq": seq, "flags": 0x05,
                "text": "（推理失败）", "model_ttft_ms": -1,
                "used_frame_idx": used, "requested_frame_idx": requested,
                "frame_age_ms": round(age, 1) if age is not None else None,
                "jpeg_bytes": len(jpeg), "jpeg_quality": self.args.jpeg_quality})
            return
        self._send(ws, loop, {
            "type": "answer", "qid": qid, "seq": seq, "flags": 0x04,
            "text": "", "model_ttft_ms": -1, "used_frame_idx": used,
            "requested_frame_idx": requested,
            "frame_age_ms": round(age, 1) if age is not None else None,
            "jpeg_bytes": len(jpeg), "jpeg_quality": self.args.jpeg_quality})
        answer = "".join(out)
        self.log({"event": "answer", "qid": qid, "chunks": seq,
                  "ts": round(time.time(), 3),
                  "model_ttft_ms": round((t2 - t1 * 1e9) / 1e6, 1)
                  if t2 else -1,
                  "used_frame_idx": used, "requested_frame_idx": requested,
                  "frame_age_ms": round(age, 1) if age is not None else None,
                  "jpeg_bytes": len(jpeg), "text": answer})

    def _send(self, ws, loop, payload):
        data = json.dumps(payload, ensure_ascii=False)
        with self.send_lock:
            try:
                asyncio.run_coroutine_threadsafe(ws.send(data), loop).result(10)
                self.stats["answer_chunks"] += 1
            except Exception as exc:
                self.log({"event": "send_error", "error": str(exc)[:160]})

    async def handler(self, ws, path=None):
        loop = asyncio.get_running_loop()
        print("tcp gateway client connected", flush=True)
        self.log({"event": "connect", "ts": round(time.time(), 3)})
        async for msg in ws:
            if isinstance(msg, (bytes, bytearray)):
                if len(msg) < 12:
                    continue
                idx, pts = struct.unpack("!IQ", msg[:12])
                self.decode_au(int(idx), bytes(msg[12:]))
            else:
                try:
                    q = json.loads(msg)
                except Exception:
                    continue
                if q.get("type") == "question":
                    threading.Thread(target=self.answer,
                                     args=(ws, loop, q), daemon=True).start()
        self.log({"event": "disconnect", "ts": round(time.time(), 3)})
        print("tcp gateway client disconnected", flush=True)

    async def main(self):
        print(f"tcp gateway ws://0.0.0.0:{self.args.port} "
              f"vLLM {self.args.vllm} model {self.args.model}", flush=True)
        async with websockets.serve(self.handler, "0.0.0.0",
                                    self.args.port, max_size=None):
            await asyncio.Future()


def main():
    ap = argparse.ArgumentParser()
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
    ap.add_argument("--ledger", default="/tmp/rtc_tcp_gateway_ledger.jsonl")
    args = ap.parse_args()
    gw = TcpGateway(args)
    try:
        asyncio.run(gw.main())
    except KeyboardInterrupt:
        pass
    finally:
        print("stats:", gw.stats, flush=True)


if __name__ == "__main__":
    main()
