#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Orin-side RTC gateway: video reassembly + vLLM Q&A + reliable answers.

Runs on Orin (Linux, AF_PACKET), sends/receives only raw EtherType frames on
eno1.  vLLM is called on 127.0.0.1:8000, never over the Wi-Fi/network.
"""

import argparse
import base64
import io
import json
import os
import queue
import socket
import statistics
import collections
import struct
import sys
import threading
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# PyAV is copied from the vLLM container (same aarch64/Python 3.10):
#   /opt/venv/lib/python3.10/site-packages/{av,av.libs}
try:
    import av
except ImportError:
    sys.path.insert(0, "/tmp/rtc_demo/pyav_pkgs")
    import av
from PIL import Image

import rtc_proto as P
from reliable import ReliableBuffer
from rtc_fb_events import (ROLE_OW1_5G, ROLE_OW2_AP, ROLE_UNKNOWN,
                           STAGE_ACK, STAGE_DEQ, STAGE_ENQ,
                           parse as parse_fb_event,
                           parse_heartbeat as parse_fb_heartbeat)
from fb_receiver import FeedbackReceiver


def now_ns():
    return time.time_ns()


class Gateway:
    def __init__(self, args):
        self.args = args
        self.src = P.mac(args.src_mac)
        self.dst = P.mac(args.laptop_mac)
        self.frames = {}
        self.frame_order = []
        self.frame_lock = threading.Lock()
        self.decoder = av.CodecContext.create("h264", "r")
        self.qstate = {}
        self.answer_frames = {}
        self.q_lock = threading.Lock()
        self.stop = False
        self._deadline_timer = None
        self._skew_samples = collections.deque(maxlen=64)
        self.stats = {"video_frames": 0, "video_incomplete": 0,
                      "video_frags": 0, "video_bytes": 0,
                      "video_decoded": 0, "frame_acks": 0,
                      "video_fec_pkts": 0, "video_fec_recovered": 0, "video_decode_errors": 0,
                      "video_ack_rounds": 0, "video_dup_frags": 0,
                      "video_expired": 0, "video_late_dropped": 0,
                      "video_deadline_encode_base": 0,
                      "video_deadline_arrival_base": 0,
                      "video_ack_req_served": 0, "video_ack_req_missed": 0,
                      "video_ack_dropped": 0,
                      "fb_dropped": 0, "fb_heartbeats": 0,
                      "questions": 0, "answers": 0, "dup_questions": 0,
                      "rx_events": 0, "empty": 0,
                      "mac5g_acked": 0, "mac5g_failed": 0,
                      "ap_mac_acked": 0, "ap_mac_failed": 0,
                      "ap_mac_dropped": 0, "ap_mac_retx": 0}
        self.ledger = open(args.ledger, "a", encoding="utf-8") if args.ledger else None

        self.sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW,
                                  socket.htons(3))
        self.sock.bind((args.iface, 0))
        self.sock.settimeout(0.02)

        # Simulation-aligned text buffer: depth 64, 8 resends after the
        # initial transmission (max_sends = 1 + 8 = 9).
        self.buf = ReliableBuffer(depth=64, rto_ms=args.rto_ms, max_sends=9,
                                  on_send=self._send_answer_frame,
                                  ledger_path=args.answer_ledger,
                                  mac_reliable=args.text_mac_reliable,
                                  watchdog_ms=args.text_watchdog_ms)

        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.udp.bind(("0.0.0.0", args.port))
        self.udp.settimeout(0.5)
        # AP-side ENQ/DEQ timestamps are used only for queue-delay telemetry;
        # they are cleared on the matching ACK.  Keep the map bounded.
        self.ap_enq = {}
        self.ap_deq = {}
        self.mac_feedback = getattr(args, "mac_feedback", True)
        if getattr(args, "text_mac_reliable", True) and not self.mac_feedback:
            print("WARNING: --text-mac-reliable 需要 MAC 反馈；"
                  "--no-mac-feedback 下只会触发看门狗重发", flush=True)
        # Do not filter MAC events by t_real: OW2/OW1 clocks may be unsynced
        # after a reflash.  Duplicates/reordering are handled by event seq.
        self.fb_receiver = FeedbackReceiver(max_age_ms=0.0)
        threading.Thread(target=self._udp_loop, daemon=True).start()

    # ---- output --------------------------------------------------------
    def _send_answer_frame(self, key, frame):
        try:
            self.sock.send(frame)
            self.stats["answers"] += 1
        except Exception as exc:
            print("send answer error:", exc, flush=True)

    def _log(self, obj):
        if self.ledger:
            self.ledger.write(json.dumps(obj, ensure_ascii=False) + "\n")
            self.ledger.flush()

    # ---- video ---------------------------------------------------------
    def _decode_au(self, data):
        """Decode one H.264 access unit; keep the newest decoded PIL frame."""
        try:
            frames = self.decoder.decode(av.Packet(data))
        except Exception as exc:
            self.stats["video_decode_errors"] += 1
            self._log({"event": "video_decode_error",
                       "error": str(exc)[:160]})
            return None
        if not frames:
            return None
        try:
            return frames[-1].to_image()
        except Exception as exc:
            self.stats["video_decode_errors"] += 1
            self._log({"event": "video_decode_error",
                       "error": f"to_image: {str(exc)[:140]}"})
            return None

    def _jpeg_locked(self, st):
        if "jpeg" not in st:
            buf = io.BytesIO()
            st["image"].save(buf, format="JPEG",
                             quality=self.args.jpeg_quality)
            st["jpeg"] = buf.getvalue()
        return st["jpeg"]

    def _on_video(self, p):
        idx = p["frame_idx"]
        fi = p["frag_idx"]
        with self.frame_lock:
            st = self.frames.get(idx)
            if st is None:
                now_m = time.monotonic()
                dl = self._video_deadline_from_send(p.get("t_send"), now_m)
                st = {"total": p["frag_total"], "parts": {}, "pts": p["pts_us"],
                      "first": time.time(), "first_mono": now_m,
                      "deadline_mono": dl,
                      "ack_rounds": 0, "ack_timer": None, "acked": False,
                      "last_ack": 0.0, "fec": {}}
                self.frames[idx] = st
                self.frame_order.append(idx)
                self._rearm_deadline_timer_locked()
            if self._video_deadline_reached(st):
                self._mark_video_expired_locked(idx, st, "deadline")
                return
            if st["total"] == 0:
                st["total"] = p["frag_total"]
            if p["frag_total"] != st["total"]:
                return
            duplicate = fi in st["parts"]
            if duplicate:
                self.stats["video_dup_frags"] += 1
            else:
                st["parts"][fi] = p["payload"]
                self.stats["video_frags"] += 1
            self._try_fec_locked(idx)
            if len(st["parts"]) == st["total"]:
                if "done" not in st and self._video_deadline_reached(st):
                    st["done"] = time.time()
                    st["late"] = True
                    self.stats["video_late_dropped"] += 1
                    if st.get("ack_timer"):
                        st["ack_timer"].cancel()
                        st["ack_timer"] = None
                    self._log({"event": "video_late", "idx": idx,
                               "frags": st["total"],
                               "age_ms": round((time.monotonic() -
                                                st["first_mono"]) * 1000.0, 2)})
                    self._rearm_deadline_timer_locked()
                    return
                if "done" not in st:
                    data = b"".join(st["parts"][i] for i in sorted(st["parts"]))
                    st["done"] = time.time()
                    st["au_bytes"] = len(data)
                    self.stats["video_frames"] += 1
                    self.stats["video_bytes"] += len(data)
                    image = self._decode_au(data)
                    if image is not None:
                        st["image"] = image
                        self.stats["video_decoded"] += 1
                        self._send_frame_ack(idx, True)
                    else:
                        self._send_frame_ack(idx, False)
                    self._log({"event": "video_frame", "idx": idx,
                               "bytes": len(data), "frags": st["total"],
                               "latency_ms": round(
                                   (st["done"] - st["first"]) * 1000.0, 2),
                               "ack_rounds": st["ack_rounds"],
                               "decoded": image is not None})
                    # keep the last 8 complete frames
                    while len(self.frame_order) > 8:
                        old = self.frame_order.pop(0)
                        old_st = self.frames.pop(old, None)
                        if old_st and old_st.get("ack_timer"):
                            old_st["ack_timer"].cancel()
                if "done" in st:
                    self._rearm_deadline_timer_locked()
                if not st.get("acked"):
                    self._send_video_ack_locked(idx, final=True)
                elif duplicate and time.monotonic() - st["last_ack"] >= 0.02:
                    # The client may have missed the final bitmap; repeat it.
                    self._send_video_ack_locked(idx, final=True)
            elif st["ack_timer"] is None and st["ack_rounds"] < 3:
                self._schedule_video_ack_locked(idx)

    def _on_fec(self, p):
        idx = p["frame_idx"]
        group = p["group_idx"]
        lens = p["data_lens"]
        payload = p["payload"]
        with self.frame_lock:
            st = self.frames.get(idx)
            if st is None:
                now_m = time.monotonic()
                dl = self._video_deadline_from_send(p.get("t_send"), now_m)
                st = {"total": 0, "parts": {}, "pts": 0,
                      "first": time.time(), "first_mono": now_m,
                      "deadline_mono": dl,
                      "ack_rounds": 0, "ack_timer": None, "acked": False,
                      "last_ack": 0.0, "fec": {}}
                self.frames[idx] = st
                self.frame_order.append(idx)
                self._rearm_deadline_timer_locked()
            if self._video_deadline_reached(st):
                self._mark_video_expired_locked(idx, st, "deadline")
                return
            st.setdefault("fec", {})[group] = {
                "lens": lens, "payload": payload, "start": p["start_idx"]}
            self.stats["video_fec_pkts"] += 1
            if st["total"] <= 0:
                return
            self._try_fec_locked(idx)
            if len(st["parts"]) == st["total"] and "done" not in st:
                self._finish_frame_locked(idx)

    def _try_fec_locked(self, idx):
        st = self.frames.get(idx)
        if not st or st["total"] <= 0:
            return
        for group, fec in list(st.get("fec", {}).items()):
            start = fec["start"]
            lens = fec["lens"]
            payload = fec["payload"]
            dc = len(lens)
            missing = [fi for fi in range(start, start + dc)
                       if fi not in st["parts"]]
            if len(missing) != 1:
                continue
            mi = missing[0] - start
            parity = bytearray(payload)
            for fi in range(start, start + dc):
                if fi == missing[0] or fi not in st["parts"]:
                    continue
                part = st["parts"][fi]
                for i, b in enumerate(part):
                    parity[i] ^= b
            recovered = bytes(parity[:lens[mi]])
            st["parts"][missing[0]] = recovered
            st["fec_recovered"] = st.get("fec_recovered", 0) + 1
            self.stats["video_fec_recovered"] += 1
            self._log({"event": "fec_recover", "idx": idx,
                       "frag": missing[0]})

    def _finish_frame_locked(self, idx):
        st = self.frames.get(idx)
        if not st or "done" in st:
            return
        if self._video_deadline_reached(st):
            st["done"] = time.time()
            st["late"] = True
            self.stats["video_late_dropped"] += 1
            if st.get("ack_timer"):
                st["ack_timer"].cancel()
                st["ack_timer"] = None
            self._log({"event": "video_late", "idx": idx,
                       "frags": st["total"],
                       "age_ms": round((time.monotonic() -
                                        st["first_mono"]) * 1000.0, 2)})
            self._rearm_deadline_timer_locked()
            return
        data = b"".join(st["parts"][i] for i in sorted(st["parts"]))
        st["done"] = time.time()
        st["au_bytes"] = len(data)
        self.stats["video_frames"] += 1
        self.stats["video_bytes"] += len(data)
        image = self._decode_au(data)
        if image is not None:
            st["image"] = image
            self.stats["video_decoded"] += 1
        self._send_frame_ack(idx, image is not None)
        self._log({"event": "video_frame", "idx": idx, "bytes": len(data),
                   "frags": st["total"],
                   "latency_ms": round((st["done"] - st["first"]) * 1000.0,
                                       2),
                   "ack_rounds": st["ack_rounds"],
                   "fec_recovered": st.get("fec_recovered", 0),
                   "decoded": image is not None})
        while len(self.frame_order) > 8:
            old = self.frame_order.pop(0)
            old_st = self.frames.pop(old, None)
            if old_st and old_st.get("ack_timer"):
                old_st["ack_timer"].cancel()
        if not st.get("acked"):
            self._send_video_ack_locked(idx, final=True)
        self._rearm_deadline_timer_locked()

    def _send_video_ack_locked(self, idx, final=False, count_round=True):
        st = self.frames.get(idx)
        if not st:
            return
        if not final and count_round:
            st["ack_rounds"] = st.get("ack_rounds", 0) + 1
            drop_first = getattr(self.args, "video_ack_drop_first", 0)
            if drop_first and st.get("test_ack_dropped", 0) < drop_first:
                st["test_ack_dropped"] = st.get("test_ack_dropped", 0) + 1
                self.stats["video_ack_dropped"] += 1
                st["last_ack"] = time.monotonic()
                return
        total = int(st["total"])
        blen = (total + 7) // 8
        bitmap = bytearray(blen)
        if final:
            for i in range(blen):
                bitmap[i] = 0xFF
        else:
            for fi in st["parts"]:
                if 0 <= fi < total:
                    bitmap[fi >> 3] |= 1 << (fi & 7)
        last_pkt_id = ((idx & 0xFFFF) << 16) | (
            max(st["parts"]) & 0xFFFF if st["parts"] else 0)
        frame = P.video_ack(self.dst, self.src, P.ctrl_tag(idx), idx,
                            idx, last_pkt_id, total, bytes(bitmap))
        try:
            self.sock.send(frame)
            self.stats["video_ack_rounds"] += 1
            st["last_ack"] = time.monotonic()
        except Exception as exc:
            print("send video ack error:", exc, flush=True)
        if final:
            st["acked"] = True
            st["ack_timer"] = None

    def _on_video_ack_req(self, p):
        """Client PTO: send the current bitmap for this frame right away."""
        idx = p["frame_idx"]
        with self.frame_lock:
            st = self.frames.get(idx)
            if not st or st.get("expired") or st["total"] <= 0:
                self.stats["video_ack_req_missed"] += 1
                return
            self.stats["video_ack_req_served"] += 1
            complete = len(st["parts"]) >= st["total"]
            self._send_video_ack_locked(idx, final=complete,
                                        count_round=False)

    def _send_frame_ack(self, idx, decoded):
        if not decoded:
            return
        frame = P.frame_ack(self.dst, self.src, P.ctrl_tag(idx), idx,
                            time.time_ns())
        try:
            self.sock.send(frame)
            self.stats["frame_acks"] += 1
            self._log({"event": "frame_ack", "idx": idx, "decoded": decoded})
        except Exception as exc:
            print("send frame ack error:", exc, flush=True)

    def _video_deadline_from_send(self, t_send_ns, now_mono):
        """Simulation-equivalent deadline: frame send(encode) time + DDL.

        If the sender clock is already within 50 ms of the gateway clock the
        RTCP t_send_ns is used directly.  Otherwise the per-frame skew
        (gateway wall clock - t_send) is tracked and its median is used to
        compensate the sender clock, so exact cross-host NTP is not required
        (the residual error is ~the one-way transport jitter, a few ms).
        Falls back to arrival+DDL for the first few frames of a run and if
        t_send is absent.
        """
        ddl = self.args.video_deadline_ms / 1000.0
        ddl_ns = int(ddl * 1e9)
        try:
            t_send = int(t_send_ns or 0)
        except (TypeError, ValueError):
            t_send = 0
        if t_send <= 0:
            self.stats["video_deadline_arrival_base"] += 1
            return now_mono + ddl
        now_ns = time.time_ns()
        skew_ns = now_ns - t_send
        if abs(skew_ns) < 50_000_000:
            self.stats["video_deadline_encode_base"] += 1
            return now_mono + (t_send + ddl_ns - now_ns) / 1e9
        samples = self._skew_samples
        samples.append(skew_ns)
        if len(samples) >= 5:
            med = statistics.median(samples)
            self.stats["video_deadline_encode_base"] += 1
            return now_mono + (t_send + ddl_ns - (now_ns - med)) / 1e9
        self.stats["video_deadline_arrival_base"] += 1
        return now_mono + ddl

    def _video_deadline_reached(self, st):
        """Absolute per-frame deadline: t_first + video_deadline_ms."""
        dl = st.get("deadline_mono")
        return dl is not None and time.monotonic() >= dl

    def _mark_video_expired_locked(self, idx, st, reason):
        if st.get("expired"):
            return
        st["expired"] = True
        self.stats["video_expired"] += 1
        if not st.get("done"):
            self.stats["video_incomplete"] += 1
        if st.get("ack_timer"):
            st["ack_timer"].cancel()
            st["ack_timer"] = None
        self._log({"event": "video_expired", "idx": idx,
                   "got": len(st["parts"]), "total": st["total"],
                   "age_ms": round((time.monotonic() -
                                    st["first_mono"]) * 1000.0, 2),
                   "reason": reason})

    def _rearm_deadline_timer_locked(self):
        """Arm one timer at the earliest pending frame deadline."""
        best = None
        for idx in self.frame_order:
            st = self.frames.get(idx)
            if not st or st.get("done") or st.get("expired"):
                continue
            dl = st.get("deadline_mono")
            if dl is not None and (best is None or dl < best):
                best = dl
        if best is None:
            return
        timer = self._deadline_timer
        if timer is not None:
            timer.cancel()
        timer = threading.Timer(max(best - time.monotonic(), 0.001),
                                self._deadline_fire)
        timer.daemon = True
        self._deadline_timer = timer
        timer.start()

    def _deadline_fire(self):
        with self.frame_lock:
            now = time.monotonic()
            for idx in list(self.frame_order):
                st = self.frames.get(idx)
                if not st or st.get("done") or st.get("expired"):
                    continue
                dl = st.get("deadline_mono")
                if dl is not None and now >= dl:
                    self._mark_video_expired_locked(idx, st, "deadline_timer")
            self._rearm_deadline_timer_locked()

    def _schedule_video_ack_locked(self, idx):
        st = self.frames.get(idx)
        if not st or st["ack_timer"] is not None or st.get("acked"):
            return
        timer = threading.Timer(0.04, self._video_ack_timer, args=(idx,))
        timer.daemon = True
        st["ack_timer"] = timer
        timer.start()

    def _video_ack_timer(self, idx):
        with self.frame_lock:
            st = self.frames.get(idx)
            if not st:
                return
            st["ack_timer"] = None
            if st.get("expired"):
                return
            if self._video_deadline_reached(st):
                self._mark_video_expired_locked(idx, st, "deadline_timer")
                self._rearm_deadline_timer_locked()
                return
            if st.get("acked") or "done" in st:
                self._send_video_ack_locked(idx, final=True)
                return
            if st["ack_rounds"] >= 3:
                return
            self._send_video_ack_locked(idx, final=False)
            self._schedule_video_ack_locked(idx)

    def _get_frame(self, idx):
        """Return (used_idx, jpeg_q85, age_ms) for the requested/newest frame."""
        now = time.time()
        with self.frame_lock:
            st = self.frames.get(idx)
            if st and "image" in st:
                return idx, self._jpeg_locked(st), (now - st["done"]) * 1000.0
            # fall back to the newest decoded frame
            for i in reversed(self.frame_order):
                st = self.frames.get(i)
                if st and "image" in st:
                    return i, self._jpeg_locked(st), (now - st["done"]) * 1000.0
            return None, None, None

    # ---- questions -----------------------------------------------------
    def _on_question(self, p):
        qid = p["qid"]
        with self.q_lock:
            state = self.qstate.get(qid)
            if state == "inflight":
                self.stats["dup_questions"] += 1
                return
            if state == "done":
                self.stats["dup_questions"] += 1
                for fr in self.answer_frames.get(qid, []):
                    try:
                        self.sock.send(fr)
                    except Exception:
                        pass
                return
            self.qstate[qid] = "inflight"
            self.stats["questions"] += 1
        self._log({"event": "question", "qid": qid,
                   "frame_idx": p["frame_idx"]})
        threading.Thread(target=self._handle_question,
                         args=(qid, p["frame_idx"], p["text"]),
                         daemon=True).start()

    def _handle_question(self, qid, frame_idx, text):
        used_idx, jpeg, frame_age_ms = self._get_frame(frame_idx)
        t1 = time.time()
        try:
            if not jpeg:
                self._send_synthetic(qid, "（没有可用画面）", t1)
            else:
                self._stream_vllm(qid, jpeg, text, t1, used_idx,
                                  frame_idx, frame_age_ms)
            with self.q_lock:
                self.qstate[qid] = "done"
        except Exception as exc:
            print(f"qid={qid} error: {exc}", flush=True)
            try:
                self._send_synthetic(qid, "（推理失败）", t1)
            except Exception:
                pass
            with self.q_lock:
                self.qstate[qid] = "done"

    def _send_synthetic(self, qid, text, t1):
        self.stats["empty"] += 1
        frame = P.answer(self.dst, self.src, P.answer_tag(qid, 0), qid, 0,
                         P.FLAG_FIRST | P.FLAG_FINAL, now_ns(), text,
                         total_chunks=1)
        self.answer_frames[qid] = [frame]
        self.buf.add(qid, 0, frame)
        print(f"qid={qid} synthetic: {text}", flush=True)

    def _stream_vllm(self, qid, jpeg, text, t1, used_idx=None,
                     requested_idx=None, frame_age_ms=None):
        b64 = base64.b64encode(jpeg).decode("ascii")
        url = self.args.vllm.rstrip("/") + "/v1/chat/completions"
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
        resp = requests.post(url, json=payload, stream=True,
                             timeout=(5, self.args.http_timeout))
        if resp.status_code != 200:
            body = resp.text[:500]
            print(f"qid={qid} vLLM HTTP {resp.status_code}: {body}",
                  flush=True)
            self._log({"event": "vllm_error", "qid": qid,
                       "status": resp.status_code, "body": body})
            return
        seq = 0
        first = True
        t2 = None
        chunks = 0
        out = []
        frames = []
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
            flags = P.FLAG_FIRST if first else P.FLAG_DELTA
            frame = P.answer(self.dst, self.src, P.answer_tag(qid, seq),
                             qid, seq, flags, t2, delta)
            frames.append(frame)
            self.buf.add(qid, seq, frame)
            out.append(delta)
            chunks += 1
            seq += 1
            first = False
        # final empty chunk
        frame = P.answer(self.dst, self.src, P.answer_tag(qid, seq), qid, seq,
                         P.FLAG_FINAL, t2 or now_ns(), "",
                         total_chunks=seq + 1)
        frames.append(frame)
        self.buf.add(qid, seq, frame)
        self.answer_frames[qid] = frames
        answer = "".join(out)
        model_ttft = (t2 - int(t1 * 1e9)) / 1e6 if t2 else -1
        print(f"qid={qid} chunks={chunks} model_ttft={model_ttft:.0f}ms "
              f"frame={used_idx}(req {requested_idx}, "
              f"{frame_age_ms:.0f}ms old) answer={answer!r}", flush=True)
        self._log({"event": "answer", "qid": qid, "chunks": chunks,
                   "model_ttft_ms": round(model_ttft, 1),
                   "used_frame_idx": used_idx,
                   "requested_frame_idx": requested_idx,
                   "frame_age_ms": round(frame_age_ms, 1)
                   if frame_age_ms is not None else None,
                   "jpeg_quality": self.args.jpeg_quality,
                   "jpeg_bytes": len(jpeg),
                   "text": answer})

    # ---- ACK / feedback -----------------------------------------------
    def _on_ap_mac_event(self, evt):
        """Consume OW2 AP TX events for an answer chunk.

        This is feedback only.  It does not change OW2's queueing or EDCA;
        it lets the gateway retransmit immediately when the AP reports a
        failed/dropped MPDU instead of waiting for the 300 ms RTO.
        """
        tag = int(evt.get("tag", 0))
        if (tag & 0xC0000000) != 0x80000000:
            return
        qid = (tag >> 12) & 0xFFF
        seq = tag & 0xFFF
        key = (qid, seq)
        stage = int(evt.get("stage", -1))
        t_mono = int(evt.get("t_mono", 0))

        if stage == STAGE_ENQ:
            self.ap_enq[key] = t_mono
            if len(self.ap_enq) > 512:
                self.ap_enq.pop(next(iter(self.ap_enq)), None)
            if self.mac_feedback:
                self.buf.on_mac_enq(key)
            return
        if stage == STAGE_DEQ:
            self.ap_deq[key] = t_mono
            if len(self.ap_deq) > 512:
                self.ap_deq.pop(next(iter(self.ap_deq)), None)
            if self.mac_feedback:
                self.buf.on_mac_deq(key)
            return
        if stage != STAGE_ACK:
            return

        enq = self.ap_enq.pop(key, None)
        deq = self.ap_deq.pop(key, None)
        queue_ms = ((deq - enq) / 1e6
                    if enq is not None and deq is not None else None)
        ack_ms = ((t_mono - deq) / 1e6
                  if deq is not None and t_mono >= deq else None)
        if evt.get("acked"):
            self.stats["ap_mac_acked"] += 1
            if self.mac_feedback:
                # AP ACK means the answer reached the last Wi-Fi hop.
                # Keep waiting for the application ACK, but suppress the
                # short 300 ms RTO so a lost app ACK does not duplicate it.
                self.buf.on_mac_ack(key, True)
        else:
            if evt.get("dropped"):
                self.stats["ap_mac_dropped"] += 1
            else:
                self.stats["ap_mac_failed"] += 1
            if self.mac_feedback and self.buf.retry_now(key):
                self.stats["ap_mac_retx"] += 1
        self._log({"event": "ap_mac", "qid": qid, "seq": seq,
                   "acked": int(bool(evt.get("acked"))),
                   "dropped": int(bool(evt.get("dropped"))),
                   "retry": int(evt.get("retry", 0)),
                   "queue_ms": round(queue_ms, 3)
                   if queue_ms is not None else None,
                   "ack_ms": round(ack_ms, 3)
                   if ack_ms is not None else None})

    def _udp_loop(self):
        while not self.stop:
            try:
                data, addr = self.udp.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            hb = parse_fb_heartbeat(data)
            if hb is not None:
                self.fb_receiver.heartbeat(hb)
                self.stats["fb_heartbeats"] += 1
                continue
            evt = parse_fb_event(data)
            if evt is None:
                continue
            if not self.fb_receiver.feed(evt):
                self.stats["fb_dropped"] += 1
                continue
            tag = int(evt["tag"])
            direction = int(evt["dir"])
            stage = int(evt["stage"])
            role = int(evt["role"])
            if direction == 1 and stage == 3 and (tag & 0x80000000):
                self.stats["rx_events"] += 1
                qid = (tag >> 12) & 0xFFF
                seq = tag & 0xFFF
                self._log({"event": "rx", "qid": qid, "seq": seq,
                           "t_real": evt["t_real"], "retry": evt["retry"]})
            elif role == ROLE_OW2_AP:
                self._on_ap_mac_event(evt)
            elif direction == 0 and stage == 2 and (tag & 0xC0000000) == 0x80000000:
                # Backwards-compatible OW1 5G path (role 0 or role 2).
                if role not in (ROLE_UNKNOWN, ROLE_OW1_5G):
                    continue
                qid = (tag >> 12) & 0xFFF
                seq = tag & 0xFFF
                if evt["acked"]:
                    self.stats["mac5g_acked"] += 1
                else:
                    self.stats["mac5g_failed"] += 1
                    self.buf.retry_now((qid, seq))
                self._log({"event": "mac5g", "qid": qid, "seq": seq,
                           "acked": evt["acked"], "retry": evt["retry"]})

    # ---- main ----------------------------------------------------------
    def _check_model(self):
        """Warn early when --model does not match the served model name."""
        try:
            resp = requests.get(self.args.vllm.rstrip("/") + "/v1/models",
                                timeout=2)
            ids = [m.get("id") for m in (resp.json().get("data") or [])]
            if ids and self.args.model not in ids:
                print(f"WARNING: --model {self.args.model!r} not served; "
                      f"available={ids}", flush=True)
        except Exception as exc:
            print(f"model check skipped: {exc}", flush=True)

    def run(self):
        print(f"gateway on {self.args.iface} {self.args.src_mac} -> "
              f"{self.args.laptop_mac}, vLLM {self.args.vllm}", flush=True)
        self._check_model()
        while not self.stop:
            try:
                raw = self.sock.recv(4096)
            except socket.timeout:
                raw = None
            except KeyboardInterrupt:
                break
            if raw:
                p = P.parse(raw)
                if p:
                    t = p["type"]
                    if t == "question":
                        etype = struct.unpack("!H", raw[12:14])[0]
                        print(f"QDBG etype=0x{etype:04x} ftype={raw[19]} "
                              f"qid={p['qid']} fidx={p['frame_idx']} "
                              f"tlen={len(p['text'])} tag={p['tag']}", flush=True)
                    if t == "video":
                        self._on_video(p)
                    elif t == "fec":
                        self._on_fec(p)
                    elif t == "question":
                        self._on_question(p)
                    elif t == "video_ack_req":
                        self._on_video_ack_req(p)
            self.buf.tick()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iface", default="eno1")
    ap.add_argument("--src-mac", default="4c:bb:47:4c:5f:34")
    ap.add_argument("--laptop-mac", default="40:c2:ba:52:70:95")
    ap.add_argument("--port", type=int, default=9999)
    ap.add_argument("--model", default="Qwen/Qwen3-VL-2B-Instruct")
    ap.add_argument("--vllm", default="http://127.0.0.1:8000")
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--jpeg-quality", type=int, default=85,
                    help="JPEG quality for the VLM input (simulation: 85)")
    ap.add_argument("--video-deadline-ms", type=float, default=100.0,
                    help="frame reassembly deadline (simulation: 100 ms)")
    ap.add_argument("--system-prompt", default=(
        "You are a multiple-choice visual question answering system. "
        "Always begin your response with exactly 'Answer: X' on its own line, "
        "where X is one of A, B, C, or D. Do not write anything before that "
        "line and never omit it. After the answer line, briefly explain your "
        "reasoning based on the image."
    ))
    ap.add_argument("--run-nonce", default="",
                    help="unique token appended to the system prompt; defeats "
                         "vLLM prefix-cache reuse between experiment arms")
    ap.add_argument("--http-timeout", type=float, default=120.0)
    ap.add_argument("--rto-ms", type=float, default=300.0)
    ap.add_argument("--text-mac-reliable", dest="text_mac_reliable",
                    action="store_true", default=True,
                    help="仿真口径（默认）：AP MAC ACK/drop 唯一裁决，无需应用 ACK")
    ap.add_argument("--text-app-reliable", dest="text_mac_reliable",
                    action="store_false",
                    help="旧口径：应用 ACK(0x88B8)+RTO 为最终裁决，MAC 事件只做快路径")
    ap.add_argument("--text-watchdog-ms", type=float, default=0.0,
                    help="mac 口径下事件通道失效的兜底重发间隔（默认 0=纯仿真语义）")
    ap.add_argument("--video-ack-drop-first", type=int, default=0,
                    help="test-only: drop the first K scheduled video "
                         "bitmaps per frame to exercise the client PTO")
    ap.add_argument("--mac-feedback", dest="mac_feedback",
                    action="store_true", default=True,
                    help="use OW1/OW2 MAC ACK/drop events for immediate answer RTX")
    ap.add_argument("--no-mac-feedback", dest="mac_feedback",
                    action="store_false",
                    help="ignore MAC events; use only the application ACK/RTO")
    ap.add_argument("--ledger", default="/tmp/rtc_gateway_ledger.jsonl")
    ap.add_argument("--answer-ledger", default="/tmp/rtc_answer_ledger.jsonl")
    args = ap.parse_args()
    if args.run_nonce:
        args.system_prompt = (args.system_prompt
                              + f" Benchmark session {args.run_nonce}.")
    gw = Gateway(args)
    try:
        gw.run()
    except KeyboardInterrupt:
        pass
    finally:
        print("stats:", gw.stats, flush=True)


if __name__ == "__main__":
    main()
