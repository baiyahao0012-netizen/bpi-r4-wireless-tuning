#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Laptop-side RTC client: send tagged video/questions, receive answers, ACK.

Runs on Windows (Scapy/Npcap).  Uses the OW3 wifi_dscp events for the question
retransmission state machine.
"""

import argparse
import csv
import os
import queue
import socket
import struct
import sys
import threading
import time

from scapy.all import AsyncSniffer, Ether, Raw, sendp
from scapy.arch.windows import get_windows_if_list

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rtc_proto as P
from rtc_state import ReliableSender

EVT_FMT = "<IHHQQIIHBBBBBBHH"
ORIN_MAC = "4c:bb:47:4c:5f:34"


def pick_iface():
    for w in get_windows_if_list():
        desc = (w.get("description") or "").lower()
        if "realtek pcie gbe" in desc or "intel(r) ethernet" in desc:
            return r"\Device\NPF_" + w["guid"], w.get("mac")
    raise SystemExit("no wired Ethernet interface found")


def load_questions(path, limit):
    rows = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            try:
                t = int(float(r["t_sec"]))
            except Exception:
                continue
            rows.append({"t": t, "frame": r["frame"], "q": r["question"]})
    rows.sort(key=lambda x: x["t"])
    return rows[:limit] if limit else rows


def frame_index(name):
    # f_005.jpg -> 5
    digits = "".join(ch for ch in os.path.basename(name) if ch.isdigit())
    return int(digits) if digits else 0


class Client:
    def __init__(self, args):
        self.args = args
        self.iface, self.src_mac = pick_iface()
        self.src = P.mac(self.src_mac)
        self.dst = P.mac(args.dst_mac)
        self.questions = load_questions(args.questions, args.max_questions)
        self.frames = {}
        for name in os.listdir(args.frames_dir):
            if name.lower().endswith((".jpg", ".jpeg")):
                idx = frame_index(name)
                with open(os.path.join(args.frames_dir, name), "rb") as f:
                    self.frames[idx] = f.read()
        self.qinfo = {}
        self.recv = {}
        self.ack_lock = threading.Lock()
        self.stats = {"video_frags": 0, "questions": 0, "answers": 0,
                      "ttft": [], "itl": []}
        self.qsender = ReliableSender(require_e2e=True, send_timeout=0.300,
                                      e2e_timeout=0.800, depth=64, max_retries=8)
        self.qframes = {}
        self.frame_sent = {}
        self.events = queue.Queue()
        self.stop = False
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.udp.bind(("0.0.0.0", args.port))
        self.udp.settimeout(0.5)
        threading.Thread(target=self._udp_loop, daemon=True).start()

    def _udp_loop(self):
        while not self.stop:
            try:
                data, _ = self.udp.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(data) < struct.calcsize(EVT_FMT):
                continue
            (magic, ver, ln, t_mono, t_real, tag, ifindex, flen,
             direction, stage, acked, dropped, retry, tid, rate, res) = \
                struct.unpack(EVT_FMT, data)
            if magic != 0x52544346:
                continue
            if direction == 0:  # TX events for our frames
                self.events.put({"tag": tag, "stage": stage, "dir": 0,
                                 "acked": acked, "dropped": dropped,
                                 "retry": retry})

    def _send_video(self, idx):
        jpeg = self.frames.get(idx)
        if not jpeg:
            print(f"no frame {idx}", flush=True)
            return
        total = (len(jpeg) + P.VID_PAYLOAD - 1) // P.VID_PAYLOAD
        for fi in range(total):
            chunk = jpeg[fi * P.VID_PAYLOAD:(fi + 1) * P.VID_PAYLOAD]
            tag = P.video_tag(idx, fi)
            frame = P.video_frag(self.dst, self.src, tag, idx, idx * 1_000_000,
                                 fi, total, chunk)
            sendp(Ether(frame), iface=self.iface, verbose=False)
            self.stats["video_frags"] += 1
            time.sleep(0.001)  # avoid A-MSDU mixing with question/ACK frames
        self.frame_sent[idx] = time.time()
        print(f"video frame {idx}: {total} fragments, {len(jpeg)} bytes", flush=True)

    def _send_question(self, qid, row):
        tag = P.question_tag(qid)
        t0 = time.perf_counter_ns()
        fidx = frame_index(row["frame"])
        frame = P.question(self.dst, self.src, tag, qid, fidx,
                           fidx * 1_000_000, t0, row["q"])
        self.qframes[tag] = frame
        self.qsender.send(tag, 1, frame)
        sendp(Ether(frame), iface=self.iface, verbose=False)
        self.qinfo[qid] = {"tag": tag, "t0": t0, "first": None, "last": None,
                           "chunks": 0, "text": [], "fidx": fidx}
        self.stats["questions"] += 1
        print(f"question qid={qid} t={row['t']}s frame={fidx} text={row['q']!r}",
              flush=True)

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
        raw = bytes(pkt)
        p = P.parse(raw)
        if not p or p["type"] != "answer":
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
            # retransmission of a chunk we already have: ACK, do not append
            self._ack(qid)
            return
        now = time.perf_counter_ns()
        if info["first"] is None:
            info["first"] = now
            ttft = (now - info["t0"]) / 1e6
            self.stats["ttft"].append(ttft)
            print(f"qid={qid} TTFT={ttft:.1f}ms", flush=True)
            # the answer proves the question arrived; stop retransmitting it
            self.qsender.mark_e2e(info["tag"])
        if info["last"] is not None:
            self.stats["itl"].append((now - info["last"]) / 1e6)
        info["last"] = now
        info["chunks"] += 1
        if p["text"]:
            info["text"].append(p["text"])
        self.stats["answers"] += 1
        self._ack(qid)
        if p["flags"] & P.FLAG_FINAL:
            text = "".join(info["text"])
            print(f"qid={qid} FINAL chunks={info['chunks']} answer={text!r}",
                  flush=True)
            self.qsender.mark_e2e(info["tag"])

    def run(self):
        print(f"client iface={self.iface} src={self.src_mac}", flush=True)
        sniffer = AsyncSniffer(iface=self.iface, filter="ether proto 0x88b6",
                               prn=self._on_answer, store=False)
        sniffer.start()
        time.sleep(0.2)
        start = time.time()
        q_idx = 0
        next_frame_sent = set()
        # preload the frame for the first question
        if self.questions:
            self._send_video(frame_index(self.questions[0]["frame"]))
            next_frame_sent.add(frame_index(self.questions[0]["frame"]))
        try:
            while time.time() - start < self.args.duration:
                t = time.time() - start
                # questions
                while q_idx < len(self.questions) and t >= self.questions[q_idx]["t"]:
                    qid = q_idx + 1
                    self._send_question(qid, self.questions[q_idx])
                    time.sleep(0.002)
                    # preload the next question's frame
                    if q_idx + 1 < len(self.questions):
                        nxt = frame_index(self.questions[q_idx + 1]["frame"])
                        if nxt not in next_frame_sent:
                            self._send_video(nxt)
                            next_frame_sent.add(nxt)
                    q_idx += 1
                # refresh the current frame until its question (repairs loss)
                if self.questions:
                    cur = self.questions[min(q_idx, len(self.questions) - 1)]["frame"]
                    cur_idx = frame_index(cur)
                    if time.time() - self.frame_sent.get(cur_idx, 0) > 2.0:
                        self._send_video(cur_idx)
                # question MAC events + retransmits
                while True:
                    try:
                        evt = self.events.get_nowait()
                    except queue.Empty:
                        break
                    self.qsender.on_event(evt)
                for tag in self.qsender.poll():
                    if tag in self.qframes:
                        sendp(Ether(self.qframes[tag]), iface=self.iface, verbose=False)
                        print(f"RETX question tag={tag}", flush=True)
                time.sleep(0.01)
            # drain answers
            end = time.time() + self.args.wait
            while time.time() < end:
                while True:
                    try:
                        evt = self.events.get_nowait()
                    except queue.Empty:
                        break
                    self.qsender.on_event(evt)
                for tag in self.qsender.poll():
                    if tag in self.qframes:
                        sendp(Ether(self.qframes[tag]), iface=self.iface, verbose=False)
                time.sleep(0.02)
        finally:
            self.stop = True
            sniffer.stop()
            self.udp.close()
        print("stats:", self.stats, flush=True)
        if self.stats["ttft"]:
            vals = sorted(self.stats["ttft"])
            print(f"TTFT p50={vals[len(vals)//2]:.1f}ms "
                  f"max={vals[-1]:.1f}ms", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames-dir",
                    default=r"D:\Desktop\AI 辅助对话\视觉问答测试素材\frames")
    ap.add_argument("--questions",
                    default=r"D:\Desktop\AI 辅助对话\视觉问答测试素材\questions.csv")
    ap.add_argument("--dst-mac", default=ORIN_MAC)
    ap.add_argument("--port", type=int, default=9999)
    ap.add_argument("--duration", type=float, default=25.0)
    ap.add_argument("--wait", type=float, default=8.0)
    ap.add_argument("--max-questions", type=int, default=4)
    args = ap.parse_args()
    Client(args).run()


if __name__ == "__main__":
    main()
