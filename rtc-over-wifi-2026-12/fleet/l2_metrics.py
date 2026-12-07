#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Print L2/TCP client JSON metrics in one line."""

import json
import statistics
import sys


def pct(vals, p):
    vals = sorted(vals)
    return vals[min(len(vals) - 1, int(p * (len(vals) - 1)))] if vals else None


for path in sys.argv[1:]:
    o = json.load(open(path, encoding="utf-8"))
    st = o.get("stats", {})
    tl = o.get("timeline") or []
    dur = tl[-1]["t"] if tl else 0.0
    sent = st.get("frames", 0)
    acked = st.get("video_frames_acked")
    out = {
        "label": o.get("label"),
        "dur_s": round(dur, 2),
        "sent_fps": round(sent / dur, 2) if dur else None,
        "acked": acked,
        "acked_fps": round(acked / dur, 2) if acked and dur else None,
        "dropped": st.get("video_frames_dropped"),
        "retx": st.get("video_retx_frags"),
        "ttft_p50": round(statistics.median(st["ttft"]), 1)
        if st.get("ttft") else None,
        "ttft_p95": round(pct(st.get("ttft", []), 0.95), 1)
        if st.get("ttft") else None,
        "answered": st.get("answered"),
        "correct": st.get("correct"),
        "fmt": st.get("format_ok"),
    }
    print(json.dumps(out, ensure_ascii=False))
