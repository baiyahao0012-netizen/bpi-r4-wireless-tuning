#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Quick test: simulation-aligned text retransmission counters.

depth = 64; max_sends = 9 (initial + 8 resends).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from reliable import ReliableBuffer


def test_initial_plus_eight_resends_then_expire():
    sent = []
    buf = ReliableBuffer(depth=64, rto_ms=0.0, max_sends=9,
                         on_send=lambda key, frame: sent.append(key))
    buf.add(1, 0, b"chunk")
    assert len(sent) == 1                 # initial
    for _ in range(8):                    # 8 resends
        buf.tick()
    assert len(sent) == 9, len(sent)
    buf.tick()                            # 9th would exceed the budget
    assert len(sent) == 9
    assert buf.stats["expired"] == 1
    assert buf.pending() == 0


def test_depth_64_evicts_oldest():
    sent = []
    buf = ReliableBuffer(depth=64, rto_ms=10000.0, max_sends=9,
                         on_send=lambda key, frame: sent.append(key))
    for i in range(65):
        buf.add(2, i, b"x")
    assert buf.pending() == 64
    assert buf.stats["evicted"] == 1
    assert (2, 0) not in buf.chunks


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"all {len(tests)} tests passed")
