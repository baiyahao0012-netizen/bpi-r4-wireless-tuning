#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RTC video reliability engine carried over UDP (sim SOTA-arm equivalent).

The simulator's SOTA arm keeps the full RTC stack (fragmentation, XOR FEC,
0x88B7 bitmaps/PTO, selective retransmission) and only swaps the transport to
UDP/IP.  This module brings the same stack to the hardware traditional arm:
an entire RTCP frame (14-byte Ether header + RTCP + body, zero MACs) is used
as the UDP payload so both ends reuse rtc_proto.parse/serialisation unchanged.

Sender (client side): fragments an H.264 access unit, appends fixed XOR FEC
parity (group N + count), starts a per-frame PTO that asks the gateway for a
bitmap (T_VIDEO_ACK_REQ), and retransmits fragments missing from the returned
bitmap (bounded rounds, min-interval).  Bounded per-frame lifetime.

Receiver (gateway side): reassembly, XOR FEC recovery, encode-based 100 ms
deadline (median skew self-calibration identical to rtc_gateway_orin),
bitmap service for PTO, proactive bitmaps near the deadline, decode
notification (T_FRAME_ACK) and expiry accounting (video_expired).
"""

import collections
import socket
import statistics
import struct
import threading
import time

import rtc_proto as P

ZERO = b"\x00" * 6  # raw 6-byte MAC (rtc_proto works on bytes)


def _now_mono():
    return time.monotonic()


class RtcVideoSenderUdp:
    """Client-side RTC video sender over a (bound) UDP socket."""

    def __init__(self, sock, stats, fec_group=10, fec_count=1,
                 pto_ms=50.0, pto_interval_ms=15.0, pto_max_rounds=2,
                 retx_min_interval_ms=15.0, max_rounds=3,
                 vid_payload=None):
        self.sock = sock
        self.stats = stats
        self.fec_group = fec_group
        self.fec_count = fec_count
        self.pto_ms = pto_ms
        self.pto_interval_ms = pto_interval_ms
        self.pto_max_rounds = pto_max_rounds
        self.retx_min_interval_ms = retx_min_interval_ms
        self.max_rounds = max_rounds
        self.vid_payload = vid_payload or P.VID_PAYLOAD
        self.peer = None
        self.frames = {}
        self.lock = threading.Lock()
        self.frame_idx = 0
        for k in ("video_fec_pkts", "video_pto_requests", "video_pto_expired",
                  "video_frame_acks", "video_retx_frags",
                  "video_retx_skipped_interval", "video_frames_acked",
                  "video_frames_dropped"):
            stats.setdefault(k, 0)

    def set_peer(self, addr):
        self.peer = addr

    def start(self):
        threading.Thread(target=self._rx_loop, daemon=True).start()

    # ------------------------------------------------------------- tx
    def _send(self, raw):
        if self.peer is None:
            return False
        try:
            self.sock.sendto(raw, self.peer)
            return True
        except OSError:
            return False

    def send_frame(self, au, pts_us):
        self.frame_idx += 1
        idx = self.frame_idx & 0xFFFF
        total = (len(au) + self.vid_payload - 1) // self.vid_payload
        if total <= 0 or total > 2048:
            return
        parts = [au[i * self.vid_payload:(i + 1) * self.vid_payload]
                 for i in range(total)]
        t_send = time.time_ns()
        st = {"parts": parts, "total": total, "pts_us": pts_us,
              "t_send_ns": t_send, "sent_ns": _now_mono(),
              "acked": False, "rounds": 0, "last_bitmap_ns": None,
              "pto_rounds": 0, "last_retx_ns": {}}
        with self.lock:
            self.frames[idx] = st
            while len(self.frames) > 96:
                old = min(self.frames)
                self.frames.pop(old, None)
        data = [bytes(P.video_frag(ZERO, ZERO, P.video_tag(idx, fi), idx,
                                   pts_us, fi, total, parts[fi], t_send))
                for fi in range(total)]
        fec = []
        if self.fec_count > 0 and total > 1:
            group_size = min(total, max(1, self.fec_group))
            gidx = 0
            for gstart in range(0, total, group_size):
                group = parts[gstart:gstart + group_size]
                maxlen = max(len(p) for p in group)
                parity = bytearray(maxlen)
                for p in group:
                    for i, b in enumerate(p):
                        parity[i] ^= b
                count = min(len(group), self.fec_count)
                for _ in range(count):
                    fec.append(bytes(P.fec_packet(
                        ZERO, ZERO, P.fec_tag(idx), idx, gidx, gstart,
                        [len(p) for p in group], bytes(parity))))
                gidx += 1
        # Data first, FEC after (the receiver can otherwise "recover" a
        # fragment that is merely still in flight, then take the late
        # original as a straggler).
        for raw in data:
            self._send(raw)
        sent_fec = 0
        for raw in fec:
            if self._send(raw):
                sent_fec += 1
        fec = [1] * sent_fec
        self.stats["video_fec_pkts"] += len(fec)
        self.stats["frags"] = self.stats.get("frags", 0) + total
        self.stats["video_bytes"] = self.stats.get("video_bytes", 0) + len(au)
        self.stats["video_packets"] = self.stats.get("video_packets", 0) + \
            total + len(fec)
        self.stats["frames"] = self.stats.get("frames", 0) + 1
        self.stats["video_frames_sent"] = \
            self.stats.get("video_frames_sent", 0) + 1
        if self.pto_ms > 0:
            self._arm_pto(idx)
        self.latest_idx = idx

    # ------------------------------------------------------------- rx
    def _rx_loop(self):
        while True:
            try:
                data, _ = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                return
            p = P.parse(data)
            if not p:
                continue
            t = p.get("type")
            if t == "video_ack":
                self._on_bitmap(p)
            elif t == "frame_ack":
                idx = p["frame_idx"] & 0xFFFF
                with self.lock:
                    st = self.frames.get(idx)
                    if st is not None:
                        st["acked"] = True
                self.stats["video_frame_acks"] += 1

    def _on_bitmap(self, p):
        idx = p["frame_idx"] & 0xFFFF
        bitmap = p["bitmap"]
        total = p["frag_total"]
        now = _now_mono()
        sends = []
        with self.lock:
            st = self.frames.get(idx)
            if st is None or st.get("acked"):
                return
            st["last_bitmap_ns"] = now
            if total != st["total"]:
                return
            missing = [fi for fi in range(st["total"])
                       if not P.bitmap_has(bitmap, fi)]
            if not missing:
                st["acked"] = True
                self.stats["video_frames_acked"] += 1
                return
            if st["rounds"] >= self.max_rounds:
                st["acked"] = True
                self.stats["video_frames_dropped"] += 1
                return
            st["rounds"] += 1
            last = st["last_retx_ns"]
            min_gap = self.retx_min_interval_ms / 1000.0
            eligible = [fi for fi in missing
                        if now - last.get(fi, 0) >= min_gap]
            self.stats["video_retx_skipped_interval"] += len(missing) - len(eligible)
            for fi in eligible:
                last[fi] = now
                sends.append(bytes(P.video_frag(
                    ZERO, ZERO, P.video_tag(idx, fi), idx, st["pts_us"], fi,
                    st["total"], st["parts"][fi], st["t_send_ns"])))
        for raw in sends:
            self._send(raw)
        self.stats["video_retx_frags"] += len(sends)

    def _arm_pto(self, idx):
        t = threading.Timer(self.pto_ms / 1000.0, self._pto_tick, args=(idx,))
        t.daemon = True
        t.start()

    def _pto_tick(self, idx):
        with self.lock:
            st = self.frames.get(idx)
            if st is None or st.get("acked"):
                return
            if st.get("last_bitmap_ns") is not None:
                return
            if st["pto_rounds"] >= self.pto_max_rounds:
                st["acked"] = True
                self.stats["video_pto_expired"] += 1
                self.stats["video_frames_dropped"] += 1
                return
            st["pto_rounds"] += 1
            rounds_left = self.pto_max_rounds - st["pto_rounds"]
        raw = bytes(P.video_ack_req(ZERO, ZERO, P.ctrl_tag(idx), idx))
        if self._send(raw):
            self.stats["video_pto_requests"] += 1
        delay = (self.pto_interval_ms if rounds_left else
                 self.pto_interval_ms * 2) / 1000.0
        t = threading.Timer(delay, self._pto_tick, args=(idx,))
        t.daemon = True
        t.start()


class RtcVideoReceiverUdp:
    """Gateway-side RTC video receiver over a (bound) UDP socket."""

    def __init__(self, sock, stats, deadline_ms=100.0, on_au=None,
                 max_frames=128):
        self.sock = sock
        self.stats = stats
        self.deadline = deadline_ms / 1000.0
        self.on_au = on_au
        self.max_frames = max_frames
        self.frames = {}
        self.lock = threading.Lock()
        self.peer = None
        self._skew = collections.deque(maxlen=64)
        self._recent_done = collections.OrderedDict()
        self._stop = False
        for k in ("video_frames", "video_frags", "video_bytes",
                  "video_incomplete", "video_expired", "frame_acks",
                  "video_ack_req_served", "video_ack_req_missed",
                  "video_fec_pkts", "video_fec_recovered",
                  "video_dup_frags", "video_deadline_encode_base",
                  "video_deadline_arrival_base"):
            stats.setdefault(k, 0)

    def start(self):
        threading.Thread(target=self._rx_loop, daemon=True).start()
        threading.Thread(target=self._timer_loop, daemon=True).start()

    # -------------------------------------------------- deadline (encode)
    def _deadline_from_send(self, t_send_ns):
        now_mono = _now_mono()
        try:
            t_send = int(t_send_ns or 0)
        except (TypeError, ValueError):
            t_send = 0
        if t_send <= 0:
            self.stats["video_deadline_arrival_base"] += 1
            return now_mono + self.deadline
        now_ns = time.time_ns()
        skew_ns = now_ns - t_send
        if abs(skew_ns) < 50_000_000:
            self.stats["video_deadline_encode_base"] += 1
            return now_mono + (t_send + int(self.deadline * 1e9) - now_ns) / 1e9
        self._skew.append(skew_ns)
        if len(self._skew) >= 5:
            med = statistics.median(self._skew)
            self.stats["video_deadline_encode_base"] += 1
            return now_mono + (t_send + int(self.deadline * 1e9)
                               - (now_ns - med)) / 1e9
        self.stats["video_deadline_arrival_base"] += 1
        return now_mono + self.deadline

    # ------------------------------------------------------------- rx
    def _rx_loop(self):
        while not self._stop:
            try:
                data, addr = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                return
            self.peer = addr
            p = P.parse(data)
            if not p:
                continue
            t = p.get("type")
            if t == "video":
                self._on_frag(p)
            elif t == "fec":
                self._on_fec(p)
            elif t == "video_ack_req":
                self._on_ack_req(p)

    def _on_frag(self, p):
        idx = p["frame_idx"] & 0xFFFF
        done = None
        now = _now_mono()
        with self.lock:
            st = self.frames.get(idx)
            if st is None:
                if idx in self._recent_done:
                    self.stats["video_dup_frags"] += 1
                    return
                st = {"total": p["frag_total"], "parts": {}, "fec": {},
                      "first": now,
                      "deadline": self._deadline_from_send(p["t_send"]),
                      "bitmap_rounds": 0, "t_send": p["t_send"]}
                self.frames[idx] = st
                self._prune_locked(now)
            elif not st["total"]:
                st["total"] = p["frag_total"]
            if p["frag_idx"] in st["parts"]:
                self.stats["video_dup_frags"] += 1
            else:
                st["parts"][p["frag_idx"]] = p["payload"]
                self.stats["video_frags"] += 1
                self.stats["video_bytes"] += len(p["payload"])
            done = self._maybe_complete_locked(idx, st)
            if done is None and st["fec"]:
                done = self._try_fec_locked(idx, st)
        if done is not None:
            self._finish(idx, done)

    def _on_fec(self, p):
        idx = p["frame_idx"] & 0xFFFF
        done = None
        now = _now_mono()
        with self.lock:
            st = self.frames.get(idx)
            if st is None:
                if idx in self._recent_done:
                    return
                st = {"total": 0, "parts": {}, "fec": {}, "first": now,
                      "deadline": self._deadline_from_send(p["t_send"]),
                      "bitmap_rounds": 0, "t_send": p["t_send"]}
                self.frames[idx] = st
            self.stats["video_fec_pkts"] += 1
            st["fec"][(p["group_idx"], p["start_idx"])] = (
                p["data_lens"], p["payload"])
            done = self._try_fec_locked(idx, st)
        if done is not None:
            self._finish(idx, done)

    def _maybe_complete_locked(self, idx, st):
        total = st["total"]
        if total and len(st["parts"]) >= total:
            au = b"".join(st["parts"][i] for i in sorted(st["parts"]))
            self.frames.pop(idx, None)
            return au
        return None

    def _try_fec_locked(self, idx, st):
        for (gidx, start), (lens, parity) in list(st["fec"].items()):
            group = [start + j for j in range(len(lens))]
            missing = [fi for fi in group if fi not in st["parts"]]
            if len(missing) != 1:
                continue
            mfi = missing[0]
            rec = bytearray(parity)
            for fi in group:
                if fi == mfi or fi not in st["parts"]:
                    continue
                data = st["parts"][fi]
                for i, b in enumerate(data):
                    if i < len(rec):
                        rec[i] ^= b
            plen = lens[mfi - start]
            st["parts"][mfi] = bytes(rec[:plen])
            self.stats["video_fec_recovered"] += 1
            self.stats["video_frags"] += 1
            if st["total"] and len(st["parts"]) >= st["total"]:
                au = b"".join(st["parts"][i] for i in sorted(st["parts"]))
                self.frames.pop(idx, None)
                return au
        return None

    def _finish(self, idx, au):
        self._recent_done[idx] = True
        while len(self._recent_done) > 256:
            self._recent_done.popitem(last=False)
        self.stats["video_frames_rx"] = \
            self.stats.get("video_frames_rx", 0) + 1
        if self.peer is not None:
            raw = bytes(P.frame_ack(ZERO, ZERO, P.ctrl_tag(idx), idx,
                                    time.time_ns()))
            try:
                self.sock.sendto(raw, self.peer)
                self.stats["frame_acks"] += 1
            except OSError:
                pass
        if self.on_au is not None:
            try:
                self.on_au(idx, au)
            except Exception as exc:  # decode errors must not kill rx
                print("on_au error:", exc, flush=True)

    def _send_bitmap_locked(self, idx, st):
        total = st["total"]
        bitmap = bytearray((total + 7) // 8)
        for fi in st["parts"]:
            if fi < total:
                bitmap[fi >> 3] |= 1 << (fi & 7)
        raw = bytes(P.video_ack(ZERO, ZERO, P.ctrl_tag(idx), idx, 0, 0,
                                total, bytes(bitmap)))
        try:
            if self.peer is not None:
                self.sock.sendto(raw, self.peer)
        except OSError:
            pass

    def _on_ack_req(self, p):
        idx = p["frame_idx"] & 0xFFFF
        with self.lock:
            st = self.frames.get(idx)
            if st is None:
                self.stats["video_ack_req_missed"] += 1
                return
            self.stats["video_ack_req_served"] += 1
            self._send_bitmap_locked(idx, st)

    def _prune_locked(self, now):
        if len(self.frames) <= self.max_frames:
            return
        old = [k for k, st in self.frames.items() if now >= st["deadline"]]
        for k in old:
            self.frames.pop(k, None)
            self.stats["video_expired"] += 1
        while len(self.frames) > self.max_frames:
            k = min(self.frames)
            self.frames.pop(k, None)
            self.stats["video_incomplete"] += 1

    def _timer_loop(self):
        while not self._stop:
            time.sleep(0.01)
            now = _now_mono()
            expired = []
            bitmaps = []
            with self.lock:
                for idx, st in list(self.frames.items()):
                    if now >= st["deadline"]:
                        self.frames.pop(idx, None)
                        self.stats["video_expired"] += 1
                        continue
                    # proactive bitmap past 60% of the frame's lifetime
                    if st["bitmap_rounds"] < 2:
                        life = st["deadline"] - st["first"]
                        if life > 0 and now - st["first"] > 0.6 * life:
                            st["bitmap_rounds"] += 1
                            bitmaps.append(idx)
                for idx in bitmaps:
                    st = self.frames.get(idx)
                    if st is not None:
                        self._send_bitmap_locked(idx, st)
            _ = expired
