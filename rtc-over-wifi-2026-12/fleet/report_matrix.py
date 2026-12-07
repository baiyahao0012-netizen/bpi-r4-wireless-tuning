#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a Markdown table from a run_matrix summary (L2 and TCP groups)."""

import json
import os
import statistics
import sys


def pct(vals, p):
    vals = [v for v in vals if v is not None]
    vals.sort()
    return round(vals[min(len(vals) - 1, int(p * (len(vals) - 1)))], 2) \
        if vals else None


def load_client(path):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return {}


def ledger_answers(path):
    out = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except Exception:
                    continue
                if e.get("event") == "answer":
                    out.append(e)
    except Exception:
        pass
    return out


def metrics(r):
    client = load_client(r.get("client_json", ""))
    st = client.get("stats", {})
    tl = client.get("timeline") or []
    dur = tl[-1]["t"] if tl else None
    if dur is None and r.get("t_start_epoch") and r.get("t_end_epoch"):
        dur = r["t_end_epoch"] - r["t_start_epoch"]
    kind = r.get("kind")
    sent = r.get("frames_sent") or 0
    acked = r.get("video_frames_acked")
    gateway = r.get("gateway_frames_in_window") or r.get("gateway_frames")
    m = {
        "label": r.get("label"),
        "kind": kind,
        "dur": round(dur, 2) if dur else None,
        "sent": sent,
        "sent_fps": round(sent / dur, 2) if dur else None,
        "ack": acked,
        "ack_fps": round(acked / dur, 2) if acked and dur else None,
        "dropped": r.get("video_frames_dropped"),
        "gateway": gateway,
        "gateway_fps": (round(gateway / dur, 2)
                        if gateway and dur and kind == "l2"
                        else r.get("gateway_fps")),
        "ttft": r.get("ttft_ms") or [],
        "answered": r.get("answered"),
        "correct": r.get("correct"),
        "fmt": r.get("format_ok"),
        "age_p50": r.get("answer_frame_age_ms_p50"),
        "age_max": r.get("answer_frame_age_ms_max"),
    }
    sb = st.get("send_block_ms") or []
    m["sb_p50"] = pct(sb, .50)
    m["sb_p95"] = pct(sb, .95)
    m["sb_p99"] = pct(sb, .99)
    m["sb_max"] = round(max(sb), 2) if sb else None
    ans = ledger_answers(r.get("ledger", ""))
    m["no_frame"] = sum(1 for a in ans if a.get("used_frame_idx") is None)
    return m


def main():
    path = sys.argv[1]
    rows = [metrics(r) for r in json.load(open(path, encoding="utf-8"))]
    base = {}
    for m in rows:
        if "_off" in (m["label"] or "") and m["kind"] not in base:
            base[m["kind"]] = m
    print("| group | dur s | sent fps | ACK fps | gateway fps | "
          "ACK drop | delivered drop | TTFT p50/p95 ms | "
          "send_block p99/max ms | answered | correct/fmt | no-frame |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for m in rows:
        b = base.get(m["kind"], {})
        ack_drop = (round(b["ack_fps"] - m["ack_fps"], 2)
                    if m["ack_fps"] is not None and b.get("ack_fps")
                    else None)
        del_drop = (round(b["gateway_fps"] - m["gateway_fps"], 2)
                    if m["gateway_fps"] and b.get("gateway_fps") else None)
        ttft = f"{pct(m['ttft'], .5)}/{pct(m['ttft'], .95)}"
        sb = (f"{m['sb_p99']}/{m['sb_max']}"
              if m["sb_p99"] is not None else "-")
        fmt = f"{m['correct']}/{m['fmt']}"
        print(f"| {m['label']} | {m['dur']} | {m['sent_fps']} | "
              f"{m['ack_fps'] if m['ack_fps'] is not None else '-'} | "
              f"{m['gateway_fps']} | {ack_drop if ack_drop is not None else '-'} | "
              f"{del_drop if del_drop is not None else '-'} | {ttft} | "
              f"{sb} | {m['answered']} | {fmt} | {m['no_frame']} |")


if __name__ == "__main__":
    main()
