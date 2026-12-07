#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for the RTC feedback state machine (no hardware needed)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rtc_state import DedupWindow, ReliableSender, State


def test_ack_then_e2e():
    s = ReliableSender(require_e2e=True)
    assert s.send(1, 0, b"x", now=0.0)
    s.on_event({"tag": 1, "stage": 0, "dir": 0}, now=0.001)
    s.on_event({"tag": 1, "stage": 1, "dir": 0}, now=0.002)
    s.on_event({"tag": 1, "stage": 2, "dir": 0, "acked": 1, "retry": 0}, now=0.010)
    assert s.records[1].state == State.MAC_ACKED
    s.on_event({"tag": 1, "stage": 3, "dir": 1}, now=0.020)
    assert s.records[1].state == State.DONE
    assert s.stats["mac_acked"] == 1 and s.stats["e2e_done"] == 1


def test_ack_fail_immediate_retx():
    s = ReliableSender(require_e2e=True)
    s.send(2, 0, b"x", now=0.100)
    s.on_event({"tag": 2, "stage": 2, "dir": 0, "acked": 0, "retry": 4}, now=0.110)
    assert s.stats["mac_failed"] == 1
    due = s.poll(now=0.111)
    assert due == [2]
    assert s.records[2].attempts == 2
    assert s.records[2].state == State.INFLIGHT


def test_local_drop_immediate_retx():
    s = ReliableSender(require_e2e=True)
    s.send(3, 0, b"x", now=0.200)
    s.on_event({"tag": 3, "stage": 2, "dir": 0, "acked": 0, "dropped": 1}, now=0.210)
    assert s.stats["local_drop"] == 1
    assert s.poll(now=0.211) == [3]


def test_timeout_retx():
    s = ReliableSender(require_e2e=True, send_timeout=0.080)
    s.send(4, 0, b"x", now=0.300)
    assert s.poll(now=0.379) == []
    assert s.poll(now=0.381) == [4]
    assert s.stats["timeout"] >= 1
    assert s.records[4].attempts == 2


def test_max_retries_abandoned():
    s = ReliableSender(require_e2e=True, max_retries=2)
    s.send(5, 0, b"x", now=0.0)
    for i in range(6):
        s.on_event({"tag": 5, "stage": 2, "dir": 0, "acked": 0, "retry": 9}, now=0.01 + i * 0.01)
        s.poll(now=0.02 + i * 0.01)
    assert s.records[5].state == State.ABANDONED
    assert s.stats["abandoned"] == 1


def test_dedup_window():
    d = DedupWindow(width=8)
    assert d.mark(0) is True
    assert d.mark(0) is False
    assert d.mark(1) is True
    assert d.mark(1) is False
    assert d.mark(9) is True
    assert d.seen(1) is True
    assert d.seen(2) is False


def test_bounded_buffer():
    s = ReliableSender(depth=4, require_e2e=True)
    for i in range(10):
        s.send(i, 0, b"x", now=float(i))
    assert len(s.records) <= 4
    assert s.stats["evicted"] >= 6


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"all {len(tests)} tests passed")
