#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for the simulation-style MAC-reliable text mode."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reliable import ReliableBuffer  # noqa: E402


def test_mac_ack_deletes_chunk():
    sent = []
    b = ReliableBuffer(mac_reliable=True, watchdog_ms=0,
                       on_send=lambda k, f: sent.append(k))
    b.add(1, 0, b"x")
    assert len(sent) == 1 and b.pending() == 1
    assert b.on_mac_ack((1, 0), True) is True
    assert b.pending() == 0
    assert b.stats["mac_delivered"] == 1
    assert b.stats["retx"] == 0


def test_mac_drop_resends_immediately():
    sent = []
    b = ReliableBuffer(mac_reliable=True, watchdog_ms=0,
                       on_send=lambda k, f: sent.append(k))
    b.add(2, 0, b"x")
    assert b.on_mac_ack((2, 0), False) is True
    assert len(sent) == 2
    assert b.stats["retx"] == 1
    assert b.pending() == 1


def test_no_rto_resend_in_sim_mode():
    sent = []
    b = ReliableBuffer(mac_reliable=True, watchdog_ms=0, rto_ms=10,
                       on_send=lambda k, f: sent.append(k))
    b.add(3, 0, b"x")
    time.sleep(0.05)
    assert b.tick() == []
    assert len(sent) == 1
    assert b.pending() == 1


def test_watchdog_failsafe_and_event_reset():
    sent = []
    b = ReliableBuffer(mac_reliable=True, watchdog_ms=30,
                       on_send=lambda k, f: sent.append(k))
    b.add(4, 0, b"x")
    time.sleep(0.05)
    assert len(b.tick()) == 1
    assert len(sent) == 2
    assert b.stats["watchdog"] == 1
    b.on_mac_enq((4, 0))          # an event resets the watchdog
    assert b.tick() == []
    assert len(sent) == 2


def test_budget_then_expire():
    b = ReliableBuffer(mac_reliable=True, watchdog_ms=20, max_sends=3)
    b.add(5, 0, b"x")
    assert b.on_mac_ack((5, 0), False) is True   # 2nd send
    assert b.on_mac_ack((5, 0), False) is True   # 3rd send
    assert b.on_mac_ack((5, 0), False) is False  # budget exhausted
    time.sleep(0.04)
    assert b.tick() == []
    assert b.pending() == 0
    assert b.stats["expired"] == 1


def test_legacy_mode_keeps_waiting_app_ack():
    b = ReliableBuffer(mac_reliable=False, rto_ms=10)
    b.add(6, 0, b"x")
    assert b.on_mac_ack((6, 0), True) is True
    assert b.pending() == 1          # still in buffer until app ACK
    b.on_ack(6, 1, 0)                # cum=1 covers seq 0
    assert b.pending() == 0


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"{name}: OK")
    print("all mac-mode tests passed")
