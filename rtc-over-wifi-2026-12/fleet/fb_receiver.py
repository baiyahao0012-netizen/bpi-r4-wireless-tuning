#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dedup / reorder / loss tracking for rtc_fb_agent events.

The agent (v2) stamps every event with a per-agent monotonic `seq`.  UDP on
the AP->Orin wire is reliable in practice, but the receiver must still be
robust to duplicates, reordering and (rare) loss.  This module is shared by
`rtc_camera_client.py` (OW3 uplink events) and `rtc_gateway_orin.py`
(OW2/OW1 downlink events).
"""

import time


class _SeqWindow:
    """256-bit sliding window over a per-agent sequence number."""

    def __init__(self, width=256):
        self.width = width
        self.base = None
        self.bits = 0

    def accept(self, seq):
        """Return (accepted, gap, out_of_order, duplicate)."""
        if seq is None or seq == 0:
            return True, 0, False, False
        if self.base is None:
            self.base = seq
            self.bits = 1
            return True, 0, False, False
        if seq > self.base:
            delta = seq - self.base
            gap = max(0, delta - 1)
            if delta >= self.width:
                self.bits = 1
            else:
                self.bits = ((self.bits << delta) | 1) & (
                    (1 << self.width) - 1)
            self.base = seq
            return True, gap, False, False
        delta = self.base - seq
        if delta >= self.width:
            return False, 0, True, True
        bit = 1 << delta
        if self.bits & bit:
            return False, 0, True, True
        self.bits |= bit
        return True, 0, True, False


class FeedbackReceiver:
    def __init__(self, max_age_ms=500.0):
        self.max_age_ns = int(max_age_ms * 1e6) if max_age_ms else 0
        self.windows = {}
        self.stats = {
            "events": 0, "accepted": 0, "duplicates": 0, "gaps": 0,
            "out_of_order": 0, "stale": 0, "heartbeats": 0,
            "hb_gap_est": 0, "no_seq": 0,
        }

    def feed(self, evt, now_ns=None):
        """Return True when the event is fresh and not a duplicate."""
        self.stats["events"] += 1
        t_real = int(evt.get("t_real") or 0)
        if self.max_age_ns and t_real:
            now = time.time_ns() if now_ns is None else now_ns
            if now - t_real > self.max_age_ns:
                self.stats["stale"] += 1
                return False
        seq = evt.get("seq")
        if not seq:
            self.stats["no_seq"] += 1
            self.stats["accepted"] += 1
            return True
        key = (int(evt.get("role") or 0), int(evt.get("agent_id") or 0))
        window = self.windows.setdefault(key, _SeqWindow())
        ok, gap, out_of_order, duplicate = window.accept(int(seq))
        if duplicate:
            self.stats["duplicates"] += 1
        if gap:
            self.stats["gaps"] += gap
        if out_of_order:
            self.stats["out_of_order"] += 1
        if ok:
            self.stats["accepted"] += 1
        return ok

    def heartbeat(self, hb):
        """Track agent-side counters and estimate event loss since last HB."""
        self.stats["heartbeats"] += 1
        agent_id = int(hb.get("agent_id") or 0)
        role = int(hb.get("role") or 0)
        seq = int(hb.get("seq") or 0)
        window = self.windows.get((role, agent_id))
        if window is not None and window.base is not None and seq > window.base:
            self.stats["hb_gap_est"] += seq - window.base
        return True
