#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compute simulation-style metrics from a client JSON + gateway ledger.

Usage:
    python fleet/sim_metrics.py --client run.json --gateway /tmp/gw.jsonl
"""

import argparse
import json
import math


def pct(values, p):
    vals = sorted(float(v) for v in values if v is not None)
    if not vals:
        return None
    if len(vals) == 1:
        return round(vals[0], 2)
    k = (len(vals) - 1) * p / 100.0
    lo = int(math.floor(k))
    hi = int(math.ceil(k))
    if lo == hi:
        return round(vals[lo], 2)
    return round(vals[lo] * (hi - k) + vals[hi] * (k - lo), 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client", required=True)
    ap.add_argument("--gateway", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    with open(args.client, encoding="utf-8") as fh:
        c = json.load(fh)
    st = c.get("stats", {})
    timeline = c.get("timeline", [])
    duration = timeline[-1]["t"] if timeline else None

    completed = []
    expired = []
    fec_recover = 0
    with open(args.gateway, encoding="utf-8") as fh:
        for line in fh:
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if ev.get("event") == "video_frame":
                if ev.get("latency_ms") is not None:
                    completed.append(ev["latency_ms"])
            elif ev.get("event") == "video_expired":
                if ev.get("age_ms") is not None:
                    expired.append(ev["age_ms"])
            elif ev.get("event") == "fec_recover":
                fec_recover += 1

    frames = int(st.get("frames", 0) or 0)
    planned = int(c.get("dataset_questions", 0) or 0)
    answered = int(st.get("answered", 0) or 0)
    finals = st.get("answers_final", []) or []
    ttft = st.get("ttft", []) or []
    itl = st.get("itl", []) or []
    e2e = [x.get("e2e_ms") for x in finals if x.get("e2e_ms") is not None]
    format_ok = sum(1 for x in finals if x.get("format_ok"))
    correct = sum(1 for x in finals if x.get("correct"))
    all_ages = completed + expired

    out = {
        "duration_s": duration,
        "planned_questions": planned,
        "asked_questions": int(st.get("questions", 0) or 0),
        "answered_questions": answered,
        "answer_completion": round(answered / planned, 4) if planned else None,
        "format_ok": format_ok,
        "format_rate_answered": round(format_ok / answered, 4) if answered else None,
        "correct": correct,
        "accuracy_planned": round(correct / planned, 4) if planned else None,
        "accuracy_answered": round(correct / answered, 4) if answered else None,
        "ttft_ms_p50": pct(ttft, 50),
        "ttft_ms_p95": pct(ttft, 95),
        "itl_ms_p50": pct(itl, 50),
        "itl_ms_p95": pct(itl, 95),
        "e2e_ms_p50": pct(e2e, 50),
        "e2e_ms_p95": pct(e2e, 95),
        "video_frames_sent": frames,
        "video_frames_gateway_completed": len(completed),
        "video_frames_gateway_expired": len(expired),
        "video_delivery_completed": round(len(completed) / frames, 4) if frames else None,
        "video_delivery_acked": round(
            int(st.get("video_frames_acked", 0) or 0) / frames, 4
        ) if frames else None,
        "video_sent_fps": round(frames / duration, 2) if duration else None,
        "video_completed_fps": round(len(completed) / duration, 2) if duration else None,
        "frame_age_ms_p95_completed": pct(completed, 95),
        "frame_age_ms_p95_all": pct(all_ages, 95),
        "fec_packets": int(st.get("video_fec_pkts", 0) or 0),
        "fec_overhead": round(
            int(st.get("video_fec_pkts", 0) or 0) / max(1, int(st.get("frags", 0) or 0)), 4
        ),
        "fec_recovered": fec_recover,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
