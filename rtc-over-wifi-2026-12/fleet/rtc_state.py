#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RTC feedback state machine prototype.

Implements the simulation's three-state logic on top of the real
mac80211:wifi_dscp events produced by rtc_fb_agent:

    queued -> inflight -> mac_acked -> e2e_done
                  |          |
                  |          +-- e2e timeout -> retransmit
                  +-- acked=0 / dropped=1 -> immediate retransmit
                  +-- send timeout -> retransmit
    attempts > max_retries -> abandoned

Two-level ACK:
  * mac_acked : the sender NIC saw the MAC ACK (OW3 2.4G / OW1 5G)
  * e2e_done  : the far end reported RX or the application ACKed

The class is transport-agnostic; feed it events from rtc_fb_listen.py.
"""

from __future__ import annotations

import enum
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional


class State(enum.Enum):
    QUEUED = "queued"
    INFLIGHT = "inflight"
    MAC_ACKED = "mac_acked"
    DONE = "done"
    ABANDONED = "abandoned"


@dataclass
class Record:
    tag: int
    flow: int
    payload: bytes
    state: State = State.QUEUED
    attempts: int = 0
    created: float = 0.0
    last_send: float = 0.0
    enq: Optional[float] = None
    deq: Optional[float] = None
    mac_ack_t: Optional[float] = None
    e2e_t: Optional[float] = None
    retry: int = 0
    dropped: bool = False
    deadline: Optional[float] = None


class ReliableSender:
    def __init__(
        self,
        max_retries: int = 8,
        depth: int = 64,
        send_timeout: float = 0.080,
        e2e_timeout: float = 0.300,
        require_e2e: bool = True,
    ):
        self.max_retries = max_retries
        self.depth = depth
        self.send_timeout = send_timeout
        self.e2e_timeout = e2e_timeout
        self.require_e2e = require_e2e
        self.records: Dict[int, Record] = {}
        self.done_order: List[int] = []
        self.pending_retx: List[int] = []
        self.stats = {
            "sent": 0,
            "retrans": 0,
            "mac_acked": 0,
            "e2e_done": 0,
            "local_drop": 0,
            "mac_failed": 0,
            "timeout": 0,
            "abandoned": 0,
            "evicted": 0,
            "orphan": 0,
        }

    # ---- send path -----------------------------------------------------
    def send(self, tag: int, flow: int, payload: bytes, now: Optional[float] = None) -> bool:
        now = time.monotonic() if now is None else now
        if tag in self.records:
            return False
        self._evict_if_needed()
        rec = Record(tag=tag, flow=flow, payload=payload, created=now, last_send=now)
        rec.state = State.INFLIGHT
        rec.attempts = 1
        self.records[tag] = rec
        self.stats["sent"] += 1
        return True

    def _evict_if_needed(self):
        if len(self.records) < self.depth:
            return
        # prefer done/abandoned, then oldest
        for tag, rec in list(self.records.items()):
            if rec.state in (State.DONE, State.ABANDONED):
                del self.records[tag]
                self.stats["evicted"] += 1
                return
        oldest = min(self.records.values(), key=lambda r: r.created)
        del self.records[oldest.tag]
        self.stats["evicted"] += 1

    # ---- event path ----------------------------------------------------
    def on_event(self, evt: dict, now: Optional[float] = None) -> None:
        now = time.monotonic() if now is None else now
        tag = int(evt.get("tag", 0))
        stage = int(evt.get("stage", -1))
        direction = int(evt.get("dir", 0))
        rec = self.records.get(tag)
        if rec is None:
            if stage == 2 and tag == 0:
                self.stats["orphan"] += 1
            return
        if rec.state in (State.DONE, State.ABANDONED):
            # late MAC events must not revive a finished record
            return

        if stage == 0:  # ENQ
            rec.enq = now
        elif stage == 1:  # DEQ
            rec.deq = now
        elif stage == 3:  # RX at far end
            rec.e2e_t = now
            rec.state = State.DONE
            if tag not in self.done_order:
                self.done_order.append(tag)
            self.stats["e2e_done"] += 1
        elif stage == 2:  # ACK at sender
            rec.retry = int(evt.get("retry", 0))
            if evt.get("acked"):
                rec.mac_ack_t = now
                rec.state = State.MAC_ACKED
                self.stats["mac_acked"] += 1
                if not self.require_e2e:
                    self._mark_done(rec)
            elif evt.get("dropped"):
                rec.dropped = True
                self.stats["local_drop"] += 1
                self._schedule_retx(rec, now)
            else:
                self.stats["mac_failed"] += 1
                self._schedule_retx(rec, now)

    def mark_e2e(self, tag: int, now: Optional[float] = None) -> None:
        rec = self.records.get(tag)
        if rec and rec.state != State.DONE:
            rec.e2e_t = time.monotonic() if now is None else now
            self._mark_done(rec)
            self.stats["e2e_done"] += 1

    def _mark_done(self, rec: Record):
        rec.state = State.DONE
        if rec.tag not in self.done_order:
            self.done_order.append(rec.tag)

    def _schedule_retx(self, rec: Record, now: float):
        if rec.state in (State.DONE, State.ABANDONED):
            return
        if rec.attempts > self.max_retries:
            rec.state = State.ABANDONED
            self.stats["abandoned"] += 1
            return
        if rec.tag not in self.pending_retx:
            self.pending_retx.append(rec.tag)

    # ---- timer/fallback path ------------------------------------------
    def poll(self, now: Optional[float] = None) -> List[int]:
        now = time.monotonic() if now is None else now
        due = list(self.pending_retx)
        self.pending_retx.clear()

        for rec in self.records.values():
            if rec.state in (State.DONE, State.ABANDONED):
                continue
            ref = rec.mac_ack_t if rec.state == State.MAC_ACKED else rec.last_send
            limit = self.e2e_timeout if rec.state == State.MAC_ACKED else self.send_timeout
            if now - (ref or rec.created) >= limit:
                if rec.tag not in due:
                    due.append(rec.tag)
                    self.stats["timeout"] += 1

        out = []
        for tag in due:
            rec = self.records.get(tag)
            if not rec or rec.state in (State.DONE, State.ABANDONED):
                continue
            if rec.attempts > self.max_retries:
                rec.state = State.ABANDONED
                self.stats["abandoned"] += 1
                continue
            rec.attempts += 1
            rec.last_send = now
            rec.state = State.INFLIGHT
            self.stats["retrans"] += 1
            out.append(tag)
        return out

    def pending(self) -> List[Record]:
        return [r for r in self.records.values()
                if r.state not in (State.DONE, State.ABANDONED)]


class DedupWindow:
    """64-bit sliding window for receiver-side dedup and ACK bitmaps."""

    def __init__(self, width: int = 64):
        self.width = width
        self.base: Optional[int] = None
        self.bits = 0

    def seen(self, tag: int) -> bool:
        if self.base is None:
            return False
        delta = tag - self.base
        if delta < 0:
            return True  # older than window: assume seen
        if delta >= self.width:
            return False
        return bool(self.bits & (1 << delta))

    def mark(self, tag: int) -> bool:
        """Return True if this tag is new (not a duplicate)."""
        if self.base is None:
            self.base = tag
            self.bits = 1
            return True
        if tag < self.base:
            return False
        delta = tag - self.base
        if delta >= self.width:
            shift = delta - self.width + 1
            self.bits = (self.bits >> shift) & ((1 << self.width) - 1)
            self.base += shift
            delta = tag - self.base
        bit = 1 << delta
        if self.bits & bit:
            return False
        self.bits |= bit
        return True

    def bitmap(self) -> int:
        return self.bits
