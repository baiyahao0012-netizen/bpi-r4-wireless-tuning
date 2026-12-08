#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Start/stop the 9-class simulation-aligned OBSS background on OW4 (AP) + OW1 (STA).

Classes follow the ns-3 sim (helper/service-defined-wifi-traffic-helper.cc):
  - video-call : TgaxVideoTraffic CUSTOM (Weibull frame sizes, shape 0.8099,
                 scale = 6950*rate/2Mbps, cadence = mean*8/rate), UDP, 2 Mbps,
                 TOS 0x70 -> AC_BE, bidirectional.
  - gaming     : RtaTigMobileGaming CUSTOM (LEV interarrival ~15 ms,
                 LEV packet sizes ~rate*15ms/8), UDP, 128 Kbps,
                 TOS 0xc0 -> AC_VO, bidirectional.
  - dl/ul-video: TgaxVideoTraffic 10 Mbps one direction, TOS 0xb8 -> AC_VI.
  - file-upload: TCP OnOff 4 Mbps UL.
  - email      : TCP OnOff 128 Kbps each way.
  - web        : 3GPP page (10710 B main + 4x7758 B embedded) fetched from
                 OW4's uhttpd; reading gap = 41354 B*8/(1 Mbps*scale).
  - bg-upload/download: UDP OnOff 10 Mbps, 1448 B payload, TOS 0x70.
UDP "收端" is a real udp_sink at the destination (sim PacketSink).

Base (1x) offered load is 49.512 Mbps; the default 0.03x scale gives 1.48536.

Flows are split over the three OW1 STA vifs that actually pass unicast:
  .150: video-call DL/UL, email DL/UL (TCP), web DL, bg-upload UL
  .154: gaming DL/UL, file-upload UL (TCP), bg-download DL
  .157: video DL/UL

This script only orchestrates; it does not touch rtc_guard.  Use
``guard-off`` before TCP/WebSocket runs and ``guard-on`` before L2 runs.
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time

import paramiko

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ow4_jump import Jump

KEY = os.path.expanduser("~/.ssh/id_ed25519_rtc_fleet")
OW1 = "192.168.240.11"
BASE_MBPS = 49.512

# Simulation TOS -> AC mapping: tos>>5; 0x70->BE(3), 0xb8->VI(5), 0xc0->VO(6).
TOS_BE = 0x70
TOS_VI = 0xB8
TOS_VO = 0xC0

# name, direction, transport, model, ow1_ip, port, base Mbps, tos
CLASSES = [
    dict(name="video_call_dl", direction="dl", proto="udp", model="weibull",
         ip="192.168.2.150", port=6001, mbps=2.0, tos=TOS_BE),
    dict(name="video_call_ul", direction="ul", proto="udp", model="weibull",
         ip="192.168.2.150", port=6101, mbps=2.0, tos=TOS_BE),
    dict(name="gaming_dl", direction="dl", proto="udp", model="lev",
         ip="192.168.2.154", port=6002, mbps=0.128, tos=TOS_VO),
    dict(name="gaming_ul", direction="ul", proto="udp", model="lev",
         ip="192.168.2.154", port=6102, mbps=0.128, tos=TOS_VO),
    dict(name="video_dl", direction="dl", proto="udp", model="weibull",
         ip="192.168.2.157", port=6005, mbps=10.0, tos=TOS_VI),
    dict(name="video_ul", direction="ul", proto="udp", model="weibull",
         ip="192.168.2.157", port=6105, mbps=10.0, tos=TOS_VI),
    dict(name="file_upload_ul", direction="ul", proto="tcp", model="cbr",
         ip="192.168.2.154", port=6201, mbps=4.0, tos=TOS_BE),
    dict(name="email_dl", direction="dl", proto="tcp", model="cbr",
         ip="192.168.2.150", port=6203, mbps=0.128, tos=TOS_BE),
    dict(name="email_ul", direction="ul", proto="tcp", model="cbr",
         ip="192.168.2.150", port=6202, mbps=0.128, tos=TOS_BE),
    dict(name="web_dl", direction="dl", proto="http", model="page",
         ip="192.168.2.150", port=80, mbps=1.0, tos=TOS_BE),
    dict(name="bg_upload_ul", direction="ul", proto="udp", model="cbr",
         ip="192.168.2.150", port=6104, mbps=10.0, tos=TOS_BE),
    dict(name="bg_download_dl", direction="dl", proto="udp", model="cbr",
         ip="192.168.2.154", port=6004, mbps=10.0, tos=TOS_BE),
]

N_PKTS = {6001: 1, 6101: 1, 6002: 1, 6102: 1, 6005: 2, 6105: 2,
          6104: 2, 6004: 2}

GAMING_INTERVAL_MS = 15.0
# 3GPP HTTP default page: 1 x 10710 B main + ~3.95 x 7758 B embedded.
WEB_PAGE_BYTES = 10710 + 3.95 * 7758
WEB_MAIN_BYTES = 10710
WEB_EMB_BYTES = 7758
WEB_EMB_COUNT = 4


def ow1_client():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(OW1, username="root", key_filename=KEY, timeout=6,
              banner_timeout=6, auth_timeout=6, allow_agent=False,
              look_for_keys=False)
    return c


def ow1_run(cmd, timeout=30):
    c = ow1_client()
    try:
        i, o, e = c.exec_command(cmd, timeout=timeout)
        out = o.read().decode("utf-8", "replace")
        out += e.read().decode("utf-8", "replace")
        return out
    finally:
        c.close()


def rate(mbps):
    return f"{mbps:.5f}"


OW4_AP = "192.168.2.1"


def udp_cmd(c, r_mbps, flow_seconds, src=None, dst=None):
    """Build one simulation-aligned udp_rate command for class c.

    ``dst`` overrides the destination: DL classes send TO the STA ip
    (c["ip"]), UL classes send FROM the STA ip toward the OW4 AP.
    """
    parts = ["setsid", "/tmp/udp_rate", "-c", dst or c["ip"],
             "-p", str(c["port"]),
             "-b", rate(r_mbps), "-t", str(flow_seconds),
             "-T", hex(c["tos"])]
    if src:
        parts += ["-s", src]
    if c["model"] == "weibull":
        parts += ["-M", "weibull"]
    elif c["model"] == "lev":
        mean_bytes = r_mbps * 1e6 * (GAMING_INTERVAL_MS / 1000.0) / 8.0
        parts += ["-M", "lev", "-I", str(GAMING_INTERVAL_MS),
                  "-Z", f"{mean_bytes:.2f}"]
    else:
        parts += ["-M", "cbr", "-n", str(N_PKTS.get(c["port"], 1))]
    return " ".join(parts) + f" >/tmp/{_dir_tag(c)}.log 2>&1 &"


def tcp_cmd(c, r_mbps, flow_seconds, src=None, dst=None):
    parts = ["setsid", "/tmp/tcp_rate", "-c", dst or c["ip"],
             "-p", str(c["port"]),
             "-b", rate(r_mbps), "-t", str(flow_seconds),
             "-T", hex(c["tos"])]
    if src:
        parts += ["-s", src]
    return " ".join(parts) + f" >/tmp/{_dir_tag(c)}.log 2>&1 &"


def _dir_tag(c):
    return ("dl" if c["direction"] == "dl" else "ul") + str(c["port"])


def sink_lines(ports, kind="udp"):
    exe = "/tmp/udp_sink" if kind == "udp" else "/tmp/tcp_sink"
    lines = []
    for p in ports:
        lines.append(
            f"pgrep -f '{exe[5:]} -l {p}' >/dev/null || "
            f"({exe} -l {p} >/tmp/sink{p}.log 2>&1 &)")
    return lines


def build_dl(scale, flow_seconds=1800, phase="both"):
    """Runs on OW4 (AP): phase=sinks -> UL-side sinks + web objects;
    phase=flows -> DL sources.  Two-phase start keeps every TCP/UDP
    receiver up before its sender (sim installs all PacketSinks first)."""
    lines = ["#!/bin/sh"]
    if phase in ("sinks", "both"):
        lines += [
            "killall udp_rate tcp_rate 2>/dev/null",
            "killall udp_sink tcp_sink 2>/dev/null",
            # 3GPP page objects served by uhttpd
            f"dd if=/dev/zero of=/www/web_main.bin bs={WEB_MAIN_BYTES} count=1 2>/dev/null",
            f"dd if=/dev/zero of=/www/web_emb.bin bs={WEB_EMB_BYTES} count=1 2>/dev/null",
            "dd if=/dev/zero of=/www/web3750.bin bs=3750 count=1 2>/dev/null",
            # ARP warm-up (sim: arpWarmup) so the first flows don't stall in
            # neighbour resolution.
            "for ip in 150 154 157; do ping -c1 -W1 192.168.2.$ip "
            ">/dev/null 2>&1; done",
        ]
        lines += sink_lines([6201, 6202], kind="tcp")
        lines += sink_lines([c["port"] for c in CLASSES
                             if c["direction"] == "ul" and c["proto"] == "udp"],
                            kind="udp")
    if phase in ("flows", "both"):
        lines.append("killall udp_rate tcp_rate 2>/dev/null")
        for c in CLASSES:
            if c["direction"] != "dl" or c["proto"] == "http":
                continue
            r = c["mbps"] * scale
            if c["proto"] == "udp":
                lines.append(udp_cmd(c, r, flow_seconds))
            else:
                lines.append(tcp_cmd(c, r, flow_seconds))
    lines.append("sleep 1")
    return "\n".join(lines) + "\n"


def build_ul(scale, flow_seconds=1800, phase="both"):
    """Runs on OW1 (STA): phase=sinks -> DL-side sinks; phase=flows ->
    UL sources + web client loop."""
    lines = ["#!/bin/sh"]
    if phase in ("sinks", "both"):
        lines += [
            "killall udp_rate tcp_rate 2>/dev/null",
            "killall udp_sink tcp_sink 2>/dev/null",
        ]
        lines += sink_lines([6203], kind="tcp")
        lines += sink_lines([c["port"] for c in CLASSES
                             if c["direction"] == "dl" and c["proto"] == "udp"],
                            kind="udp")
    if phase in ("flows", "both"):
        lines += [
            "killall udp_rate tcp_rate 2>/dev/null",
            "[ -f /tmp/web_loop.pid ] && kill $(cat /tmp/web_loop.pid) 2>/dev/null",
            "killall wget 2>/dev/null",
            # ARP warm-up per source address (sim: arpWarmup).
            "for ip in 150 154 157; do ping -c1 -W1 -I 192.168.2.$ip "
            "192.168.2.1 >/dev/null 2>&1; done",
        ]
        for c in CLASSES:
            if c["direction"] != "ul":
                continue
            r = c["mbps"] * scale
            if c["proto"] == "udp":
                lines.append(udp_cmd(c, r, flow_seconds, src=c["ip"], dst=OW4_AP))
            elif c["proto"] == "tcp":
                lines.append(tcp_cmd(c, r, flow_seconds, src=c["ip"], dst=OW4_AP))
        lines.append("setsid /tmp/web_loop.sh >/tmp/web.log 2>&1 &")
        lines.append("echo $! > /tmp/web_loop.pid")
    lines.append("sleep 1")
    return "\n".join(lines) + "\n"


def web_loop(scale):
    """3GPP HTTP page loop: main + embedded objects, reading gap per 1 Mbps."""
    gap = WEB_PAGE_BYTES * 8.0 / (1e6 * scale)
    body = ["#!/bin/sh", "while true; do",
            "  wget -q -O /dev/null http://192.168.2.1/web_main.bin"]
    for i in range(WEB_EMB_COUNT):
        body.append("  wget -q -O /dev/null http://192.168.2.1/web_emb.bin")
    body.append(f"  sleep {gap:.3f}")
    body += ["done", ""]
    return "\n".join(body)


# Kept for backwards compatibility with older callers.
WEB_LOOP = web_loop(0.03)


def upload_text(text, remote):
    fd, path = tempfile.mkstemp(prefix="obss_", suffix=".sh")
    try:
        with os.fdopen(fd, "w", newline="\n") as fh:
            fh.write(text)
        if remote.startswith("ow4:"):
            j = Jump()
            try:
                j.upload(path, remote[4:])
            finally:
                j.close()
        else:
            dest = remote[4:] if remote.startswith("ow1:") else remote
            c = ow1_client()
            try:
                i, o, e = c.exec_command(
                    f"cat > {dest} && chmod +x {dest}")
                i.write(text)
                i.channel.shutdown_write()
                o.channel.recv_exit_status()
            finally:
                c.close()
    finally:
        os.unlink(path)


def ensure_ow1_policy():
    """Restore per-source OBSS routing after an OW1 reboot."""
    cmd = ("ip rule add from 192.168.2.150 lookup 200 pref 200 2>/dev/null || true; "
           "ip rule add from 192.168.2.154 lookup 204 pref 204 2>/dev/null || true; "
           "ip rule add from 192.168.2.157 lookup 207 pref 207 2>/dev/null || true; "
           "ip route add 192.168.2.0/24 dev phy0.1-sta0 src 192.168.2.150 table 200 2>/dev/null || true; "
           "ip route add 192.168.2.0/24 dev phy0.1-sta1 src 192.168.2.154 table 204 2>/dev/null || true; "
           "ip route add 192.168.2.0/24 dev phy0.1-sta2 src 192.168.2.157 table 207 2>/dev/null || true; "
           "ip rule")
    return ow1_run(cmd)


def start(scale, flow_seconds=1800):
    print("OW1 policy:\n" + ensure_ow1_policy(), flush=True)
    upload_text(build_dl(scale, flow_seconds, "sinks"), "ow4:/tmp/obss_dl_sinks.sh")
    upload_text(build_ul(scale, flow_seconds, "sinks"), "ow1:/tmp/obss_ul_sinks.sh")
    upload_text(build_dl(scale, flow_seconds, "flows"), "ow4:/tmp/obss_dl_flows.sh")
    upload_text(build_ul(scale, flow_seconds, "flows"), "ow1:/tmp/obss_ul_flows.sh")
    upload_text(web_loop(scale), "ow1:/tmp/web_loop.sh")

    # Phase 1: every sink up on both ends.
    j = Jump()
    try:
        out4 = j.run("chmod +x /tmp/obss_dl_sinks.sh; sh /tmp/obss_dl_sinks.sh; "
                     "echo sinks_ok", timeout=25)
    finally:
        j.close()
    out1 = ow1_run("chmod +x /tmp/obss_ul_sinks.sh; sh /tmp/obss_ul_sinks.sh; "
                   "echo sinks_ok", timeout=25)
    time.sleep(2)

    # Phase 2: all sources.
    j = Jump()
    try:
        out4 = j.run("chmod +x /tmp/obss_dl_flows.sh; sh /tmp/obss_dl_flows.sh; "
                     "sleep 1; ps w | grep -E 'udp_rate|tcp_rate' | "
                     "grep -v grep", timeout=30)
    finally:
        j.close()
    out1 = ow1_run("chmod +x /tmp/obss_ul_flows.sh /tmp/web_loop.sh; "
                   "sh /tmp/obss_ul_flows.sh; sleep 1; "
                   "ps w | grep -E 'udp_rate|tcp_rate|web_loop' | "
                   "grep -v grep", timeout=30)
    print("sinks:", out4.strip()[:60], "/", out1.strip()[:60])
    print("OW4 flows:\n" + out4)
    print("OW1 flows:\n" + out1)
    print(f"scale={scale} offered={BASE_MBPS * scale:.5f} Mbps")


def stop():
    j = Jump()
    try:
        out4 = j.run("killall udp_rate tcp_rate udp_sink tcp_sink 2>/dev/null; "
                     "sleep 2; "
                     "killall -9 udp_rate tcp_rate udp_sink tcp_sink 2>/dev/null; "
                     "sleep 1; ps w | grep -E 'udp_rate|tcp_rate|sink' | "
                     "grep -v grep | wc -l", timeout=25)
    finally:
        j.close()
    out1 = ow1_run("killall udp_rate tcp_rate udp_sink tcp_sink 2>/dev/null; "
                   "[ -f /tmp/web_loop.pid ] && kill $(cat /tmp/web_loop.pid) 2>/dev/null; "
                   "killall wget 2>/dev/null; sleep 2; "
                   "killall -9 udp_rate tcp_rate udp_sink tcp_sink 2>/dev/null; "
                   "killall -9 wget 2>/dev/null; sleep 1; "
                   "ps w | grep -E 'udp_rate|tcp_rate|sink|web_loop' | "
                   "grep -v grep | wc -l", timeout=25)
    print("OW4 remaining:", out4.strip() or "0")
    print("OW1 remaining:", out1.strip() or "0")


def cca():
    out = []
    for host, iface, label in (("192.168.240.12", "phy0.0-ap0", "OW2"),
                               ("192.168.240.13", "phy0.0-sta0", "OW3")):
        c = paramiko.SSHClient()
        c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        c.connect(host, username="root", key_filename=KEY, timeout=6,
                  banner_timeout=6, auth_timeout=6, allow_agent=False,
                  look_for_keys=False)
        cmd = (f"a=$(iw dev {iface} survey dump | grep -A6 '5180 MHz' | "
               "awk '/channel active time/{x=$4} /channel busy time/{y=$4} "
               "END{print x,y}'); sleep 3; "
               f"b=$(iw dev {iface} survey dump | grep -A6 '5180 MHz' | "
               "awk '/channel active time/{x=$4} /channel busy time/{y=$4} "
               "END{print x,y}'); echo $a $b")
        i, o, e = c.exec_command(cmd, timeout=15)
        vals = o.read().decode().split()
        c.close()
        try:
            a1, b1, a2, b2 = map(int, vals)
            out.append(f"{label} CCA busy {100.0 * (b2 - b1) / (a2 - a1):.1f}%")
        except Exception:
            out.append(f"{label} CCA ? {vals}")
    return " | ".join(out)


def status():
    j = Jump()
    try:
        out4 = j.run("for f in /tmp/dl6001.log /tmp/dl6002.log "
                     "/tmp/dl6004.log /tmp/dl6005.log /tmp/dl6203.log; do "
                     "echo -n \"$f \"; tail -1 $f 2>/dev/null; done; "
                     "for f in /tmp/sink6101.log /tmp/sink6102.log "
                     "/tmp/sink6104.log /tmp/sink6105.log /tmp/sink6201.log "
                     "/tmp/sink6202.log; do echo -n \"$f \"; tail -1 $f "
                     "2>/dev/null; done", timeout=20)
    finally:
        j.close()
    out1 = ow1_run("for f in /tmp/ul6101.log /tmp/ul6102.log "
                   "/tmp/ul6104.log /tmp/ul6105.log /tmp/ul6201.log "
                   "/tmp/ul6202.log; do echo -n \"$f \"; tail -1 $f "
                   "2>/dev/null; done; "
                   "for f in /tmp/sink6001.log /tmp/sink6002.log "
                   "/tmp/sink6004.log /tmp/sink6005.log /tmp/sink6203.log; do "
                   "echo -n \"$f \"; tail -1 $f 2>/dev/null; done; "
                   "echo -n 'web '; wc -c < /tmp/web.log 2>/dev/null", timeout=20)
    print("OW4:\n" + out4)
    print("OW1:\n" + out1)
    print(cca())


def guard(enable):
    j = Jump()
    try:
        for host in ("192.168.240.11", "192.168.240.13"):
            c = paramiko.SSHClient()
            c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            c.connect(host, username="root", key_filename=KEY, timeout=6,
                      banner_timeout=6, auth_timeout=6, allow_agent=False,
                      look_for_keys=False)
            if enable:
                cmd = ("[ -s /root/rtc_guard.nft ] && "
                       "nft -f /root/rtc_guard.nft 2>/dev/null; "
                       "nft list tables | grep rtc_guard || echo missing")
            else:
                cmd = ("if nft list table bridge rtc_guard >/dev/null "
                       "2>&1; then nft list table bridge rtc_guard > "
                       "/root/rtc_guard.nft; nft delete table bridge "
                       "rtc_guard; fi; echo off")
            i, o, e = c.exec_command(cmd, timeout=15)
            print(host, o.read().decode("utf-8", "replace").strip())
            c.close()
    finally:
        j.close()


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("start")
    p.add_argument("--scale", type=float, default=0.03)
    p.add_argument("--flow-seconds", type=int, default=1800)
    sub.add_parser("stop")
    sub.add_parser("status")
    sub.add_parser("guard-on")
    sub.add_parser("guard-off")
    args = ap.parse_args()
    if args.cmd == "start":
        start(args.scale, args.flow_seconds)
    elif args.cmd == "stop":
        stop()
    elif args.cmd == "status":
        status()
    elif args.cmd == "guard-on":
        guard(True)
    elif args.cmd == "guard-off":
        guard(False)


if __name__ == "__main__":
    main()
