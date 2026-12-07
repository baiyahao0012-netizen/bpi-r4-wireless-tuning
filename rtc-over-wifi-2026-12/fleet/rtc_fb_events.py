#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared decoder for the 44-byte rtc_fb_agent UDP event.

The agent writes:

    magic 'RTCF' | ver | len | t_mono_ns | t_real_ns | tag | ifindex |
    frame_len | dir | stage | acked | dropped | retry | tid | rate |
    role

`role` lives in the old `reserved` u16.  Older agents leave it at 0, so
role 0 is treated as "unknown" for backwards compatibility.
"""

import struct

EVT_FMT = "<IHHQQIIHBBBBBBHH"
EVT_SIZE = struct.calcsize(EVT_FMT)
MAGIC = 0x52544346

ROLE_UNKNOWN = 0
ROLE_OW3 = 1          # laptop-side STA: uplink video/question TX
ROLE_OW1_5G = 2       # OW1 5G AP: downlink answer TX (5G hop)
ROLE_OW2_AP = 3       # OW2 2.4G AP: downlink answer TX (last Wi-Fi hop)

ROLE_NAMES = {
    ROLE_UNKNOWN: "unknown",
    ROLE_OW3: "ow3",
    ROLE_OW1_5G: "ow1_5g",
    ROLE_OW2_AP: "ow2_ap",
}

STAGE_ENQ = 0
STAGE_DEQ = 1
STAGE_ACK = 2
STAGE_RX = 3
STAGE_NAMES = {0: "ENQ", 1: "DEQ", 2: "ACK", 3: "RX"}


def role_name(role):
    return ROLE_NAMES.get(int(role), "role%d" % int(role))


def tag_class(tag):
    return int(tag) & 0xC0000000


def parse(data):
    """Return a dict, or None when the datagram is not a complete event."""
    if len(data) < EVT_SIZE:
        return None
    (magic, ver, length, t_mono, t_real, tag, ifindex, frame_len,
     direction, stage, acked, dropped, retry, tid, rate, reserved) = \
        struct.unpack(EVT_FMT, data[:EVT_SIZE])
    if magic != MAGIC:
        return None
    return {
        "magic": magic,
        "ver": ver,
        "len": length,
        "t_mono": t_mono,
        "t_real": t_real,
        "tag": tag,
        "ifindex": ifindex,
        "frame_len": frame_len,
        "dir": direction,
        "stage": stage,
        "acked": acked,
        "dropped": dropped,
        "retry": retry,
        "tid": tid,
        "rate": rate,
        "role": reserved,
    }
