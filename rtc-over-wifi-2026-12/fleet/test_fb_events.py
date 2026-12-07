#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for the shared rtc_fb_agent event decoder."""

import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rtc_fb_events import EVT_FMT, MAGIC, ROLE_OW2_AP, parse


def test_role_roundtrip():
    data = struct.pack(EVT_FMT, MAGIC, 1, 44, 10, 20,
                       0x80007003, 5, 120, 0, 2, 1, 0, 3, 0, 0,
                       ROLE_OW2_AP)
    e = parse(data)
    assert e["role"] == ROLE_OW2_AP
    assert e["tag"] == 0x80007003
    assert e["acked"] == 1 and e["retry"] == 3


def test_short_packet_rejected():
    assert parse(b"\x00" * 8) is None


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"all {len(tests)} tests passed")
