#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Quick offline test of the current XOR FEC implementation.

It exercises the real packet builder/parser and the real
Gateway._try_fec_locked() recovery path, without AF_PACKET or a camera.

Run:
    python fleet/test_fec.py
"""

import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import rtc_proto as P
import webrtc_fec_table as WF
from rtc_gateway_orin import Gateway

DST = P.mac("4c:bb:47:4c:5f:34")
SRC = P.mac("40:c2:ba:52:70:95")


def xor_parts(parts):
    maxlen = max(len(p) for p in parts)
    parity = bytearray(maxlen)
    for p in parts:
        for i, b in enumerate(p):
            parity[i] ^= b
    return bytes(parity)


def make_fec(idx, group, start, parts):
    parity = xor_parts(parts)
    return P.parse(P.fec_packet(
        DST, SRC, P.fec_tag(idx), idx, group, start,
        [len(p) for p in parts], parity))


def make_gateway(idx, parts, missing, fec):
    gw = Gateway.__new__(Gateway)
    gw.frame_lock = threading.Lock()
    gw.stats = {"video_fec_pkts": 1, "video_fec_recovered": 0}
    gw._log = lambda obj: None
    gw.frames = {
        idx: {
            "total": len(parts),
            "parts": {i: p for i, p in enumerate(parts) if i not in missing},
            "fec": {0: {"lens": fec["data_lens"],
                        "payload": fec["payload"],
                        "start": fec["start_idx"]}},
        }
    }
    return gw


def test_single_loss_recovery():
    parts = [bytes([i]) * (120 + i * 7) for i in range(10)]
    fec = make_fec(1, 0, 0, parts)
    assert fec and fec["type"] == "fec"
    missing = {3}
    gw = make_gateway(1, parts, missing, fec)
    gw._try_fec_locked(1)
    st = gw.frames[1]
    assert set(st["parts"]) == set(range(len(parts)))
    assert st["parts"][3] == parts[3]
    assert gw.stats["video_fec_recovered"] == 1
    print(f"PASS single-loss recovery: frag 3, {len(parts[3])} B")


def test_two_losses_not_recovered():
    parts = [bytes([i]) * (120 + i * 7) for i in range(10)]
    fec = make_fec(2, 0, 0, parts)
    missing = {3, 7}
    gw = make_gateway(2, parts, missing, fec)
    gw._try_fec_locked(2)
    st = gw.frames[2]
    assert set(st["parts"]) == set(range(len(parts))) - missing
    assert gw.stats["video_fec_recovered"] == 0
    print("PASS two-loss behavior: not recovered (current XOR is 1-loss only)")


def test_fec_packet_fits_1500():
    parts = [bytes([i % 251]) * 1400 for i in range(28)]
    frame = P.fec_packet(
        DST, SRC, P.fec_tag(3), 3, 0, 0,
        [len(p) for p in parts], xor_parts(parts))
    assert len(frame) <= 1500, len(frame)
    print(f"PASS FEC packet size: {len(frame)} B <= 1500 B")


def test_rate_table():
    rows = []
    for loss in (0.0, 0.01, 0.02, 0.05, 0.10, 0.20):
        rate = WF.fec_rate(loss, 10, 40.0, 6.0)
        count = min(10, int(10 * rate + 0.5))
        rows.append((loss, rate, count))
        assert 0.0 <= rate <= 1.0
    print("PASS FEC rate table:")
    for loss, rate, count in rows:
        print(f"      loss={loss:.2f}  rate={rate:.4f}  count={count}/10")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"all {len(tests)} FEC tests passed")
