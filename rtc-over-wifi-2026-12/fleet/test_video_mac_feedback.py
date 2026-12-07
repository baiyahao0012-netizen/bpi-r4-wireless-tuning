#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for the OW3 video MAC feedback path (no hardware needed)."""

import os
import sys
import threading
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import rtc_proto as P
from rtc_camera_client import CameraClient


class FakeTx:
    def __init__(self):
        self.frames = []

    def send(self, frame):
        self.frames.append(frame)


def make_client():
    c = CameraClient.__new__(CameraClient)
    c.args = SimpleNamespace(mac_feedback=True, video_retx=True,
                             video_max_rounds=2)
    c.video_lock = threading.Lock()
    c.video_frames = {5: {"total": 2, "parts": [b"aa", b"bb"],
                          "pts_us": 0, "acked": False, "mac_retx_count": {}}}
    c.stats = {"video_mac_acked": 0, "video_mac_failed": 0,
               "video_mac_dropped": 0, "video_mac_retx_frags": 0}
    c.dst = P.mac("4c:bb:47:4c:5f:34")
    c.src = P.mac("40:c2:ba:52:70:95")
    c.tx = FakeTx()
    return c


def ev(fi, acked=0, dropped=0):
    return {"tag": P.video_tag(5, fi), "stage": 2,
            "acked": acked, "dropped": dropped}


def test_failed_fragment_retx():
    c = make_client()
    c._handle_video_mac_event(ev(1, acked=0))
    assert len(c.tx.frames) == 1
    assert c.stats["video_mac_failed"] == 1
    assert c.stats["video_mac_retx_frags"] == 1


def test_dropped_fragment_retx():
    c = make_client()
    c._handle_video_mac_event(ev(0, acked=0, dropped=1))
    assert len(c.tx.frames) == 1
    assert c.stats["video_mac_dropped"] == 1


def test_mac_acked_no_retx():
    c = make_client()
    c._handle_video_mac_event(ev(1, acked=1))
    assert not c.tx.frames
    assert c.stats["video_mac_acked"] == 1


def test_per_fragment_retx_cap():
    c = make_client()
    for _ in range(5):
        c._handle_video_mac_event(ev(1, acked=0))
    assert len(c.tx.frames) == 2  # video_max_rounds


def test_2296_payload_geometry():
    # 14 Ethernet + 18 RTCP + 18 VI header + 2246 payload
    assert 14 + P.HDR + P.VI.size + 2246 == 2296


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"all {len(tests)} tests passed")
