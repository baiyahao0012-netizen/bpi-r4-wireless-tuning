#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared decoder for the rtc_fb_agent UDP event (v1 44 B / v2 52 B).

v1 layout (little-endian):

    magic 'RTCF' | ver=1 | len | t_mono_ns | t_real_ns | tag | ifindex |
    frame_len | dir | stage | acked | dropped | retry | tid | rate | role

v2 appends, after `role`, `seq u32 | agent_id u32` (len=52).  Old consumers
keep working because the first 44 B are unchanged.

Heartbeats use a separate magic/struct:

    magic 'RTCH' | ver | len | agent_id | seq | enq | deq | ack_ok |
    ack_fail | dropped | orphan | t_mono
"""

import struct

EVT_FMT = "<IHHQQIIHBBBBBBHH"
EVT_SIZE = struct.calcsize(EVT_FMT)          # 44
EVT_VER2_SIZE = EVT_SIZE + 8                 # 52
HB_FMT = "<IHHIIIIIIIIQ"
HB_SIZE = struct.calcsize(HB_FMT)            # 48

MAGIC = 0x52544346                            # 'RTCF'
HB_MAGIC = 0x48435452                         # 'RTCH'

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
    seq = None
    agent_id = None
    if length >= EVT_VER2_SIZE and len(data) >= EVT_VER2_SIZE:
        seq, agent_id = struct.unpack_from("<II", data, EVT_SIZE)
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
        "seq": seq,
        "agent_id": agent_id,
    }


def parse_heartbeat(data):
    """Return a heartbeat dict, or None."""
    if len(data) < HB_SIZE:
        return None
    (magic, ver, length, agent_id, seq, enq, deq, ack_ok, ack_fail,
     dropped, orphan, t_mono) = struct.unpack_from(HB_FMT, data)
    if magic != HB_MAGIC:
        return None
    return {
        "ver": ver,
        "len": length,
        "agent_id": agent_id,
        "role": (agent_id >> 16) & 0xFFFF,
        "seq": seq,
        "enq": enq,
        "deq": deq,
        "ack_ok": ack_ok,
        "ack_fail": ack_fail,
        "dropped": dropped,
        "orphan": orphan,
        "t_mono": t_mono,
    }
