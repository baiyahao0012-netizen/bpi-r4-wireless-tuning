#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Preflight check for the RTC-over-Wi-Fi experiment scenario.

Run this before every measurement. It verifies:
  1. vLLM is bound to localhost only, and Wi-Fi :8000 is blocked.
  2. OW1/OW3 bridge guard exists (only RTC EtherTypes between the endpoints).
  3. OW2 is untouched (official mac80211.ko, no guard).
  4. OW1/OW3 clocks are within 2 s of Orin.
  5. L2 RTC frames pass end-to-end; IP between the endpoints is blocked.

Exit code 0 = all required checks passed; 1 = at least one failed.
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

import paramiko

# --- topology / identities -------------------------------------------------
KEY = os.path.expanduser("~/.ssh/id_ed25519_rtc_fleet")
OW1 = "192.168.240.11"
OW2 = "192.168.240.12"
OW3 = "192.168.240.13"
ORIN_WIFI = "192.168.3.203"
ORIN_ETH = "192.168.240.20"
LAPTOP_ETH = "192.168.240.10"

ORIN_MAC = "4c:bb:47:4c:5f:34"
LAPTOP_MAC = "40:c2:ba:52:70:95"
OW2_MAC80211_MD5 = "d562be21358f4332600cae4164ee1bdd"
OW2_MERGED_MD5 = "f452c68ca1085362cf3b8b1dacc8b9f3"

ROOT = Path(__file__).resolve().parent.parent
L2PING = ROOT / "probe" / "l2ping_win.py"


def ssh(ip, timeout=12):
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(
        ip,
        username="root",
        key_filename=KEY,
        timeout=timeout,
        banner_timeout=timeout,
        auth_timeout=timeout,
        allow_agent=False,
        look_for_keys=False,
    )
    return c


def run(c, cmd, timeout=15):
    i, o, e = c.exec_command(cmd, timeout=timeout)
    out = o.read().decode("utf-8", "replace")
    err = e.read().decode("utf-8", "replace")
    return out + err


def local(cmd, timeout=30):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


class Report:
    def __init__(self):
        self.rows = []

    def add(self, name, ok, detail=""):
        self.rows.append((name, ok, detail))
        mark = "PASS" if ok is True else ("SKIP" if ok is None else "FAIL")
        print(f"[{mark}] {name}: {detail}")

    def failed(self):
        return [r for r in self.rows if r[1] is False]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-l2", action="store_true", help="skip Scapy/Npcap L2 ping")
    ap.add_argument("--l2-count", type=int, default=10)
    ap.add_argument("--allow-ow2-merged", action="store_true",
                    help="accept the OW3 merged mac80211.ko on OW2 "
                         "(AP feedback deployment)")
    ap.add_argument("--allow-5g-bridge", action="store_true",
                    help="allow OW2 phy0.1-sta0 to stay in br-lan "
                         "(expects STP or another loop guard)")
    args = ap.parse_args()

    rep = Report()
    epochs = {}

    # --- Orin -----------------------------------------------------------------
    try:
        orin = ssh(ORIN_WIFI)
        listen = run(orin, "ss -lntp 2>/dev/null | grep ':8000' || true")
        rep.add(
            "Orin vLLM binds 127.0.0.1 only",
            "127.0.0.1:8000" in listen and "0.0.0.0:8000" not in listen,
            listen.strip().replace("\n", " | ")[:160],
        )
        fw = run(orin, "iptables -S INPUT 2>/dev/null | grep -- '--dport 8000' || true")
        rep.add("Orin Wi-Fi :8000 blocked", "DROP" in fw and "wlP1p1s0" in fw, fw.strip()[:160])
        svc = run(orin, "systemctl is-active rtc-vllm-guard 2>/dev/null || true").strip()
        rep.add("Orin guard service active", svc == "active", svc)
        chrony = run(orin, "systemctl is-active chrony 2>/dev/null || systemctl is-active chronyd 2>/dev/null || true").strip()
        rep.add("Orin chrony active", chrony == "active", chrony)
        epochs["orin"] = int(run(orin, "date +%s").strip() or 0)
    except Exception as exc:
        rep.add("Orin SSH", False, str(exc)[:160])

    # --- OW1 / OW3 ------------------------------------------------------------
    for name, ip in (("OW1", OW1), ("OW3", OW3)):
        try:
            c = ssh(ip)
            rules = run(c, "nft list table bridge rtc_guard 2>/dev/null || true")
            rep.add(
                f"{name} bridge guard (2 drop rules)",
                rules.count("drop") == 2 and "0x88b5" in rules and "0x88b8" in rules,
                f"drop={rules.count('drop')}",
            )
            rc_has = run(c, "grep -q rtc_guard /etc/rc.local && echo yes || echo no").strip() == "yes"
            file_has = "rtc_guard" in run(c, "ls /etc/rtc_guard.nft 2>/dev/null || true")
            rep.add(f"{name} guard persisted", rc_has and file_has, "/etc/rtc_guard.nft + rc.local")
            epochs[name.lower()] = int(run(c, "date +%s").strip() or 0)
            c.close()
        except Exception as exc:
            rep.add(f"{name} SSH", False, str(exc)[:160])

    # --- OW2 role / link / loop guard ----------------------------------------
    try:
        c = ssh(OW2)
        md5 = run(c, f"md5sum /lib/modules/6.6.73/mac80211.ko 2>/dev/null | awk '{{print $1}}'").strip()
        if md5 == OW2_MAC80211_MD5:
            rep.add("OW2 official mac80211.ko", True, md5)
        elif md5 == OW2_MERGED_MD5 and args.allow_ow2_merged:
            rep.add("OW2 merged mac80211.ko (allowed)", True, md5)
        else:
            rep.add("OW2 mac80211.ko", False,
                    f"md5={md5} (use --allow-ow2-merged if intended)")
        if args.allow_ow2_merged:
            tp = run(c, "ls /sys/kernel/debug/tracing/events/mac80211/ "
                        "2>/dev/null | grep -c wifi_dscp || true").strip()
            rep.add("OW2 wifi_dscp present", tp not in ("", "0"),
                    f"count={tp}")
        tables = run(c, "nft list tables 2>/dev/null | grep -c rtc_guard || true").strip()
        rep.add("OW2 has no guard table", tables == "0", f"rtc_guard tables={tables}")
        bridge = run(c, "brctl show br-lan 2>/dev/null")
        bridged_5g = "phy0.1-sta0" in bridge
        rep.add("OW2 5G STA not bridged (no L2 loop)",
                (not bridged_5g) or args.allow_5g_bridge,
                "bridged" if bridged_5g else "unbridged")
        carrier = run(c, "cat /sys/class/net/lan2/carrier 2>/dev/null").strip()
        rep.add("OW2 lan2 carrier", carrier == "1", f"carrier={carrier}")
        epochs["ow2"] = int(run(c, "date +%s").strip() or 0)
        c.close()
    except Exception as exc:
        rep.add("OW2 SSH", False, str(exc)[:160])

    # --- wired path OW2 <-> OW1 <-> Orin -------------------------------------
    try:
        c = ssh(OW1)
        for nic in ("lan2", "lan3"):
            carrier = run(c, f"cat /sys/class/net/{nic}/carrier 2>/dev/null").strip()
            speed = run(c, f"cat /sys/class/net/{nic}/speed 2>/dev/null").strip()
            rep.add(f"OW1 {nic} link", carrier == "1" and speed == "1000",
                    f"carrier={carrier} speed={speed}")
        c.close()
    except Exception as exc:
        rep.add("OW1 wired-link SSH", False, str(exc)[:160])

    try:
        c = ssh(ORIN_WIFI)
        eth = run(c, "ethtool eno1 2>/dev/null | egrep 'Speed|Link detected'").strip()
        rep.add("Orin eno1 1GbE link",
                "1000Mb/s" in eth and "Link detected: yes" in eth,
                eth.replace("\n", " | ")[:120])
        ping = run(c, "ping -c 100 -i 0.01 -W 1 192.168.240.12 "
                      "2>/dev/null | tail -2", timeout=25)
        m = re.search(r"rtt min/avg/max/mdev = ([\d.]+)/([\d.]+)/", ping)
        avg = float(m.group(2)) if m else 999.0
        ok = ("0% packet loss" in ping) and avg < 5.0
        rep.add("Orin -> OW2 wired ping", ok, f"avg={avg:.3f}ms")
        c.close()
    except Exception as exc:
        rep.add("Orin wired-link SSH", False, str(exc)[:160])

    # --- clock skew -----------------------------------------------------------
    if "orin" in epochs:
        for name in ("ow1", "ow3", "ow2"):
            if name in epochs and epochs["orin"]:
                skew = abs(epochs["orin"] - epochs[name])
                rep.add(f"{name.upper()} clock skew <= 2s", skew <= 2, f"{skew}s")

    # --- vLLM not reachable over Wi-Fi ---------------------------------------
    r = local(["curl.exe", "-sS", "-m", "4", "-o", "NUL", "-w", "%{http_code}", f"http://{ORIN_WIFI}:8000/v1/models"], timeout=10)
    rep.add("vLLM unreachable over Wi-Fi", r.returncode != 0, f"http={r.stdout.strip()} rc={r.returncode}")

    # --- IP between endpoints blocked ---------------------------------------
    r = local(["ping", "-n", "2", "-w", "500", ORIN_ETH], timeout=10)
    rep.add("Laptop -> Orin IP blocked", r.returncode != 0, f"rc={r.returncode}")

    try:
        c = ssh(ORIN_WIFI)
        p = run(c, f"ping -c 2 -W 1 {LAPTOP_ETH} >/dev/null 2>&1; echo $?", timeout=10).strip()
        rep.add("Orin -> Laptop IP blocked", p == "1", f"ping_rc={p}")
        c.close()
    except Exception as exc:
        rep.add("Orin -> Laptop IP check", False, str(exc)[:160])

    # --- L2 RTC path ----------------------------------------------------------
    if args.skip_l2:
        rep.add("L2 RTC probe", None, "skipped")
    elif not L2PING.exists():
        rep.add("L2 RTC probe", None, f"missing {L2PING}")
    else:
        r = local(
            [
                sys.executable,
                str(L2PING),
                "--dst-mac",
                ORIN_MAC,
                "--count",
                str(args.l2_count),
                "--interval",
                "0.05",
                "--quiet",
            ],
            timeout=60,
        )
        out = (r.stdout or "") + (r.stderr or "")
        m_loss = re.search(r"loss=([\d.]+)%", out)
        m_p50 = re.search(r"p50=([\d.]+)", out)
        loss = float(m_loss.group(1)) if m_loss else 100.0
        p50 = m_p50.group(1) if m_p50 else "?"
        rep.add("L2 RTC probe 0% loss", r.returncode == 0 and loss == 0.0, f"loss={loss}% p50={p50}ms")

    print("\n===== SUMMARY =====")
    bad = rep.failed()
    if bad:
        print(f"{len(bad)} check(s) FAILED:")
        for name, _, detail in bad:
            print(f"  - {name}: {detail}")
        return 1
    print("all required checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
