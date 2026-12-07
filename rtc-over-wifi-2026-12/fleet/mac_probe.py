#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Sample MAC-layer counters (retries/failed/CCA/AQM) during an experiment.

Reads OW2 AP + OW3 STA + OW4 AP station dumps and 2.4G survey counters.
Also reads mac80211 per-station AQM (fq_codel) counters:
  /sys/kernel/debug/ieee80211/phy0/netdev:<if>/stations/<peer>/aqm
All counters are cumulative; analyze deltas between rows.
"""

import argparse
import csv
import os
import re
import sys
import time

import paramiko

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ow4_jump import Jump

KEY = os.path.expanduser("~/.ssh/id_ed25519_rtc_fleet")
OW2 = "192.168.240.12"
OW3 = "192.168.240.13"


def conn(host):
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(host, username="root", key_filename=KEY, timeout=6,
              banner_timeout=6, auth_timeout=6, allow_agent=False,
              look_for_keys=False)
    return c


def run(c, cmd, timeout=10):
    i, o, e = c.exec_command(cmd, timeout=timeout)
    return o.read().decode("utf-8", "replace")


def parse_stations(text):
    retries = failed = tx_packets = rx_packets = 0
    signals = []
    bitrates = []
    station_mac = None
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"Station\s+([0-9a-fA-F:]{17})", line)
        if m and station_mac is None:
            station_mac = m.group(1).lower()
        m = re.match(r"tx retries:\s*(\d+)", line)
        if m:
            retries += int(m.group(1))
        m = re.match(r"tx failed:\s*(\d+)", line)
        if m:
            failed += int(m.group(1))
        m = re.match(r"tx packets:\s*(\d+)", line)
        if m:
            tx_packets += int(m.group(1))
        m = re.match(r"rx packets:\s*(\d+)", line)
        if m:
            rx_packets += int(m.group(1))
        m = re.match(r"signal:\s*(-?\d+)", line)
        if m:
            signals.append(int(m.group(1)))
        m = re.match(r"tx bitrate:\s*([\d.]+)", line)
        if m:
            bitrates.append(float(m.group(1)))
    return {
        "station_mac": station_mac,
        "tx_retries": retries,
        "tx_failed": failed,
        "tx_packets": tx_packets,
        "rx_packets": rx_packets,
        "signal_min": min(signals) if signals else None,
        "tx_bitrate_max": max(bitrates) if bitrates else None,
    }


def parse_aqm(text):
    """Sum per-TID drops/overlimit/collisions/tx-packets from station aqm."""
    header = None
    sums = {"drops": 0, "overlimit": 0, "collisions": 0, "tx_packets": 0}
    for raw in text.splitlines():
        parts = raw.split()
        if not parts:
            continue
        if parts[0] == "tid":
            header = parts
            continue
        if header is None or not parts[0].isdigit():
            continue
        row = dict(zip(header, parts))
        for key, col in (("drops", "drops"), ("overlimit", "overlimit"),
                         ("collisions", "collisions"),
                         ("tx_packets", "tx-packets")):
            try:
                sums[key] += int(row.get(col, 0))
            except (TypeError, ValueError):
                pass
    return sums


def read_station_aqm(c, netdev, station_mac):
    if not station_mac:
        return None
    path = (f"/sys/kernel/debug/ieee80211/phy0/netdev:{netdev}"
            f"/stations/{station_mac}/aqm")
    text = run(c, f"cat {path} 2>/dev/null")
    return parse_aqm(text) if text.strip() else None


def parse_survey(text, freq="2462 MHz"):
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if freq in line:
            block = "\n".join(lines[i:i + 10])
            active = re.search(r"channel active time:\s*(\d+)", block)
            busy = re.search(r"channel busy time:\s*(\d+)", block)
            if active and busy:
                return int(active.group(1)), int(busy.group(1))
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=560)
    ap.add_argument("--interval", type=float, default=5)
    ap.add_argument("--output", required=True)
    ap.add_argument("--label", default="")
    args = ap.parse_args()

    c2 = conn(OW2)
    c3 = conn(OW3)
    j4 = Jump()
    fields = ["t", "label", "ow2_retries", "ow2_failed", "ow2_tx_packets",
              "ow2_rx_packets", "ow2_signal_min", "ow2_bitrate_max",
              "ow2_aqm_drops", "ow2_aqm_overlimit", "ow2_aqm_collisions",
              "ow2_aqm_tx_packets",
              "ow3_retries", "ow3_failed", "ow3_tx_packets", "ow3_rx_packets",
              "ow3_signal_min", "ow3_bitrate_max",
              "ow3_aqm_drops", "ow3_aqm_overlimit", "ow3_aqm_collisions",
              "ow3_aqm_tx_packets",
              "ow4_retries", "ow4_failed", "ow4_tx_packets",
              "ow2_active", "ow2_busy", "ow3_active", "ow3_busy"]
    out = open(args.output, "w", newline="", encoding="utf-8")
    w = csv.DictWriter(out, fieldnames=fields)
    w.writeheader()
    t0 = time.time()
    try:
        while time.time() - t0 < args.seconds:
            row = {"t": round(time.time() - t0, 2), "label": args.label}
            try:
                s2 = parse_stations(run(c2, "iw dev phy0.0-ap0.sta1 station dump"))
                row["ow2_retries"] = s2["tx_retries"]
                row["ow2_failed"] = s2["tx_failed"]
                row["ow2_tx_packets"] = s2["tx_packets"]
                row["ow2_rx_packets"] = s2["rx_packets"]
                row["ow2_signal_min"] = s2["signal_min"]
                row["ow2_bitrate_max"] = s2["tx_bitrate_max"]
                aqm2 = read_station_aqm(c2, "phy0.0-ap0", s2["station_mac"])
                if aqm2:
                    for key in ("drops", "overlimit", "collisions",
                                "tx_packets"):
                        row[f"ow2_aqm_{key}"] = aqm2[key]
                a, b = parse_survey(run(c2, "iw dev phy0.0-ap0 survey dump"))
                row["ow2_active"], row["ow2_busy"] = a, b
            except Exception as exc:
                print("ow2 sample error", exc, flush=True)
            try:
                s3 = parse_stations(run(c3, "iw dev phy0.0-sta0 station dump"))
                row["ow3_retries"] = s3["tx_retries"]
                row["ow3_failed"] = s3["tx_failed"]
                row["ow3_tx_packets"] = s3["tx_packets"]
                row["ow3_rx_packets"] = s3["rx_packets"]
                row["ow3_signal_min"] = s3["signal_min"]
                row["ow3_bitrate_max"] = s3["tx_bitrate_max"]
                aqm3 = read_station_aqm(c3, "phy0.0-sta0", s3["station_mac"])
                if aqm3:
                    for key in ("drops", "overlimit", "collisions",
                                "tx_packets"):
                        row[f"ow3_aqm_{key}"] = aqm3[key]
                a, b = parse_survey(run(c3, "iw dev phy0.0-sta0 survey dump"))
                row["ow3_active"], row["ow3_busy"] = a, b
            except Exception as exc:
                print("ow3 sample error", exc, flush=True)
            try:
                txt = j4.run("iw dev phy0.0-ap0 station dump", timeout=15)
                s4 = parse_stations(txt)
                row["ow4_retries"] = s4["tx_retries"]
                row["ow4_failed"] = s4["tx_failed"]
                row["ow4_tx_packets"] = s4["tx_packets"]
            except Exception as exc:
                print("ow4 sample error", exc, flush=True)
            w.writerow(row)
            out.flush()
            time.sleep(args.interval)
    finally:
        out.close()
        c2.close()
        c3.close()
        j4.close()


if __name__ == "__main__":
    main()
