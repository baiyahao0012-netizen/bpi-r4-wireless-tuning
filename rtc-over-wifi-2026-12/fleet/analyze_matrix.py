#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render matrix_summary.json as a Markdown table."""

import json
import os
import statistics
import sys

TEMP = os.environ.get("TEMP", r"C:\Users\15732\AppData\Local\Temp")
PATH = os.path.join(TEMP, "opencode", "matrix", "matrix_summary.json")


def med(vals):
    return round(statistics.median(vals), 1) if vals else None


def metric(r):
    if r.get("kind") == "tcp":
        return r.get("gateway_fps")
    return r.get("acked_fps")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else PATH
    rows = json.load(open(path, encoding="utf-8"))
    base = {}
    for r in rows:
        kind = r.get("kind")
        if "_off" in r.get("label", "") and kind not in base:
            if metric(r):
                base[kind] = metric(r)
    print("| group | sent | acked/decoded | fps | drop vs off | TTFT p50 | "
          "answered | correct | fmt | frame age p50/max |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in rows:
        label = r.get("label", "?")
        fps = metric(r)
        drop = None
        b = base.get(r.get("kind"))
        if fps is not None and b:
            drop = round(b - fps, 2)
        ttft = med(r.get("ttft_ms") or [])
        age = None
        if r.get("answer_frame_age_ms_p50") is not None:
            age = (f"{r['answer_frame_age_ms_p50']}/"
                   f"{r.get('answer_frame_age_ms_max')}")
        frames = (r.get("gateway_frames_in_window")
                  if r.get("kind") == "tcp"
                  else r.get("video_frames_acked"))
        print(f"| {label} | {r.get('frames_sent')} | {frames} | "
              f"{fps} | {drop} | {ttft} | {r.get('answered')} | "
              f"{r.get('correct')} | {r.get('format_ok')} | {age} |")
    print("\nJSON:", path)


if __name__ == "__main__":
    main()
