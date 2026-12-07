#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for the OW2 AP feedback path (no hardware needed)."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from reliable import ReliableBuffer
from rtc_gateway_orin import Gateway


def make_gateway():
    gw = Gateway.__new__(Gateway)
    gw.stats = {"ap_mac_acked": 0, "ap_mac_failed": 0,
                "ap_mac_dropped": 0, "ap_mac_retx": 0}
    gw.mac_feedback = True
    gw.ap_enq = {}
    gw.ap_deq = {}
    gw.ledger = None
    gw.sent = []
    gw.buf = ReliableBuffer(depth=8, rto_ms=1000,
                            on_send=lambda key, frame: gw.sent.append(key))
    gw._log = lambda obj: None
    gw.buf.add(7, 3, b"answer-chunk")
    return gw


def ev(stage, t, acked=0, dropped=0, retry=0, tag=0x80007003):
    return {"tag": tag, "stage": stage, "t_mono": t, "acked": acked,
            "dropped": dropped, "retry": retry}


def test_ap_failure_immediate_retx():
    gw = make_gateway()
    gw._on_ap_mac_event(ev(0, 1_000_000))       # ENQ
    gw._on_ap_mac_event(ev(1, 6_000_000))       # DEQ, queue 5 ms
    gw._on_ap_mac_event(ev(2, 8_000_000, acked=0, dropped=0, retry=4))
    assert gw.stats["ap_mac_failed"] == 1
    assert gw.stats["ap_mac_retx"] == 1
    assert gw.sent.count((7, 3)) == 2
    assert gw.ap_enq == {} and gw.ap_deq == {}


def test_ap_drop_immediate_retx():
    gw = make_gateway()
    gw._on_ap_mac_event(ev(0, 10_000_000))
    gw._on_ap_mac_event(ev(1, 10_500_000))
    gw._on_ap_mac_event(ev(2, 10_700_000, acked=0, dropped=1))
    assert gw.stats["ap_mac_dropped"] == 1
    assert gw.stats["ap_mac_retx"] == 1
    assert gw.sent.count((7, 3)) == 2


def test_ap_success_no_retx():
    gw = make_gateway()
    gw._on_ap_mac_event(ev(0, 20_000_000))
    gw._on_ap_mac_event(ev(1, 20_100_000))
    gw._on_ap_mac_event(ev(2, 20_300_000, acked=1, retry=1))
    assert gw.stats["ap_mac_acked"] == 1
    assert gw.stats["ap_mac_retx"] == 0
    assert gw.sent.count((7, 3)) == 1
    assert gw.buf.chunks[(7, 3)]["mac_acked"] is True


def test_ap_enq_suppresses_short_rto():
    gw = make_gateway()
    gw.buf.rto = 0.0
    gw.buf.mac_rto = 1.0
    gw._on_ap_mac_event(ev(0, 40_000_000))   # ENQ only, still queued
    time.sleep(0.01)
    assert gw.buf.chunks[(7, 3)]["mac_pending"] is True
    assert gw.buf.tick() == []               # do not duplicate while in AP queue
    gw.buf.mac_rto = 0.0
    assert gw.buf.tick()                     # fallback if AP never ACKs


def test_ap_ack_suppresses_short_rto():
    gw = make_gateway()
    gw.buf.rto = 0.0
    gw.buf.mac_rto = 1.0
    gw._on_ap_mac_event(ev(0, 30_000_000))
    gw._on_ap_mac_event(ev(1, 30_100_000))
    gw._on_ap_mac_event(ev(2, 30_300_000, acked=1, retry=0))
    time.sleep(0.01)
    assert gw.buf.tick() == []       # app RTO=0, but AP ACK still fresh
    gw.buf.mac_rto = 0.0
    out = gw.buf.tick()              # fallback after mac_rto expires
    assert out and gw.sent.count((7, 3)) == 2


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"all {len(tests)} tests passed")
