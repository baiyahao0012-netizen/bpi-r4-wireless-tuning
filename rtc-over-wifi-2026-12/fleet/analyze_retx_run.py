#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Summarise one RTC-over-MAC retransmission run.

Inputs:
  * client JSON produced by rtc_camera_client.py --output
  * gateway ledger (JSONL) from Orin /tmp/rtc_gateway_ledger.jsonl

The gateway ledger is optional; without it the video completion / latency
numbers fall back to the client-side ACK counters.
"""

import argparse
import json
import os
import statistics


def pct(values, p):
    if not values:
        return None
    vals = sorted(values)
    idx = max(0, min(len(vals) - 1,
                     int(round((len(vals) - 1) * p / 100.0))))
    return vals[idx]


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_ledger(path):
    rows = []
    if not path or not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client-json", required=True)
    ap.add_argument("--gateway-ledger", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    d = load_json(args.client_json)
    s = d.get("stats", {})
    timeline = d.get("timeline") or []
    duration = timeline[-1]["t"] if timeline else None

    answered = int(s.get("answered", 0))
    questions = int(s.get("questions", 0))
    correct = int(s.get("correct", 0))
    format_ok = int(s.get("format_ok", 0))
    ttft = list(s.get("ttft") or [])
    itl = list(s.get("itl") or [])

    video_bytes = int(s.get("video_bytes", 0))
    frames_sent = int(s.get("frames", 0))
    fps = round(frames_sent / duration, 2) if duration else None
    mbps = round(video_bytes * 8.0 / 1e6 / duration, 2) if duration else None

    ledger = load_ledger(args.gateway_ledger)
    completed = {}
    expired = set()
    answers = []
    for row in ledger:
        event = row.get("event")
        if event == "video_frame":
            completed[int(row["idx"])] = row
        elif event == "video_expired":
            expired.add(int(row["idx"]))
        elif event == "answer":
            answers.append(row)

    lat = [float(r["latency_ms"]) for r in completed.values()]
    stale = [a for a in answers
             if a.get("used_frame_idx") is not None
             and a.get("requested_frame_idx") is not None
             and a["used_frame_idx"] < a["requested_frame_idx"]]
    newer = [a for a in answers
             if a.get("used_frame_idx") is not None
             and a.get("requested_frame_idx") is not None
             and a["used_frame_idx"] > a["requested_frame_idx"]]

    summary = {
        "label": d.get("label"),
        "obss": d.get("obss_expected"),
        "duration_s": duration,
        "adaptive": d.get("adaptive"),
        "video_retx": d.get("video_retx"),
        "frames_sent": frames_sent,
        "video_fps": fps,
        "video_mbps": mbps,
        "video_bytes": video_bytes,
        "client_frames_acked": s.get("video_frames_acked"),
        "client_frames_dropped": s.get("video_frames_dropped"),
        "client_retx_frags": s.get("video_retx_frags"),
        "retx_frag_ratio": round(
            s.get("video_retx_frags", 0) / max(1, s.get("frags", 1)), 4),
        "gateway_completed_frames": len(completed),
        "gateway_expired_frames": len(expired),
        "gateway_delivery_ratio": round(
            len(completed) / max(1, frames_sent), 4),
        "reassembly_ms_p50": pct(lat, 50),
        "reassembly_ms_p95": pct(lat, 95),
        "reassembly_ms_p99": pct(lat, 99),
        "reassembly_ms_max": max(lat) if lat else None,
        "questions": questions,
        "answered": answered,
        "completion": round(answered / max(1, questions), 4),
        "correct": correct,
        "accuracy_of_answered": round(correct / max(1, answered), 4),
        "accuracy_of_planned": round(correct / max(1, questions), 4),
        "format_ok": format_ok,
        "ttft_ms_mean": round(statistics.mean(ttft), 1) if ttft else None,
        "ttft_ms_p50": pct(ttft, 50),
        "ttft_ms_p95": pct(ttft, 95),
        "ttft_ms_p99": pct(ttft, 99),
        "itl_ms_mean": round(statistics.mean(itl), 2) if itl else None,
        "itl_ms_p50": pct(itl, 50),
        "itl_ms_p95": pct(itl, 95),
        "itl_ms_p99": pct(itl, 99),
        "stale_frame_questions": len(stale),
        "newer_frame_questions": len(newer),
        "stale_frames": [
            {"qid": a["qid"], "used": a["used_frame_idx"],
             "requested": a["requested_frame_idx"],
             "age_ms": a.get("frame_age_ms")}
            for a in stale
        ],
        "newer_frames": [
            {"qid": a["qid"], "used": a["used_frame_idx"],
             "requested": a["requested_frame_idx"],
             "age_ms": a.get("frame_age_ms")}
            for a in newer
        ],
        "final_quality": d.get("final_quality"),
        "final_fps": d.get("final_fps"),
        "final_target_kbps": d.get("final_target_kbps"),
    }

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)
        print(f"[out] {args.out}")


if __name__ == "__main__":
    main()
