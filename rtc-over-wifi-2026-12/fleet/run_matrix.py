#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run the four-group matrix: L2/TCP x OBSS off/on.

Each group uses the same 720p25 H.264 6 Mbps source, the same questions and
the same 9-class OBSS background (scaled).  Gateway-side ledgers are copied
back for frame-level metrics.
"""

import argparse
import json
import os
import subprocess
import sys
import time

import paramiko

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from obss_flows import guard, start as obss_start, stop as obss_stop

KEY = os.path.expanduser("~/.ssh/id_ed25519_rtc_fleet")
ORIN = "192.168.3.203"
BASE_OUT = os.path.join(os.environ.get("TEMP", r"C:\Users\15732\AppData\Local\Temp"),
                        "opencode")
OUTDIR = os.path.join(BASE_OUT, "matrix")
VIDEO = r"D:\Download\dataset_ref\video.mp4"
QUESTIONS = r"D:\Download\dataset_ref\questions.csv"


def orin_client():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(ORIN, username="root", key_filename=KEY, timeout=8,
              banner_timeout=8, auth_timeout=8, allow_agent=False,
              look_for_keys=False)
    return c


def orin_run(cmd, timeout=25):
    c = orin_client()
    try:
        i, o, e = c.exec_command(cmd, timeout=timeout)
        return o.read().decode("utf-8", "replace") + e.read().decode(
            "utf-8", "replace")
    finally:
        c.close()


def start_gateway(kind, nonce):
    unit = "rtc-gateway" if kind == "l2" else "tcp-gateway"
    other = "tcp-gateway" if kind == "l2" else "rtc-gateway"
    orin_run(f"systemctl stop {other} 2>/dev/null || true; "
             f"systemctl stop {unit} 2>/dev/null || true; sleep 1; "
             ": > /tmp/rtc_gateway_ledger.jsonl; "
             ": > /tmp/rtc_answer_ledger.jsonl; "
             ": > /tmp/rtc_tcp_gateway_ledger.jsonl")
    if kind == "l2":
        cmd = (
            "systemd-run --unit=rtc-gateway --collect "
            "--working-directory=/tmp/rtc_demo "
            "/usr/bin/python3 /tmp/rtc_demo/rtc_gateway_orin.py "
            "--iface eno1 --src-mac 4c:bb:47:4c:5f:34 "
            "--laptop-mac 40:c2:ba:52:70:95 --jpeg-quality 85 "
            f"--run-nonce {nonce} --max-tokens 256 "
            "--vllm http://127.0.0.1:8000 --model qwen2.5-vl-3b-instruct")
    else:
        cmd = (
            "systemd-run --unit=tcp-gateway --collect "
            "--setenv=PYTHONPATH=/tmp/rtc_demo/pyav_pkgs "
            "--working-directory=/tmp/rtc_demo "
            "/usr/bin/python3 /tmp/rtc_demo/tcp_gateway_orin.py "
            "--port 8765 --model qwen2.5-vl-3b-instruct "
            "--vllm http://127.0.0.1:8000 --jpeg-quality 85 "
            "--max-tokens 256 --ledger /tmp/rtc_tcp_gateway_ledger.jsonl")
    out = orin_run(cmd + "; sleep 3; systemctl is-active " + unit)
    if "active" not in out:
        raise RuntimeError(f"{unit} did not start: {out[:300]}")


def collect_ledger(kind, label):
    local = os.path.join(OUTDIR, f"{label}_{kind}.jsonl")
    src = ("/tmp/rtc_gateway_ledger.jsonl" if kind == "l2"
           else "/tmp/rtc_tcp_gateway_ledger.jsonl")
    c = orin_client()
    try:
        sftp = c.open_sftp()
        try:
            sftp.get(src, local)
        finally:
            sftp.close()
    finally:
        c.close()
    return local


def run_client(kind, label, questions, timeout):
    out_json = os.path.join(OUTDIR, f"{label}.json")
    if kind == "l2":
        script = os.path.join(HERE, "rtc_camera_client.py")
        cmd = [sys.executable, script, "--video", VIDEO,
               "--questions", QUESTIONS, "--sample", "1",
               "--max-questions", str(questions), "--duration", "0",
               "--timeout", str(timeout), "--no-preview",
               "--label", label, "--output", out_json,
               "--target-bitrate", "6000", "--gop", "50"]
    else:
        script = os.path.join(HERE, "tcp_camera_client.py")
        cmd = [sys.executable, script, "--video", VIDEO,
               "--questions", QUESTIONS, "--sample", "1",
               "--max-questions", str(questions), "--duration", "0",
               "--timeout", str(timeout), "--label", label,
               "--output", out_json, "--target-bitrate", "6000",
               "--gop", "50"]
    print("RUN", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=False)
    return out_json


def summarize(kind, label, client_json, ledger_path):
    out = {"label": label, "kind": kind}
    try:
        data = json.load(open(client_json, encoding="utf-8"))
    except Exception as exc:
        out["error"] = f"client json: {exc}"
        return out
    st = data.get("stats", {})
    timeline = data.get("timeline") or []
    t_end = timeline[-1]["t"] if timeline else None
    out.update({
        "frames_sent": st.get("frames"),
        "video_frames_acked": st.get("video_frames_acked"),
        "video_frames_dropped": st.get("video_frames_dropped"),
        "acked_fps": (round(st.get("video_frames_acked", 0) / t_end, 2)
                      if t_end else None),
        "questions": st.get("questions"),
        "answered": st.get("answered"),
        "correct": st.get("correct"),
        "format_ok": st.get("format_ok"),
        "ttft_ms": st.get("ttft"),
        "t_start_epoch": data.get("t_start_epoch"),
        "t_end_epoch": data.get("t_end_epoch"),
        "client_json": client_json,
        "ledger": ledger_path,
    })
    ev = []
    try:
        with open(ledger_path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    ev.append(json.loads(line))
                except Exception:
                    pass
    except Exception as exc:
        out["ledger_error"] = str(exc)
        return out
    frames = [e for e in ev if e.get("event") == "video_frame"]
    answers = [e for e in ev if e.get("event") == "answer"]
    out["gateway_frames"] = len(frames)
    if data.get("t_start_epoch") and data.get("t_end_epoch"):
        t0, t1 = data["t_start_epoch"], data["t_end_epoch"]
        win = [e for e in frames
               if e.get("ts") is not None and t0 <= e["ts"] <= t1]
        out["gateway_frames_in_window"] = len(win)
        out["gateway_fps"] = (round(len(win) / (t1 - t0), 2)
                              if t1 > t0 else None)
    ages = [a["frame_age_ms"] for a in answers
            if a.get("frame_age_ms") is not None]
    if ages:
        ages.sort()
        out["answer_frame_age_ms_p50"] = round(ages[len(ages) // 2], 1)
        out["answer_frame_age_ms_max"] = round(ages[-1], 1)
    out["gateway_answers"] = len(answers)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--groups", default="l2_off,l2_on,tcp_off,tcp_on")
    ap.add_argument("--scale", type=float, default=0.09)
    ap.add_argument("--questions", type=int, default=10)
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--flow-seconds", type=int, default=1800)
    ap.add_argument("--outdir", default="matrix")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    global OUTDIR
    OUTDIR = os.path.join(BASE_OUT, args.outdir)
    os.makedirs(OUTDIR, exist_ok=True)
    groups = [g.strip() for g in args.groups.split(",") if g.strip()]
    results = []
    for group in groups:
        kind, obss = group.split("_")
        label = f"{group}_q{args.questions}"
        nonce = f"{label}-{time.strftime('%H%M%S')}"
        print(f"\n===== {label} scale={args.scale} =====", flush=True)
        if args.dry_run:
            print("guard", "on" if kind == "l2" else "off",
                  "obss", obss)
            continue
        guard(kind == "l2")
        if obss == "on":
            obss_start(args.scale, args.flow_seconds)
            time.sleep(10)
        else:
            obss_stop()
            time.sleep(5)
        start_gateway(kind, nonce)
        probe = None
        probe_path = os.path.join(OUTDIR, f"{label}_mac.csv")
        if args.probe and kind == "l2":
            probe = subprocess.Popen(
                [sys.executable, os.path.join(HERE, "mac_probe.py"),
                 "--seconds", "600", "--interval", "5",
                 "--output", probe_path, "--label", label])
            time.sleep(2)
        client_json = run_client(kind, label, args.questions, args.timeout)
        if probe is not None:
            probe.terminate()
            try:
                probe.wait(timeout=10)
            except Exception:
                pass
        ledger = collect_ledger(kind, label)
        summary = summarize(kind, label, client_json, ledger)
        print("SUMMARY", json.dumps(summary, ensure_ascii=False), flush=True)
        results.append(summary)
    out = os.path.join(OUTDIR, "matrix_summary.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=2)
    print("wrote", out, flush=True)


if __name__ == "__main__":
    main()
