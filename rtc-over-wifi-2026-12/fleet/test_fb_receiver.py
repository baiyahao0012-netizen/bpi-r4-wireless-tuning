#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Quick tests for rtc_fb_events v2 and fb_receiver (no hardware)."""

import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import rtc_fb_events as E
from fb_receiver import FeedbackReceiver


def v2_event(seq, role=1, agent=0x10001, t_real=None):
    payload = struct.pack(E.EVT_FMT, 
        E.MAGIC, 2, E.EVT_VER2_SIZE, 0,
        t_real if t_real is not None else time.time_ns(),
        0x00050000, 1, 100, 0, 2, 1, 0, 0, 0, 0, role)
    return E.parse(payload + struct.pack("<II", seq, agent))


def v1_event(t_real=None):
    payload = struct.pack(E.EVT_FMT, 
        E.MAGIC, 1, E.EVT_SIZE, 0,
        t_real if t_real is not None else time.time_ns(),
        0x00050000, 1, 100, 0, 2, 1, 0, 0, 0, 0, 1)
    return E.parse(payload)


def test_v2_parse():
    evt = v2_event(7)
    assert evt["seq"] == 7 and evt["agent_id"] == 0x10001
    assert evt["stage"] == E.STAGE_ACK and evt["acked"] == 1


def test_v1_still_parses():
    evt = v1_event()
    assert evt["seq"] is None and evt["agent_id"] is None
    assert evt["role"] == 1


def test_dedup_gap_reorder():
    rx = FeedbackReceiver(max_age_ms=0)
    assert rx.feed(v2_event(1))
    assert rx.feed(v2_event(2))
    assert not rx.feed(v2_event(2))          # duplicate
    assert rx.feed(v2_event(5))              # gap of 2
    assert rx.feed(v2_event(3))              # late but new
    assert not rx.feed(v2_event(3))          # duplicate again
    s = rx.stats
    assert s["duplicates"] == 2, s
    assert s["gaps"] == 2, s
    assert s["out_of_order"] >= 1, s
    assert s["accepted"] == 4, s


def test_stale_filter():
    rx = FeedbackReceiver(max_age_ms=500)
    old = time.time_ns() - 10 * 10**9
    assert not rx.feed(v2_event(1, t_real=old))
    assert rx.stats["stale"] == 1
    assert rx.feed(v2_event(2))


def test_heartbeat_parse_and_gap():
    hb_bytes = struct.pack(E.HB_FMT, 
        E.HB_MAGIC, 2, E.HB_SIZE, 0x10001, 9,
        10, 20, 30, 1, 2, 3, 0)
    hb = E.parse_heartbeat(hb_bytes)
    assert hb["agent_id"] == 0x10001 and hb["seq"] == 9
    assert hb["role"] == 1 and hb["enq"] == 10 and hb["orphan"] == 3
    rx = FeedbackReceiver(max_age_ms=0)
    rx.feed(v2_event(5))
    rx.heartbeat(hb)
    assert rx.stats["heartbeats"] == 1
    assert rx.stats["hb_gap_est"] == 4


def test_old_agent_events_accepted():
    rx = FeedbackReceiver(max_age_ms=0)
    assert rx.feed(v1_event())
    assert rx.stats["no_seq"] == 1


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"all {len(tests)} tests passed")
