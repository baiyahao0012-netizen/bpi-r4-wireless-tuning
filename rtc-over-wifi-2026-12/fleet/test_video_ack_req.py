#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Quick unit tests for the gateway bitmap-request path and ack_rounds."""

import os
import sys
import threading
import types
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Stub Orin-only imports so this runs anywhere.
for _name in ("av", "requests"):
    sys.modules.setdefault(_name, types.ModuleType(_name))
pil = types.ModuleType("PIL")
pil.Image = type("Image", (), {})
sys.modules["PIL"] = pil

import rtc_proto as P
import rtc_gateway_orin as G


class FakeSock:
    def __init__(self):
        self.frames = []

    def send(self, frame):
        self.frames.append(frame)
        return len(frame)


def make_gw(drop_first=0):
    gw = G.Gateway.__new__(G.Gateway)
    gw.frames = {}
    gw.frame_lock = threading.Lock()
    gw.dst = P.mac("40:c2:ba:52:70:95")
    gw.src = P.mac("4c:bb:47:4c:5f:34")
    gw.sock = FakeSock()
    gw.args = SimpleNamespace(video_ack_drop_first=drop_first)
    gw.stats = {
        "video_ack_rounds": 0, "video_ack_req_served": 0,
        "video_ack_req_missed": 0, "video_ack_dropped": 0,
    }
    gw._log = lambda obj: None
    return gw


def add_frame(gw, idx=5, parts=3, total=4):
    gw.frames[idx] = {
        "total": total,
        "parts": {i: bytes([i]) for i in range(parts)},
        "ack_rounds": 0, "ack_timer": None, "acked": False,
        "last_ack": 0.0, "expired": False, "fec": {},
    }


def test_request_returns_partial_bitmap():
    gw = make_gw()
    add_frame(gw, idx=5, parts=3, total=4)
    gw._on_video_ack_req({"frame_idx": 5})
    assert gw.stats["video_ack_req_served"] == 1
    assert gw.frames[5]["ack_rounds"] == 0  # request must not burn a round
    p = P.parse(gw.sock.frames[0])
    assert p["type"] == "video_ack" and p["frame_idx"] == 5
    assert p["frag_total"] == 4
    assert all(P.bitmap_has(p["bitmap"], i) for i in (0, 1, 2))
    assert not P.bitmap_has(p["bitmap"], 3)


def test_request_on_complete_sends_final():
    gw = make_gw()
    add_frame(gw, idx=6, parts=4, total=4)
    gw._on_video_ack_req({"frame_idx": 6})
    p = P.parse(gw.sock.frames[0])
    assert p["frag_total"] == 4
    assert all(P.bitmap_has(p["bitmap"], i) for i in range(4))
    assert gw.frames[6]["acked"] is True


def test_request_unknown_frame_misses():
    gw = make_gw()
    gw._on_video_ack_req({"frame_idx": 99})
    assert gw.stats["video_ack_req_missed"] == 1
    assert not gw.sock.frames


def test_ack_rounds_increment_and_cap_input():
    gw = make_gw()
    add_frame(gw, idx=7, parts=1, total=4)
    for _ in range(3):
        gw._send_video_ack_locked(7, final=False)
    assert gw.frames[7]["ack_rounds"] == 3
    assert len(gw.sock.frames) == 3


def test_drop_first_switch():
    gw = make_gw(drop_first=1)
    add_frame(gw, idx=8, parts=1, total=4)
    gw._send_video_ack_locked(8, final=False)
    assert not gw.sock.frames and gw.stats["video_ack_dropped"] == 1
    gw._send_video_ack_locked(8, final=False)
    assert len(gw.sock.frames) == 1


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"all {len(tests)} tests passed")
