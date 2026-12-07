#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Quick unit tests for video PTO + selective retransmission (no hardware).

Heavy imports of rtc_camera_client (av/cv2/numpy/scapy Windows glue) are
stubbed so this runs on plain Linux Python.
"""

import os
import sys
import threading
import time
import types
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# --- stub heavy / platform-specific imports before importing the client -----
scapy = types.ModuleType("scapy")
scapy_all = types.ModuleType("scapy.all")


class _Ether:
    def __init__(self, payload):
        self.payload = payload


class _AsyncSniffer:
    def __init__(self, *a, **k):
        pass


scapy_all.Ether = _Ether
scapy_all.sendp = lambda *a, **k: None
scapy_all.AsyncSniffer = _AsyncSniffer
scapy_all.conf = SimpleNamespace(L2socket=None)
scapy_all.get_windows_if_list = lambda: [] if hasattr(scapy_all, "__dict__") else []
scapy.arch = types.ModuleType("scapy.arch")
scapy_win = types.ModuleType("scapy.arch.windows")
scapy_win.get_windows_if_list = lambda: []
scapy.all = scapy_all
sys.modules["scapy"] = scapy
sys.modules["scapy.all"] = scapy_all
sys.modules["scapy.arch"] = scapy.arch
sys.modules["scapy.arch.windows"] = scapy_win
for _name in ("av", "cv2", "numpy"):
    sys.modules[_name] = types.ModuleType(_name)

import rtc_proto as P
import rtc_camera_client as CC


class FakeTimer:
    def __init__(self, delay, fn, args=()):
        self.delay = delay
        self.fn = fn
        self.args = args
        self.cancelled = False

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True


CC.threading = SimpleNamespace(Timer=FakeTimer, Lock=threading.Lock,
                               Thread=threading.Thread)


class FakeTx:
    def __init__(self):
        self.frames = []

    def send(self, frame):
        self.frames.append(frame)


def make_client():
    c = CC.CameraClient.__new__(CC.CameraClient)
    c.args = SimpleNamespace(
        video_retx=True, mac_feedback=False, video_pto_ms=50.0,
        video_pto_interval_ms=15.0, video_pto_max_rounds=2,
        video_deadline_ms=100.0, video_retx_min_interval_ms=15.0,
        video_group_rtx=False, video_rto_ms=0.0, video_max_rounds=3)
    c.video_lock = threading.Lock()
    c.stats = {
        "video_frames_dropped": 0, "video_frames_acked": 0,
        "video_pto_requests": 0, "video_pto_expired": 0,
        "video_retx_skipped_interval": 0, "video_retx_frags": 0,
        "video_mac_acked": 0, "video_mac_failed": 0,
        "video_mac_dropped": 0, "video_mac_retx_frags": 0,
    }
    c.dst = P.mac("4c:bb:47:4c:5f:34")
    c.src = P.mac("40:c2:ba:52:70:95")
    c.tx = FakeTx()
    c.iface = "dummy"
    c.video_frames = {}
    return c


def add_frame(c, idx=7, total=4):
    c.video_frames[idx] = {
        "total": total, "parts": [b"x"] * total, "pts_us": 0,
        "sent_ns": time.monotonic_ns(), "rounds": 0, "acked": False,
        "fec_group": 2, "last_bitmap_ns": None, "pto_rounds": 0,
        "pto_timer": None, "last_retx_ns": {},
    }


def test_pto_two_rounds_then_expire():
    c = make_client()
    add_frame(c)
    c._video_pto_tick(7)
    assert len(c.tx.frames) == 1
    req = P.parse(c.tx.frames[0].payload)
    assert req["type"] == "video_ack_req" and req["frame_idx"] == 7
    c._video_pto_tick(7)
    assert len(c.tx.frames) == 2
    c._video_pto_tick(7)
    assert len(c.tx.frames) == 2
    assert c.video_frames[7]["dropped"] is True
    assert c.stats["video_pto_requests"] == 2
    assert c.stats["video_pto_expired"] == 1


def test_pto_silent_after_bitmap():
    c = make_client()
    add_frame(c)
    c.video_frames[7]["last_bitmap_ns"] = time.monotonic_ns()
    c._video_pto_tick(7)
    assert not c.tx.frames


def test_selective_retx_and_gap_guard():
    c = make_client()
    add_frame(c, total=4)
    sent = []
    CC.sendp = lambda frames, **k: sent.extend(frames)
    # fragments 0,1 received; 2,3 missing
    c._on_video_ack({"frame_idx": 7, "frag_total": 4,
                     "bitmap": bytes([0b00000011])})
    assert len(sent) == 2
    parsed = [P.parse(f.payload) for f in sent]
    assert sorted(p["frag_idx"] for p in parsed) == [2, 3]
    # Immediate second bitmap: gated by the per-fragment min interval
    before = len(sent)
    c._on_video_ack({"frame_idx": 7, "frag_total": 4,
                     "bitmap": bytes([0b00000011])})
    assert len(sent) == before
    assert c.stats["video_retx_skipped_interval"] == 2
    # After the interval the frags become eligible again
    old = time.monotonic_ns() - 20 * 1000000
    for fi in (2, 3):
        c.video_frames[7]["last_retx_ns"][fi] = old
    c._on_video_ack({"frame_idx": 7, "frag_total": 4,
                     "bitmap": bytes([0b00000011])})
    assert len(sent) == before + 2


def test_group_flag_is_noop():
    c = make_client()
    c.args.video_group_rtx = True
    add_frame(c, total=4)
    sent = []
    CC.sendp = lambda frames, **k: sent.extend(frames)
    c._on_video_ack({"frame_idx": 7, "frag_total": 4,
                     "bitmap": bytes([0b00000011])})
    # Simulation-consistent: even with the legacy flag, only unacked
    # fragments (2,3) are sent; received fragments are never repeated.
    parsed = [P.parse(f.payload) for f in sent]
    assert sorted(p["frag_idx"] for p in parsed) == [2, 3]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"all {len(tests)} tests passed")
