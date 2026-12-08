#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Start/stop the 9-class scaled OBSS background on OW4 (AP) + OW1 (STA).

Classes follow docs/SIM_DEV_L2_ALIGNMENT.md section 1.3.  The base (1x) offered
load is 49.512 Mbps; the default 0.03x scale gives 1.48536 Mbps, which was
calibrated to a 3-5 fps drop of the L2 client ACK rate.

Flows are split over the three OW1 STA vifs that actually pass unicast:
  .150: class1 DL/UL, class6 DL/UL (TCP), class8 UL, web
  .154: class2 DL/UL, class5 UL (TCP), class9 DL
  .157: class3 DL, class4 UL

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

# name, direction, transport, ow1_ip, port, base Mbps
# 3-STA OBSS layout (measured data-plane concurrency on this hardware is 3;
# a 4th concurrent STA intermittently goes half-dead).  Historical IPs:
#   .150 video-call + email + web + bg-upload, .154 gaming + file + bg-dl,
#   .157 video dl/ul.  laptop USB (6003/6103) is an optional extra STA and is
#   intentionally not assigned here.
CLASSES = [
    ("video_call_dl", "dl", "udp", "192.168.2.150", 6001, 2.0),
    ("video_call_ul", "ul", "udp", "192.168.2.150", 6101, 2.0),
    ("gaming_dl", "dl", "udp", "192.168.2.154", 6002, 0.128),
    ("gaming_ul", "ul", "udp", "192.168.2.154", 6102, 0.128),
    ("video_dl", "dl", "udp", "192.168.2.157", 6005, 10.0),
    ("video_ul", "ul", "udp", "192.168.2.157", 6105, 10.0),
    ("file_upload_ul", "ul", "tcp", "192.168.2.154", 6201, 4.0),
    ("email_dl", "dl", "tcp", "192.168.2.150", 6203, 0.128),
    ("email_ul", "ul", "tcp", "192.168.2.150", 6202, 0.128),
    ("web_dl", "dl", "http", "192.168.2.150", 80, 1.0),
    ("bg_upload_ul", "ul", "udp", "192.168.2.150", 6104, 10.0),
    ("bg_download_dl", "dl", "udp", "192.168.2.154", 6004, 10.0),
]

N_PKTS = {6001: 1, 6101: 1, 6002: 1, 6102: 1, 6005: 2, 6105: 2,
          6104: 2, 6004: 2}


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


LAPTOP_IFACE = "WLAN 3"
LAPTOP_DL_PORT = 6003
LAPTOP_UL_PORT = 6103
LAPTOP_PID = os.path.join(tempfile.gettempdir(), "opencode",
                          "laptop_obss.pid")
LAPTOP_LOG = os.path.join(tempfile.gettempdir(), "opencode",
                          "laptop_obss.log")


def get_laptop_ip():
    try:
        out = subprocess.check_output(
            ["netsh", "interface", "ip", "show", "config",
             f"name={LAPTOP_IFACE}"],
            stderr=subprocess.STDOUT, timeout=10)
        text = out.decode("gbk", "replace")
        ips = re.findall(r"192\.168\.2\.\d+", text)
        if ips:
            return ips[0]
    except Exception as exc:
        print("laptop ip detect failed:", exc, flush=True)
    return "192.168.2.126"


def ensure_laptop_sta():
    try:
        out = subprocess.check_output(
            ["netsh", "wlan", "show", "interfaces"],
            stderr=subprocess.STDOUT, timeout=10).decode("gbk", "replace")
        if "OBSS-LOAD5" in out:
            return
        print("connecting WLAN 3 to OBSS-LOAD5 ...", flush=True)
        subprocess.run(["netsh", "wlan", "connect", "name=OBSS-LOAD5",
                        "ssid=OBSS-LOAD5", f"interface={LAPTOP_IFACE}"],
                       timeout=20)
        time.sleep(6)
    except Exception as exc:
        print("laptop sta check failed:", exc, flush=True)


def start_laptop_sta(ip, flow_seconds):
    os.makedirs(os.path.dirname(LAPTOP_PID), exist_ok=True)
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "laptop_obss_sta.py")
    log = open(LAPTOP_LOG, "a", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, script, "--local-ip", ip,
         "--peer", "192.168.2.1",
         "--dl-port", str(LAPTOP_DL_PORT),
         "--ul-port", str(LAPTOP_UL_PORT),
         "--rate-mbps", "0.3", "--seconds", str(flow_seconds + 60)],
        stdout=log, stderr=subprocess.STDOUT, creationflags=0)
    with open(LAPTOP_PID, "w", encoding="ascii") as fh:
        fh.write(str(proc.pid))
    print(f"laptop OBSS STA {ip} started pid={proc.pid}", flush=True)


def stop_laptop_sta():
    try:
        pid = int(open(LAPTOP_PID, encoding="ascii").read().strip())
        subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                       stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=10)
    except Exception:
        pass
    try:
        os.unlink(LAPTOP_PID)
    except Exception:
        pass


def build_dl(scale, flow_seconds=1800, laptop_ip="192.168.2.126"):
    lines = [
        "#!/bin/sh",
        "killall -9 udp_rate tcp_rate 2>/dev/null",
        "dd if=/dev/zero of=/www/web3750.bin bs=3750 count=1 2>/dev/null",
        "pgrep -f 'tcp_sink -l 6201' >/dev/null || "
        "(/tmp/tcp_sink -l 6201 >/tmp/sink6201.log 2>&1 &)",
        "pgrep -f 'tcp_sink -l 6202' >/dev/null || "
        "(/tmp/tcp_sink -l 6202 >/tmp/sink6202.log 2>&1 &)",
    ]
    for name, direction, proto, ip, port, base in CLASSES:
        if direction != "dl" or proto == "http":
            continue
        if port == LAPTOP_DL_PORT:
            ip = laptop_ip
        r = base * scale
        if proto == "udp":
            n = N_PKTS.get(port, 1)
            lines.append(
                f"setsid /tmp/udp_rate -c {ip} -p {port} -b {rate(r)} "
                f"-t {flow_seconds} -n {n} >/tmp/dl{port}.log 2>&1 &")
        else:
            lines.append(
                f"setsid /tmp/tcp_rate -c {ip} -p {port} -b {rate(r)} "
                f"-t {flow_seconds} >/tmp/dl{port}.log 2>&1 &")
    lines.append("sleep 1")
    return "\n".join(lines) + "\n"


def build_ul(scale, flow_seconds=1800):
    lines = [
        "#!/bin/sh",
        "killall -9 udp_rate tcp_rate 2>/dev/null",
        "[ -f /tmp/web_loop.pid ] && kill $(cat /tmp/web_loop.pid) "
        "2>/dev/null",
        "killall wget 2>/dev/null",
        "pgrep -f 'tcp_sink -l 6203' >/dev/null || "
        "(/tmp/tcp_sink -l 6203 >/tmp/sink6203.log 2>&1 &)",
    ]
    for name, direction, proto, ip, port, base in CLASSES:
        if direction != "ul":
            continue
        if port == LAPTOP_UL_PORT:
            continue
        r = base * scale
        if proto == "udp":
            n = N_PKTS.get(port, 1)
            lines.append(
                f"setsid /tmp/udp_rate -c 192.168.2.1 -p {port} "
                f"-b {rate(r)} -t {flow_seconds} -s {ip} -n {n} "
                f">/tmp/ul{port}.log 2>&1 &")
        else:
            lines.append(
                f"setsid /tmp/tcp_rate -c 192.168.2.1 -p {port} "
                f"-b {rate(r)} -t {flow_seconds} -s {ip} "
                f">/tmp/ul{port}.log 2>&1 &")
    lines.append("setsid /tmp/web_loop.sh >/tmp/web.log 2>&1 &")
    lines.append("echo $! > /tmp/web_loop.pid")
    lines.append("sleep 1")
    return "\n".join(lines) + "\n"


WEB_LOOP = """#!/bin/sh
while true; do
  wget -q -O /dev/null http://192.168.2.1/web3750.bin
  sleep 1
done
"""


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
           "ip route add 192.168.2.0/24 dev phy0.0-sta0 src 192.168.2.150 table 200 2>/dev/null || true; "
           "ip route add 192.168.2.0/24 dev phy0.0-sta4 src 192.168.2.154 table 204 2>/dev/null || true; "
           "ip route add 192.168.2.0/24 dev phy0.0-sta7 src 192.168.2.157 table 207 2>/dev/null || true; "
           "ip rule")
    return ow1_run(cmd)


def start(scale, flow_seconds=1800):
    laptop_ip = get_laptop_ip()
    ensure_laptop_sta()
    print("OW1 policy:\n" + ensure_ow1_policy(), flush=True)
    start_laptop_sta(laptop_ip, flow_seconds)
    upload_text(build_dl(scale, flow_seconds, laptop_ip),
                "ow4:/tmp/obss_dl.sh")
    upload_text(build_ul(scale, flow_seconds), "ow1:/tmp/obss_ul.sh")
    upload_text(WEB_LOOP, "ow1:/tmp/web_loop.sh")

    j = Jump()
    try:
        out4 = j.run("chmod +x /tmp/obss_dl.sh; sh /tmp/obss_dl.sh; "
                     "sleep 1; ps w | grep -E 'udp_rate|tcp_rate' | "
                     "grep -v grep", timeout=30)
    finally:
        j.close()
    out1 = ow1_run("chmod +x /tmp/obss_ul.sh /tmp/web_loop.sh; "
                   "sh /tmp/obss_ul.sh; sleep 1; "
                   "ps w | grep -E 'udp_rate|tcp_rate|web_loop' | "
                   "grep -v grep", timeout=30)
    print("OW4 flows:\n" + out4)
    print("OW1 flows:\n" + out1)
    print(f"scale={scale} offered={BASE_MBPS * scale:.5f} Mbps")


def stop():
    stop_laptop_sta()
    j = Jump()
    try:
        out4 = j.run("killall -9 udp_rate tcp_rate 2>/dev/null; sleep 1; "
                     "ps w | grep -E 'udp_rate|tcp_rate' | grep -v grep | "
                     "wc -l", timeout=20)
    finally:
        j.close()
    out1 = ow1_run("killall -9 udp_rate tcp_rate 2>/dev/null; "
                   "[ -f /tmp/web_loop.pid ] && kill $(cat /tmp/web_loop.pid) "
                   "2>/dev/null; killall wget 2>/dev/null; sleep 1; "
                   "ps w | grep -E 'udp_rate|tcp_rate|web_loop' | "
                   "grep -v grep | wc -l", timeout=20)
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
        cmd = (f"a=$(iw dev {iface} survey dump | grep -A6 '2462 MHz' | "
               "awk '/channel active time/{x=$4} /channel busy time/{y=$4} "
               "END{print x,y}'); sleep 3; "
               f"b=$(iw dev {iface} survey dump | grep -A6 '2462 MHz' | "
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
                     "/tmp/dl6003.log /tmp/dl6004.log /tmp/dl6203.log; do "
                     "echo -n \"$f \"; tail -1 $f 2>/dev/null; done", timeout=20)
    finally:
        j.close()
    out1 = ow1_run("for f in /tmp/ul6101.log /tmp/ul6102.log "
                   "/tmp/ul6103.log /tmp/ul6104.log /tmp/ul6201.log "
                   "/tmp/ul6202.log; do echo -n \"$f \"; tail -1 $f "
                   "2>/dev/null; done; echo -n 'web '; wc -c < "
                   "/tmp/web.log 2>/dev/null", timeout=20)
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
