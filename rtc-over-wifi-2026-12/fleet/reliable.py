#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Simulation-equivalent reliable delivery buffer, shared by both paths.

Mirrors the ns-3 side semantics:
  - store before send            (add() before the first transmit)
  - per-chunk ACK                (on_ack(), like AckedMpdu)
  - kMaxResendsPerChunk = 8      (max_sends = 9: initial + 8)
  - buffer depth 64              (evict oldest unacked, like AiTextRetransmitBuffer)
  - deadline / expired           (attempts exhausted -> expired)
  - per-chunk ledger             (attempts, acked, expired, evicted)

ACK carries cum_seq + a 32-bit bitmap so per-chunk state stays exact even when
individual ACK frames are lost (bit i == seq cum_seq+1+i received).
"""
import json
import threading
import time


class ReliableBuffer:
    def __init__(self, depth=64, rto_ms=400.0, max_sends=9,
                 on_send=None, ledger_path=None, mac_rto_ms=None,
                 mac_reliable=False, watchdog_ms=2000.0):
        self.depth = depth
        self.rto = rto_ms / 1000.0
        # After the AP reports a successful MAC TX, wait longer for the
        # application ACK before retransmitting.  The AP ACK means the frame
        # reached the last Wi-Fi hop; a lost app ACK should not cause an
        # immediate duplicate.
        self.mac_rto = ((rto_ms * 2.0 if mac_rto_ms is None else mac_rto_ms)
                        / 1000.0)
        self.max_sends = max_sends
        self.on_send = on_send
        # Simulation-equivalent text reliability (ns-3 AiTextRetransmit):
        # no application ACK, no RTO retransmission -- the AP's per-MPDU
        # MAC result is authoritative: AckedMpdu -> drop from buffer,
        # DroppedMpdu/MacTxDrop -> resend immediately (<= 8 times).
        # watchdog_ms is an engineering failsafe for the trace->agent->UDP
        # path (the simulation observes its own trace in-process, so it has
        # no events to lose); 0 disables it and is pure simulation semantics.
        self.mac_reliable = mac_reliable
        self.watchdog = watchdog_ms / 1000.0
        self.lock = threading.RLock()
        self.chunks = {}          # (qid, seq) -> dict
        self.order = []           # insertion order for eviction
        self.stats = {"sent": 0, "acked": 0, "retx": 0, "expired": 0,
                      "evicted": 0, "dup_ack": 0,
                      "mac_delivered": 0, "watchdog": 0}
        self.ledger = open(ledger_path, "a", buffering=1,
                           encoding="utf-8") if ledger_path else None

    def add(self, qid, seq, frame):
        now = time.monotonic_ns()
        with self.lock:
            key = (qid, seq)
            if key in self.chunks:
                return
            if len(self.order) >= self.depth:
                old = self.order.pop(0)
                self.chunks.pop(old, None)
                self.stats["evicted"] += 1
                self._log({"event": "evicted", "qid": old[0], "seq": old[1]})
            self.chunks[key] = {"frame": frame, "sends": 0, "first": now,
                                "last": 0, "acked": False,
                                "mac_acked": False, "mac_ack_t": 0,
                                "mac_pending": False, "mac_enq_t": 0,
                                "mac_deq_t": 0}
            self.order.append(key)
        self._send(key)

    def _send(self, key):
        with self.lock:
            rec = self.chunks.get(key)
            if rec is None:
                return False
            rec["sends"] += 1
            rec["last"] = time.monotonic_ns()
            rec["last_event"] = rec["last"]
            # A new transmission needs a new AP ACK before it can suppress
            # the application-layer RTO.
            rec["mac_acked"] = False
            rec["mac_ack_t"] = 0
            rec["mac_pending"] = False
            rec["mac_enq_t"] = 0
            rec["mac_deq_t"] = 0
            self.stats["sent"] += 1
            frame = rec["frame"]
        if self.on_send:
            try:
                self.on_send(key, frame)
            except Exception:
                pass
        return True

    def on_ack(self, qid, cum, bitmap):
        with self.lock:
            for key in list(self.chunks.keys()):
                if key[0] != qid:
                    continue
                seq = key[1]
                ok = seq < cum or (cum <= seq < cum + 32 and
                                    (bitmap >> (seq - cum)) & 1)
                if not ok:
                    continue
                rec = self.chunks.pop(key)
                self.order.remove(key)
                if rec["acked"]:
                    self.stats["dup_ack"] += 1
                rec["acked"] = True
                self.stats["acked"] += 1
                self._log({"event": "acked", "qid": qid, "seq": seq,
                           "attempts": rec["sends"],
                           "rtt_ms": round((time.monotonic_ns() - rec["first"]) / 1e6, 1)})

    def on_mac_enq(self, key):
        """The AP has put this chunk into its TX queue; defer short RTO."""
        with self.lock:
            rec = self.chunks.get(key)
            if rec is None:
                return False
            rec["mac_pending"] = True
            rec["mac_enq_t"] = time.monotonic_ns()
            rec["last_event"] = rec["mac_enq_t"]
            self._log({"event": "mac_enq", "qid": key[0], "seq": key[1]})
            return True

    def on_mac_deq(self, key):
        """The AP has dequeued the chunk; keep pending until ACK/drop."""
        with self.lock:
            rec = self.chunks.get(key)
            if rec is None:
                return False
            rec["mac_deq_t"] = time.monotonic_ns()
            rec["last_event"] = rec["mac_deq_t"]
            self._log({"event": "mac_deq", "qid": key[0], "seq": key[1]})
            return True

    def on_mac_ack(self, key, acked=True):
        """Use the AP MAC result for this chunk.

        mac_reliable mode (simulation semantics): AckedMpdu deletes the
        chunk immediately; DroppedMpdu/MacTxDrop triggers an immediate
        resend.  Legacy mode: success suppresses the short application RTO
        while the app ACK is in flight; the final state is still decided by
        ``on_ack`` / ``tick``.
        """
        with self.lock:
            rec = self.chunks.get(key)
            if rec is None:
                return False
            if acked:
                if self.mac_reliable:
                    self.chunks.pop(key, None)
                    self.order.remove(key)
                    rec["acked"] = True
                    self.stats["mac_delivered"] += 1
                    self._log({"event": "mac_delivered", "qid": key[0],
                               "seq": key[1], "attempts": rec["sends"],
                               "rtt_ms": round((time.monotonic_ns() -
                                                rec["first"]) / 1e6, 1)})
                    return True
                rec["mac_acked"] = True
                rec["mac_ack_t"] = time.monotonic_ns()
                rec["mac_pending"] = False
                rec["last_event"] = rec["mac_ack_t"]
                self._log({"event": "mac_acked", "qid": key[0],
                           "seq": key[1], "attempts": rec["sends"]})
                return True
        return self.retry_now(key)

    def tick(self):
        """Return frames to resend; expire chunks past max_sends.

        In mac_reliable mode there is no RTO retransmission: resends happen
        only on AP MAC drop events (or the optional watchdog failsafe when
        no MAC event arrives at all inside the watchdog window).
        """
        now = time.monotonic_ns()
        out = []
        with self.lock:
            for key in list(self.order):
                rec = self.chunks.get(key)
                if rec is None:
                    continue
                if self.mac_reliable:
                    if (self.watchdog > 0
                            and now - rec.get("last_event", rec["last"])
                            >= self.watchdog * 1e9):
                        if rec["sends"] >= self.max_sends:
                            self.chunks.pop(key, None)
                            self.order.remove(key)
                            self.stats["expired"] += 1
                            self._log({"event": "expired", "qid": key[0],
                                       "seq": key[1],
                                       "attempts": rec["sends"]})
                            continue
                        self.stats["watchdog"] += 1
                        out.append(key)
                    continue
                if now - rec["last"] < self.rto * 1e9:
                    continue
                if (rec.get("mac_pending")
                        and now - rec.get("mac_enq_t", 0) < self.mac_rto * 1e9):
                    continue
                if (rec.get("mac_acked")
                        and now - rec.get("mac_ack_t", 0) < self.mac_rto * 1e9):
                    continue
                if rec["sends"] >= self.max_sends:
                    self.chunks.pop(key, None)
                    self.order.remove(key)
                    self.stats["expired"] += 1
                    self._log({"event": "expired", "qid": key[0], "seq": key[1],
                               "attempts": rec["sends"]})
                    continue
                self.stats["retx"] += 1
                out.append(key)
        for key in out:
            self._send(key)
        return [self.chunks[k]["frame"] for k in out if k in self.chunks]

    def retry_now(self, key):
        """Immediate resend after a local send failure (no RTO wait).

        Returns True when a resend was actually issued, False when the key is
        unknown or the per-chunk send budget is exhausted.
        """
        with self.lock:
            rec = self.chunks.get(key)
            if rec is None:
                return False
            if rec["sends"] >= self.max_sends:
                return False
        self.stats["retx"] += 1
        self._send(key)
        return True

    def clear(self):
        with self.lock:
            self.chunks.clear()
            self.order.clear()
            for k in self.stats:
                self.stats[k] = 0

    def pending(self):
        with self.lock:
            return len(self.chunks)

    def _log(self, obj):
        if self.ledger:
            self.ledger.write(json.dumps(obj, ensure_ascii=False) + "\n")

