#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RTC-over-MAC camera / dataset client (laptop).

Two modes:
  * live camera (default): capture, send JPEG frames as 0x88B5 fragments,
    ask questions over 0x88B6, receive streamed answers, ACK over 0x88B8.
  * dataset replay (--video/--questions): play the streaming-bench video at
    source FPS, ask the CSV questions at their timestamps, and exercise the
    feedback-driven video retransmission path.

The only test path is:
  laptop -> wire -> OW3 (2.4G STA) -> OW2 (AP) -> wire -> Orin
and the answer comes back the same way.

Examples:
    python rtc_camera_client.py
    python rtc_camera_client.py --question "画面里有什么？" --warmup 2
    python rtc_camera_client.py --video D:\\Download\\dataset\\video.mp4 \
        --questions D:\\Download\\dataset\\questions.csv --sample 1 \
        --max-questions 20 --no-preview
"""

import argparse
import ast
import csv
from fractions import Fraction
import json
import os
import queue
import re
import socket
import statistics
import sys
import threading
import time

import av
import cv2
import numpy as np
from scapy.all import AsyncSniffer, Ether, conf, sendp
from scapy.arch.windows import get_windows_if_list

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rtc_proto as P
from rtc_fb_events import (ROLE_OW3, ROLE_UNKNOWN,
                           parse as parse_fb_event,
                           parse_heartbeat as parse_fb_heartbeat)
from fb_receiver import FeedbackReceiver
from rtc_state import ReliableSender
import webrtc_fec_table as WF
ORIN_MAC = "4c:bb:47:4c:5f:34"
ANSWER_RE = re.compile(r"^\s*Answer\s*:\s*([ABCD])", re.IGNORECASE | re.MULTILINE)
SYSTEM_PROMPT = (
    "You are a multiple-choice visual question answering system. "
    "Always begin your response with exactly 'Answer: X' on its own line, "
    "where X is one of A, B, C, or D. Do not write anything before that "
    "line and never omit it. After the answer line, briefly explain your "
    "reasoning based on the image."
)


def pick_iface():
    for w in get_windows_if_list():
        desc = (w.get("description") or "").lower()
        if "realtek pcie gbe" in desc or "intel(r) ethernet" in desc:
            return r"\Device\NPF_" + w["guid"], w.get("mac")
    raise SystemExit("no wired Ethernet interface found")


def parse_timestamp(value):
    try:
        parts = [float(part) for part in (value or "0").strip().split(":")]
    except ValueError:
        return 0.0
    while len(parts) < 3:
        parts.insert(0, 0.0)
    hours, minutes, seconds = parts[-3:]
    return hours * 3600 + minutes * 60 + seconds


def load_questions(csv_path, sample_id, max_questions=0):
    """Load one sample's single-frame Concurrent questions, ordered by time."""
    questions = []
    with open(csv_path, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            qid = row.get("question_id", "")
            row_sample = qid.rsplit("_", 1)[0].replace(
                "Real-Time Visual Understanding_", "")
            if row_sample != f"sample_{sample_id}":
                continue
            if (row.get("frames_required") or "").strip().casefold() not in ("", "single"):
                continue
            clue = (row.get("temporal_clue_type") or "").strip().casefold()
            if clue and clue != "concurrent":
                continue
            options_text = (row.get("options") or "").strip()
            try:
                options = ast.literal_eval(options_text) if options_text else []
            except (ValueError, SyntaxError):
                options = [options_text]
            if not isinstance(options, list):
                options = [options_text]
            questions.append({
                "id": qid,
                "question": row.get("question", ""),
                "options": [str(x) for x in options],
                "answer": (row.get("answer") or "").strip().upper(),
                "time_s": parse_timestamp(row.get("time_stamp")),
            })
    questions.sort(key=lambda q: q["time_s"])
    if max_questions and max_questions > 0:
        questions = questions[:max_questions]
    return questions


def make_prompt(question):
    return (
        question["question"] + "\n" + "\n".join(question["options"]) + "\n\n"
        + "Select exactly one option.\n"
        + "Your FIRST line must be exactly: Answer: X\n"
        + "Replace X with one letter from A, B, C, or D.\n"
        + "Do not write anything before the Answer line.\n"
        + "After that line, explain your reasoning in one or two sentences "
        + "based on what you see in the video."
    )


def extract_answer(text):
    matches = ANSWER_RE.findall(text or "")
    return matches[0].upper() if matches else None


def percentile(values, pct):
    if not values:
        return 0.0
    vals = sorted(values)
    idx = max(0, min(len(vals) - 1, int(round((len(vals) - 1) * pct / 100.0))))
    return vals[idx]


class CameraClient:
    def __init__(self, args):
        self.args = args
        if not 64 <= args.vid_payload <= 2246:
            raise SystemExit("--vid-payload must be in [64, 2246]")
        P.VID_PAYLOAD = int(args.vid_payload)
        self.iface, self.src_mac = pick_iface()
        self.src = P.mac(self.src_mac)
        self.dst = P.mac(args.dst_mac)
        if args.video:
            self.cap = cv2.VideoCapture(args.video)
            if not self.cap.isOpened():
                raise SystemExit(f"video {args.video} not available")
            self.video_path = args.video
            self.source_fps = float(self.cap.get(cv2.CAP_PROP_FPS) or args.source_fps or 25.0)
            if self.source_fps <= 0:
                raise SystemExit("video has no valid FPS")
            self.source_w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1280)
            self.source_h = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 720)
        else:
            self.cap = cv2.VideoCapture(args.camera)
            if not self.cap.isOpened():
                raise SystemExit(f"camera {args.camera} not available")
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
            self.cap.set(cv2.CAP_PROP_FPS, args.fps)
            self.video_path = None
            self.source_fps = float(args.fps)
            self.source_w = int(args.width)
            self.source_h = int(args.height)

        self.latest_idx = None      # last encoded H.264 access-unit index
        self.frame_idx = 0
        self.qid = 0
        self.qinfo = {}
        self.recv = {}
        self.ack_lock = threading.Lock()
        self.answers = queue.Queue()
        self.questions = queue.Queue()
        # vLLM TTFT is ~1.5 s on Orin, so do not treat a slow first token as a
        # lost question and retransmit into the already-busy Wi-Fi link.
        self.qsender = ReliableSender(require_e2e=True, send_timeout=0.300,
                                      e2e_timeout=2.000, depth=64, max_retries=8)
        self.qframes = {}
        self.qids_sent = []
        self.events = queue.Queue()
        # Clock skew between the agent host and the laptop makes t_real-based
        # staleness unreliable; seq dedup is the primary guard.
        self.fb_receiver = FeedbackReceiver(max_age_ms=0.0)
        self.stop = False
        self.last_text = ""
        self.last_text_t = 0.0

        self.video_frames = {}
        self.video_lock = threading.Lock()
        self.target_kbps = int(args.target_bitrate)
        if self.video_path:
            self.fps = self.source_fps
        else:
            self.fps = min(self.source_fps, float(args.fps))
        self.credit = 1.0
        self.fec_group = P.FEC_GROUP
        if args.fixed_fec and not 1 <= args.fixed_fec_group <= 28:
            raise SystemExit("--fixed-fec-group must be in [1, 28]")
        if args.fixed_fec and not 0 <= args.fixed_fec_count <= args.fixed_fec_group:
            raise SystemExit("--fixed-fec-count must be in [0, group]")
        self.fec_srtt = 40.0
        self.fec_loss_long = []
        self.fec_win_sent = 0
        self.fec_win_recv = 0
        self.fec_win_start = time.monotonic()
        self.last_fec_rate = 0.0
        self.last_fec_count = 0

        # H.264/AVC at the simulation's 25 fps / 6 Mbps / 720p baseline.
        # One encoded access unit per source frame; no B-frames so every
        # encode() call returns the frame immediately (zerolatency).
        fps_int = max(1, int(round(self.fps)))
        enc_w = int(self.source_w) & ~1
        enc_h = int(self.source_h) & ~1
        gop = max(1, int(args.gop))
        self.encoder = av.CodecContext.create("libx264", "w")
        self.encoder.width = enc_w
        self.encoder.height = enc_h
        self.encoder.pix_fmt = "yuv420p"
        self.encoder.time_base = Fraction(1, fps_int)
        self.encoder.framerate = Fraction(fps_int, 1)
        self.encoder.bit_rate = self.target_kbps * 1000
        self.encoder.options = {
            "preset": "veryfast",
            "tune": "zerolatency",
            "g": str(gop),
            "bf": "0",
            "x264-params": (f"keyint={gop}:min-keyint={gop}:"
                            f"scenecut=0:repeat-headers=1"),
        }
        self.encoder.open()
        self.enc_pts = 0
        self.timeline = []
        self.dataset_questions = 0
        self.label = args.label
        self.stats = {"frames": 0, "frags": 0, "questions": 0,
                      "answers": 0, "ttft": [], "itl": [],
                      "video_retx_frags": 0, "video_frames_acked": 0,
                      "video_frames_dropped": 0, "video_bytes": 0,
                      "video_frame_acks": 0, "video_fec_pkts": 0,
                      "video_mac_acked": 0, "video_mac_failed": 0,
                      "video_mac_dropped": 0, "video_mac_retx_frags": 0,
                      "video_pto_requests": 0, "video_pto_expired": 0,
                      "video_retx_skipped_interval": 0,
                      "answered": 0, "correct": 0, "format_ok": 0,
                      "answers_final": []}

        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.udp.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        except OSError:
            pass
        self.udp.bind(("0.0.0.0", args.port))
        self.udp.settimeout(0.5)
        threading.Thread(target=self._udp_loop, daemon=True).start()
        self.sniffer = AsyncSniffer(iface=self.iface,
                                    filter="ether proto 0x88b6 or ether proto 0x88b7",
                                    prn=self._on_answer, store=False)
        self.sniffer.start()
        self.tx = conf.L2socket(iface=self.iface)
        time.sleep(0.2)

    # ---- events / answers ---------------------------------------------
    def _udp_loop(self):
        while not self.stop:
            try:
                data, _ = self.udp.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            evt = parse_fb_event(data)
            if evt is None:
                hb = parse_fb_heartbeat(data)
                if hb is not None:
                    self.fb_receiver.heartbeat(hb)
                continue
            if evt["dir"] != 0:
                continue
            # OW3 is the only sender whose MAC status matters for the
            # uplink video/question path.  Older agents report role 0.
            if evt["role"] not in (ROLE_UNKNOWN, ROLE_OW3):
                continue
            if not self.fb_receiver.feed(evt):
                continue
            self.events.put(evt)

    def _ack(self, qid):
        with self.ack_lock:
            seen = self.recv.get(qid, set())
            cum = 0
            while cum in seen:
                cum += 1
            bitmap = 0
            for seq in seen:
                if cum <= seq < cum + 32:
                    bitmap |= 1 << (seq - cum)
        frame = P.ack(self.dst, self.src, P.ack_tag(qid), qid, cum, bitmap)
        sendp(Ether(frame), iface=self.iface, verbose=False)

    def _on_answer(self, pkt):
        p = P.parse(bytes(pkt))
        if not p:
            return
        if p["type"] == "video_ack":
            self._on_video_ack(p)
            return
        if p["type"] == "frame_ack":
            self.stats["video_frame_acks"] += 1
            idx = p["frame_idx"]
            with self.video_lock:
                st = self.video_frames.get(idx)
                if st is not None:
                    timer = st.get("pto_timer")
                    if timer is not None:
                        timer.cancel()
                        st["pto_timer"] = None
                if st and st.get("dropped"):
                    st["dropped"] = False
                    if self.stats["video_frames_dropped"] > 0:
                        self.stats["video_frames_dropped"] -= 1
                    self.stats["video_frames_acked"] += 1
                elif st and not st.get("acked"):
                    st["acked"] = True
                    self.stats["video_frames_acked"] += 1
            return
        if p["type"] != "answer":
            return
        qid = p["qid"]
        info = self.qinfo.get(qid)
        if not info:
            return
        seq = p["seq"]
        with self.ack_lock:
            seen = self.recv.setdefault(qid, set())
            dup = seq in seen
            if not dup:
                seen.add(seq)
        if dup:
            if self.args.app_ack:
                self._ack(qid)
            return
        now = time.perf_counter_ns()
        if info["first"] is None:
            info["first"] = now
            ttft = (now - info["t0"]) / 1e6
            self.stats["ttft"].append(ttft)
            print(f"[qid {qid}] TTFT {ttft:.1f} ms", flush=True)
            self.qsender.mark_e2e(info["tag"])
        if info["last"] is not None:
            self.stats["itl"].append((now - info["last"]) / 1e6)
        info["last"] = now
        info["chunks"] += 1
        if p["text"]:
            # Chunks can arrive out of order after retransmission/queueing;
            # keep them by sequence number and join in order at FINAL.
            info["texts"][seq] = p["text"]
        self.stats["answers"] += 1
        if self.args.app_ack:
            self._ack(qid)
        if p["flags"] & P.FLAG_FINAL:
            text = "".join(info["texts"][i]
                           for i in sorted(info["texts"]))
            self.last_text = text
            self.last_text_t = time.time()
            answer = extract_answer(text)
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
                "e2e_ms": round((now - info["t0"]) / 1e6, 1),
                "format_ok": bool(answer),
                "chunks": info["chunks"],
                "frame_idx": info.get("idx"),
            })
            self.answers.put((qid, text))
            print(f"[qid {qid}] {text}", flush=True)
            if gt:
                print(f"[qid {qid}] ground_truth={gt} answer={answer} "
                      f"correct={correct}", flush=True)

    # ---- video ---------------------------------------------------------
    def _fec_sample(self, total, received, rtt_ms):
        if total <= 0:
            return
        self.fec_srtt = 0.9 * self.fec_srtt + 0.1 * rtt_ms
        self.fec_win_sent += total
        self.fec_win_recv += max(0, min(total, received))
        now = time.monotonic()
        if now - self.fec_win_start < 1.0:
            return
        loss = (0.0 if self.fec_win_sent <= 0 else
                max(0.0, 1.0 - self.fec_win_recv / self.fec_win_sent))
        self.fec_loss_long.append((now, loss))
        while self.fec_loss_long and self.fec_loss_long[0][0] < now - 10.0:
            self.fec_loss_long.pop(0)
        self.fec_win_sent = 0
        self.fec_win_recv = 0
        self.fec_win_start = now

    def _filtered_loss(self):
        if not self.fec_loss_long:
            return 0.0
        return max(v for _, v in self.fec_loss_long)

    def _on_video_ack(self, p):
        if not self.args.video_retx:
            return
        idx = p["frame_idx"]
        total = p["frag_total"]
        bitmap = p["bitmap"]
        with self.video_lock:
            st = self.video_frames.get(idx)
            if not st or st.get("acked"):
                return
            if total != st["total"]:
                return
            st["last_bitmap_ns"] = time.monotonic_ns()
            timer = st.get("pto_timer")
            if timer is not None:
                timer.cancel()
                st["pto_timer"] = None
            missing = [fi for fi in range(total) if not P.bitmap_has(bitmap, fi)]
            rtt_ms = (time.monotonic_ns() - st["sent_ns"]) / 1e6
            if not missing:
                self._fec_sample(total, total, rtt_ms)
                st["acked"] = True
                st["first_missing_ns"] = None
                self.stats["video_frames_acked"] += 1
                return
            now_ns = time.monotonic_ns()
            if st.get("first_missing_ns") is None:
                st["first_missing_ns"] = now_ns
            if (now_ns - st["first_missing_ns"]) / 1e6 < self.args.video_rto_ms:
                return
            age_ms = (now_ns - st["sent_ns"]) / 1e6
            if st["rounds"] >= self.args.video_max_rounds or age_ms > self.args.video_deadline_ms:
                self._fec_sample(total, total - len(missing), rtt_ms)
                st["acked"] = True
                st["dropped"] = True
                self.stats["video_frames_dropped"] += 1
                return
            last_retx = st.setdefault("last_retx_ns", {})
            min_gap_ns = self.args.video_retx_min_interval_ms * 1e6
            eligible = [fi for fi in missing
                        if now_ns - last_retx.get(fi, 0) >= min_gap_ns]
            if len(eligible) != len(missing):
                self.stats["video_retx_skipped_interval"] += (
                    len(missing) - len(eligible))
            if not eligible:
                return
            st["rounds"] += 1
            for fi in eligible:
                last_retx[fi] = now_ns
            parts = st["parts"]
            pts_us = st["pts_us"]
        # Do not hold the frame lock while sending: the capture/send thread
        # must keep pacing the 25 fps source.
        # Simulation-consistent RTX: only fragments without an ACK.
        retx = eligible
        frames = []
        for fi in retx:
            if fi >= len(parts):
                continue
            tag = P.video_tag(idx, fi)
            frames.append(Ether(P.video_frag(
                self.dst, self.src, tag, idx, pts_us, fi, total, parts[fi],
                st.get("t_send_ns", 0))))
        if frames:
            sendp(frames, iface=self.iface, verbose=False)
            self.stats["video_retx_frags"] += len(frames)

    def _send_frame(self, bgr):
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
        # Concatenate all NAL units produced for this source frame into one
        # access unit; the receiver decodes an AU at a time.
        au = b"".join(bytes(p) for p in packets)
        if not au:
            return
        self.frame_idx += 1
        idx = self.frame_idx & 0xFFFF
        total = (len(au) + P.VID_PAYLOAD - 1) // P.VID_PAYLOAD
        if total > 2048:
            print(f"frame {idx} too large: {len(au)} bytes", flush=True)
            return
        parts = [au[i * P.VID_PAYLOAD:(i + 1) * P.VID_PAYLOAD]
                 for i in range(total)]
        st = {"total": total, "parts": parts, "sent_ns": time.monotonic_ns(),
              "rounds": 0, "acked": False, "len": len(au),
              "t_send_ns": time.time_ns(),
              "pts_us": int((self.enc_pts - 1) * 1e6 / max(1.0, self.fps)),
              "last_bitmap_ns": None, "pto_rounds": 0, "pto_timer": None,
              "last_retx_ns": {}}
        with self.video_lock:
            self.video_frames[idx] = st
            while len(self.video_frames) > 64:
                old = min(self.video_frames)
                self.video_frames.pop(old, None)
        frames = []
        for fi, chunk in enumerate(parts):
            tag = P.video_tag(idx, fi)
            frames.append(Ether(P.video_frag(
                self.dst, self.src, tag, idx, st["pts_us"], fi, total, chunk,
                st.get("t_send_ns", 0))))
        fec_frames = []
        if self.args.fixed_fec:
            group_size = min(total, self.args.fixed_fec_group)
        else:
            group_size = min(total, 28)
        st["fec_group"] = group_size
        self.fec_group = group_size
        self.last_fec_rate = 0.0
        self.last_fec_count = 0
        if self.args.fec:
            gidx = 0
            for gstart in range(0, total, group_size):
                group = parts[gstart:gstart + group_size]
                maxlen = max(len(p) for p in group)
                parity = bytearray(maxlen)
                for p in group:
                    for i, b in enumerate(p):
                        parity[i] ^= b
                if self.args.fixed_fec:
                    count = min(len(group), self.args.fixed_fec_count)
                    rate = count / float(len(group))
                else:
                    rate = WF.fec_rate(self._filtered_loss(), len(group),
                                       self.fec_srtt,
                                       self.target_kbps / 1000.0)
                    count = min(len(group), int(len(group) * rate + 0.5))
                self.last_fec_rate = rate
                self.last_fec_count += count
                for _ in range(count):
                    fec_frames.append(Ether(P.fec_packet(
                        self.dst, self.src, P.fec_tag(idx), idx, gidx, gstart,
                        [len(p) for p in group], bytes(parity))))
                gidx += 1
        # Reuse one L2 socket for all video fragments; opening a new Scapy
        # socket per 25 fps frame is too slow on Windows/Npcap.
        for f in frames:
            self.tx.send(f)
        for f in fec_frames:
            self.tx.send(f)
        self.stats["frags"] += total
        self.stats["video_fec_pkts"] += len(fec_frames)
        self.latest_idx = idx
        self.stats["frames"] += 1
        self.stats["video_bytes"] += len(au)
        if self.args.video_retx and self.args.video_pto_ms > 0:
            self._arm_video_pto(idx)

    def _arm_video_pto(self, idx):
        """Arm the first-feedback timeout for one frame."""
        with self.video_lock:
            st = self.video_frames.get(idx)
            if not st:
                return
            timer = st.get("pto_timer")
            if timer is not None:
                timer.cancel()
            timer = threading.Timer(self.args.video_pto_ms / 1000.0,
                                    self._video_pto_tick, args=(idx,))
            timer.daemon = True
            st["pto_timer"] = timer
            timer.start()

    def _video_pto_tick(self, idx):
        """No bitmap at all for this frame -> ask the gateway to resend one."""
        now_ns = time.monotonic_ns()
        with self.video_lock:
            st = self.video_frames.get(idx)
            if not st or st.get("acked") or st.get("dropped"):
                return
            if st.get("last_bitmap_ns") is not None:
                return
            age_ms = (now_ns - st["sent_ns"]) / 1e6
            if (age_ms > self.args.video_deadline_ms
                    or st.get("pto_rounds", 0) >=
                    self.args.video_pto_max_rounds):
                st["dropped"] = True
                st["pto_timer"] = None
                self.stats["video_frames_dropped"] += 1
                self.stats["video_pto_expired"] += 1
                return
            request = Ether(P.video_ack_req(
                self.dst, self.src, P.ctrl_tag(idx), idx))
            st["pto_rounds"] = st.get("pto_rounds", 0) + 1
            rounds_left = (st["pto_rounds"] <
                           self.args.video_pto_max_rounds)
            delay_ms = (self.args.video_pto_interval_ms if rounds_left else
                        max(1.0, self.args.video_deadline_ms - age_ms))
            timer = threading.Timer(delay_ms / 1000.0,
                                    self._video_pto_tick, args=(idx,))
            timer.daemon = True
            st["pto_timer"] = timer
            timer.start()
        try:
            self.tx.send(request)
            self.stats["video_pto_requests"] += 1
        except Exception as exc:
            print(f"video PTO request error: {exc}", flush=True)

    # ---- question ------------------------------------------------------
    def _ask(self, text, meta=None):
        if self.latest_idx is None:
            print("no video frame yet", flush=True)
            return
        idx = self.latest_idx
        self.qid += 1
        qid = self.qid
        tag = P.question_tag(qid)
        t0 = time.perf_counter_ns()
        frame = P.question(self.dst, self.src, tag, qid, idx, 0, t0, text)
        self.qframes[tag] = frame
        self.qids_sent.append(qid)
        self.qsender.send(tag, 1, frame)
        sendp(Ether(frame), iface=self.iface, verbose=False)
        meta = meta or {}
        self.qinfo[qid] = {"tag": tag, "t0": t0, "first": None, "last": None,
                           "chunks": 0, "texts": {}, "idx": idx,
                           "question_id": meta.get("question_id"),
                           "ground_truth": meta.get("ground_truth"),
                           "correct": None, "answer": None}
        self.stats["questions"] += 1
        print(f"[qid {qid}] ask (frame {idx}): {text[:120]!r}", flush=True)

    # ---- main loop -----------------------------------------------------
    def run(self):
        if self.video_path:
            self._run_dataset()
            return
        print(f"camera iface={self.iface} src={self.src_mac} "
              f"camera={self.args.camera}", flush=True)
        q = self.questions
        if self.args.question:
            # automated one-shot after warmup
            warmup_end = time.time() + self.args.warmup
            asked = False
            answer_deadline = None
            while not self.stop:
                ok, bgr = self.cap.read()
                if not ok:
                    break
                self._send_frame(bgr)
                if not self.args.no_preview:
                    cv2.imshow("RTC camera", bgr)
                    cv2.waitKey(1)
                if not asked and time.time() >= warmup_end:
                    self._ask(self.args.question)
                    asked = True
                    answer_deadline = time.time() + self.args.timeout
                self._drain_events()
                time.sleep(max(0.0, 1.0 / self.args.fps - 0.02))
                try:
                    qid, text = self.answers.get_nowait()
                    print(f"ANSWER: {text}", flush=True)
                    break
                except queue.Empty:
                    pass
                if answer_deadline and time.time() > answer_deadline:
                    print("TIMEOUT waiting for answer", flush=True)
                    break
            self._shutdown()
            return

        # interactive console input thread
        def input_loop():
            while not self.stop:
                try:
                    text = input("问题> ").strip()
                except EOFError:
                    break
                if not text:
                    continue
                if text.lower() in ("q", "quit", "exit"):
                    self.stop = True
                    break
                q.put(text)
        threading.Thread(target=input_loop, daemon=True).start()
        try:
            while not self.stop:
                ok, bgr = self.cap.read()
                if not ok:
                    break
                self._send_frame(bgr)
                while True:
                    try:
                        text = q.get_nowait()
                    except queue.Empty:
                        break
                    self._ask(text)
                self._drain_events()
                if not self.args.no_preview:
                    disp = bgr
                    if self.last_text and time.time() - self.last_text_t < 6:
                        cv2.putText(disp, self.last_text[:40], (10, 30),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                                    (0, 255, 0), 2)
                    cv2.imshow("RTC camera", disp)
                    if cv2.waitKey(1) & 0xFF == 27:
                        break
                time.sleep(max(0.0, 1.0 / self.args.fps - 0.02))
                try:
                    qid, text = self.answers.get_nowait()
                    print(f"[qid {qid}] final: {text}", flush=True)
                except queue.Empty:
                    pass
        except KeyboardInterrupt:
            pass
        self._shutdown()

    def _run_dataset(self):
        questions = load_questions(self.args.questions, self.args.sample,
                                   self.args.max_questions)
        if not questions:
            raise SystemExit("no questions loaded")
        self.dataset_questions = len(questions)
        print(f"[dataset] {self.video_path}: {len(questions)} questions, "
              f"fps={self.source_fps} video_retx={self.args.video_retx}",
              flush=True)
        start = time.monotonic()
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
                    time.sleep(min(0.05, due - now))
                # Frame admission (target FPS / source FPS), as in GameServer.
                self.credit = min(2.0, self.credit + self.fps / self.source_fps)
                if self.credit >= 1.0:
                    self.credit -= 1.0
                    self._send_frame(bgr)
                while next_q < len(questions) and video_time >= questions[next_q]["time_s"]:
                    q = questions[next_q]
                    self._ask(make_prompt(q), {
                        "question_id": q["id"],
                        "ground_truth": q["answer"],
                    })
                    next_q += 1
                self._drain_events()
                now = time.monotonic()
                if now >= next_sample:
                    cur = (self.stats["frames"], self.stats["video_bytes"])
                    self.timeline.append({
                        "t": round(now - start, 2),
                        "fps": round((cur[0] - last_sample[0]), 2),
                        "kbps": round((cur[1] - last_sample[1]) * 8.0 / 1000.0, 1),
                        "target_kbps": self.target_kbps,
                        "fec_group": self.fec_group,
                        "fec_rate": round(self.last_fec_rate, 4),
                        "fec_count": self.last_fec_count,
                    })
                    last_sample = cur
                    next_sample += 1.0
                if now - start > stop_after:
                    break
                if not self.args.no_preview:
                    cv2.imshow("RTC dataset", bgr)
                    if cv2.waitKey(1) & 0xFF == 27:
                        break
        except KeyboardInterrupt:
            pass
        # Give in-flight answers a little time to finish.
        end = time.monotonic() + self.args.timeout
        while time.monotonic() < end and not self.stop:
            self._drain_events()
            try:
                self.answers.get_nowait()
            except queue.Empty:
                pass
            time.sleep(0.05)
        self._shutdown()

    def _handle_video_mac_event(self, evt):
        """React to OW3's per-fragment wifi_dscp ACK.

        The application bitmap is still the end-to-end authority.  This path
        only adds an early retransmit when the *first* Wi-Fi hop reports a
        failed/dropped MPDU, so the sender does not wait for the next 40 ms
        bitmap from the gateway.
        """
        if not (self.args.mac_feedback and self.args.video_retx):
            return
        tag = int(evt.get("tag", 0))
        if tag == 0 or (tag & 0xC0000000):
            return
        if int(evt.get("stage", -1)) != 2:
            return
        idx = (tag >> 16) & 0xFFFF
        fi = tag & 0xFFFF
        send_frame = None
        with self.video_lock:
            st = self.video_frames.get(idx)
            if not st or st.get("acked") or fi >= len(st.get("parts", [])):
                return
            if evt.get("acked"):
                st.setdefault("mac_acked", set()).add(fi)
                self.stats["video_mac_acked"] += 1
                return
            if evt.get("dropped"):
                self.stats["video_mac_dropped"] += 1
            else:
                self.stats["video_mac_failed"] += 1
            # A frame older than the video deadline is useless to the
            # gateway (t_encode + DDL already passed): do not amplify the
            # congestion by resending its fragments.
            age_ms = (time.monotonic_ns() - st["sent_ns"]) / 1e6
            if age_ms > self.args.video_deadline_ms:
                self.stats["video_mac_retx_stale"] = (
                    self.stats.get("video_mac_retx_stale", 0) + 1)
                return
            counts = st.setdefault("mac_retx_count", {})
            if counts.get(fi, 0) >= self.args.video_max_rounds:
                return
            counts[fi] = counts.get(fi, 0) + 1
            send_frame = Ether(P.video_frag(
                self.dst, self.src, tag, idx, st["pts_us"], fi,
                st["total"], st["parts"][fi], st.get("t_send_ns", 0)))
        try:
            self.tx.send(send_frame)
            self.stats["video_mac_retx_frags"] += 1
        except Exception as exc:
            print(f"video MAC retx error: {exc}", flush=True)

    def _drain_events(self):
        while True:
            try:
                evt = self.events.get_nowait()
            except queue.Empty:
                break
            cls = int(evt.get("tag", 0)) & 0xC0000000
            if cls == 0x40000000:
                self.qsender.on_event(evt)
            elif cls == 0 and evt.get("tag"):
                self._handle_video_mac_event(evt)
        for tag in self.qsender.poll():
            if tag in self.qframes:
                sendp(Ether(self.qframes[tag]), iface=self.iface, verbose=False)
                print(f"RETX question tag={tag}", flush=True)

    def _shutdown(self):
        self.stop = True
        try:
            self.sniffer.stop()
        except Exception:
            pass
        self.cap.release()
        if not self.args.no_preview:
            cv2.destroyAllWindows()
        self.udp.close()
        try:
            self.tx.close()
        except Exception:
            pass
        self.stats["fb"] = self.fb_receiver.stats
        out = {
            "label": self.label,
            "video": self.video_path,
            "video_retx": self.args.video_retx,
            "video_group_rtx": bool(self.args.video_group_rtx),
            "video_pto_ms": self.args.video_pto_ms,
            "video_retx_min_interval_ms": self.args.video_retx_min_interval_ms,
            "fec": bool(self.args.fec),
            "fec_mode": ("off" if not self.args.fec else
                         "fixed" if self.args.fixed_fec else "dynamic"),
            "fixed_fec_group": (int(self.args.fixed_fec_group)
                                if self.args.fixed_fec else None),
            "fixed_fec_count": (int(self.args.fixed_fec_count)
                                if self.args.fixed_fec else None),
            "vid_payload": int(P.VID_PAYLOAD),
            "obss_expected": self.args.obss_note or None,
            "source_fps": self.source_fps,
            "source_w": self.source_w,
            "source_h": self.source_h,
            "dataset_questions": self.dataset_questions,
            "final_fps": self.fps,
            "final_target_kbps": self.target_kbps,
            "video_codec": "h264",
            "h264_gop": self.args.gop,
            "stats": self.stats,
            "timeline": self.timeline,
        }
        # blind-spot statistics: every (qid, seq) actually received and
        # every question qid sent (compared offline against gateway ledger)
        self.stats["answers_rx"] = [[q, sorted(v)]
                                    for q, v in sorted(self.recv.items())]
        self.stats["questions_sent_qids"] = list(self.qids_sent)
        if self.args.output:
            with open(self.args.output, "w", encoding="utf-8") as fh:
                json.dump(out, fh, ensure_ascii=False, indent=2)
            print(f"[out] {self.args.output}", flush=True)
        print("stats:", {k: v for k, v in self.stats.items()
                          if k not in ("ttft", "itl", "answers_final",
                                       "answers_rx")},
              flush=True)
        if self.stats["ttft"]:
            print(f"TTFT p50={statistics.median(self.stats['ttft']):.1f}ms "
                  f"n={len(self.stats['ttft'])}", flush=True)
        if self.stats["itl"]:
            print(f"ITL p50={statistics.median(self.stats['itl']):.2f}ms "
                  f"n={len(self.stats['itl'])}", flush=True)


def main():
    # CSV question text can contain characters the Windows GBK console
    # cannot encode; never let a diagnostic print kill a long run.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--video", default=None,
                    help="replay a video file instead of the live camera")
    ap.add_argument("--questions", default=None,
                    help="dataset CSV for --video replay")
    ap.add_argument("--sample", type=int, default=1)
    ap.add_argument("--max-questions", type=int, default=0)
    ap.add_argument("--duration", type=float, default=0.0,
                    help="stop after this many playback seconds (0=until last question)")
    ap.add_argument("--fps", type=float, default=5.0,
                    help="camera/source FPS; dataset source is normally 25")
    ap.add_argument("--source-fps", type=float, default=0.0)
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--label", default="", help="run label stored in the JSON")
    ap.add_argument("--obss-note", default="",
                    help="free-form note, e.g. 'OBSS on, ch6'")
    ap.add_argument("--target-bitrate", type=int, default=6000,
                    help="H.264 target video bitrate in kbps")
    ap.add_argument("--vid-payload", type=int, default=1400,
                    help="video fragment payload bytes; 2246 makes a 2296-byte "
                         "L2 frame (jumbo test only; FEC packets may exceed it)")
    ap.add_argument("--gop", type=int, default=25,
                    help="H.264 keyframe interval in frames (25 = 1 s @ 25 fps)")
    ap.add_argument("--video-deadline-ms", type=float, default=100.0)
    ap.add_argument("--app-ack", dest="app_ack", action="store_true",
                    default=False,
                    help="发送应用层 ACK(0x88B8)；仿真口径默认不发")
    ap.add_argument("--video-rto-ms", type=float, default=0.0,
                    help="wait this long after first missing fragment before RTX")
    ap.add_argument("--video-pto-ms", type=float, default=50.0,
                    help="ask for a bitmap if none arrived this long after the "
                         "frame was sent (0=disable)")
    ap.add_argument("--video-pto-interval-ms", type=float, default=15.0,
                    help="gap between PTO bitmap requests")
    ap.add_argument("--video-pto-max-rounds", type=int, default=2,
                    help="max bitmap requests per frame before giving up")
    ap.add_argument("--video-retx-min-interval-ms", type=float, default=15.0,
                    help="per-fragment minimum gap between retransmissions")
    ap.add_argument("--video-group-rtx", dest="video_group_rtx",
                    action="store_true", default=False,
                    help="deprecated/no-op: only unacked fragments are "
                         "retransmitted (simulation-consistent)")
    ap.add_argument("--no-video-group-rtx", dest="video_group_rtx",
                    action="store_false")
    ap.add_argument("--video-max-rounds", type=int, default=3)
    ap.add_argument("--fec", dest="fec", action="store_true", default=True,
                    help="send XOR FEC packets (default)")
    ap.add_argument("--no-fec", dest="fec", action="store_false",
                    help="disable FEC (needed for 2296-byte jumbo probes)")
    ap.add_argument("--fixed-fec", dest="fixed_fec", action="store_true",
                    default=False,
                    help="use fixed group/count instead of the dynamic table")
    ap.add_argument("--fixed-fec-group", type=int, default=10,
                    help="fixed FEC group size (default 10)")
    ap.add_argument("--fixed-fec-count", type=int, default=1,
                    help="fixed parity packets per group (default 1)")
    ap.add_argument("--video-retx", dest="video_retx", action="store_true",
                    default=True, help="0x88B7 bitmap-driven frame repair (default)")
    ap.add_argument("--no-video-retx", dest="video_retx", action="store_false",
                    help="ignore 0x88B7 ACKs; send each fragment once")
    ap.add_argument("--mac-feedback", dest="mac_feedback",
                    action="store_true", default=True,
                    help="consume OW3 wifi_dscp events for immediate video RTX (default)")
    ap.add_argument("--no-mac-feedback", dest="mac_feedback",
                    action="store_false",
                    help="ignore OW3 MAC events; use only the application bitmap")
    ap.add_argument("--dst-mac", default=ORIN_MAC)
    ap.add_argument("--port", type=int, default=9999)
    ap.add_argument("--question", default=None,
                    help="one-shot question; omit for interactive mode")
    ap.add_argument("--warmup", type=float, default=2.0)
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument("--no-preview", action="store_true")
    ap.add_argument("--output", default=None)
    args = ap.parse_args()
    if args.video and not args.questions:
        raise SystemExit("--video requires --questions CSV")
    CameraClient(args).run()


if __name__ == "__main__":
    main()
