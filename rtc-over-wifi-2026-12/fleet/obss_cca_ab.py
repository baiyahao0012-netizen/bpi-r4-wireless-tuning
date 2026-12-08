#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OBSS A/B calibration run (2 minutes each arm).

Main link load  : synthetic 720p25 video via /tmp/vflood on OW3
                  (25 fps x 28 frags x 1400 B = 7.84 Mbps offered).
Background load : 9-class OBSS at scale 0.03 (12 directional flows).

Metrics per arm:
  CCA busy fraction   OW2 / OW3 / OW4 survey (5180 MHz busy/active)
  background rate     OW1 STA tx bytes (UL), OW4 AP tx bytes (DL)
  main-link throughput OW3 STA tx (offered) vs OW2 station rx (delivered),
                      gateway video_frames completed
  retry ratio         OW3 station tx_retries/tx_packets (UL),
                      OW2 station tx_retries/tx_packets (DL)

usage: python3 obss_cca_ab.py {b|a} [key_path]
"""
import json
import subprocess
import sys
import time

KEY = (sys.argv[2] if len(sys.argv) > 2 else
       "/sessions/nifty-gracious-lamporte26a40/mnt/RTC_handoff_private_2026-12-07/"
       "id_ed25519_rtc_fleet")
OW1, OW2, OW3 = "192.168.240.11", "192.168.240.12", "192.168.240.13"
ORIN = "192.168.3.203"
LAPTOP_MAC = "36:19:86:e0:1e:ff"        # OW3 br-lan MAC (ack target)
GW_MAC = "4c:bb:47:4c:5f:34"            # Orin eno1
FLOW_SECONDS = 170
VIDEO_SECONDS = 120
VIDEO_FPS = 25

HERE = "/sessions/nifty-gracious-lamporte26a40/mnt/AI 辅助对话/rtc-over-wifi-2026-12/fleet"


def ssh(host, cmd, timeout=30):
    r = subprocess.run(
        ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "ConnectTimeout=8",
         "-i", KEY, f"root@{host}" if host != ORIN else f"root@{ORIN}", cmd],
        capture_output=True, text=True, timeout=timeout)
    return r.stdout


def jump():
    sys.path.insert(0, HERE)
    from ow4_jump import Jump
    return Jump(key=KEY)


def parse_survey(text, mhz=5180):
    block = []
    for chunk in text.split("Survey data from")[1:]:
        if f"{mhz} MHz" in chunk.split("\n", 2)[1]:
            block = chunk.split("\n")
            break
    d = {}
    for ln in block:
        if "channel active time:" in ln:
            d["active_ms"] = int(ln.split(":")[1].strip().split()[0])
        elif "channel busy time:" in ln:
            d["busy_ms"] = int(ln.split(":")[1].strip().split()[0])
    return d


def parse_station(text):
    d = {}
    for ln in text.splitlines():
        ln = ln.strip()
        for k in ("rx bytes", "tx bytes", "tx packets", "tx retries",
                  "tx failed"):
            if ln.startswith(k + ":"):
                d[k.replace(" ", "_")] = int(ln.split(":")[1].strip())
    return d


def sample(j):
    s = {}
    s["ow2_survey"] = parse_survey(ssh(OW2, "iw dev phy0.1-ap0 survey dump"))
    # 4addr station stats live on the AP/VLAN netdev (phy0.1-ap0.sta1)
    s["ow2_sta"] = parse_station(
        ssh(OW2, "iw dev phy0.1-ap0.sta1 station dump"))
    out = ssh(OW2, "cat /sys/class/net/phy0.1-ap0.sta1/statistics/rx_bytes "
                   "2>/dev/null || echo 0")
    s["ow2_sta1_rx"] = int(out.strip() or 0)
    s["ow3_survey"] = parse_survey(ssh(OW3, "iw dev phy0.1-sta0 survey dump"))
    s["ow3_sta"] = parse_station(ssh(OW3, "iw dev phy0.1-sta0 station dump"))
    tx = 0
    for i in range(3):
        out = ssh(OW1, f"cat /sys/class/net/phy0.1-sta{i}/statistics/tx_bytes")
        tx += int(out.strip() or 0)
    s["ow1_sta_tx_sum"] = tx
    out = j.run("cat /sys/class/net/phy0.1-ap0/statistics/tx_bytes; echo ---; "
                "iw dev phy0.1-ap0 station dump", timeout=25)
    head, _, dump = out.partition("---")
    s["ow4_ap_tx"] = int(head.strip() or 0)
    s["ow4_sta"] = parse_station(dump)
    return s


def start_obss():
    sys.path.insert(0, HERE)
    import obss_flows as O
    fs = FLOW_SECONDS
    scripts = {
        "obss_dl_sinks.sh": O.build_dl(0.03, fs, "sinks"),
        "obss_ul_sinks.sh": O.build_ul(0.03, fs, "sinks"),
        "obss_dl_flows.sh": O.build_dl(0.03, fs, "flows"),
        "obss_ul_flows.sh": O.build_ul(0.03, fs, "flows"),
        "web_loop.sh": O.web_loop(0.03),
    }
    for name, text in scripts.items():
        subprocess.run(["ssh", "-o", "StrictHostKeyChecking=no", "-i", KEY,
                        f"root@{OW1}", f"cat > /www/{name}"],
                       input=text, text=True, timeout=20)
    subprocess.run(["ssh", "-o", "StrictHostKeyChecking=no", "-i", KEY,
                    f"root@{OW1}",
                    "cd /www && cp obss_ul_sinks.sh obss_ul_flows.sh "
                    "web_loop.sh /tmp/ && chmod +x /tmp/obss_ul_sinks.sh "
                    "/tmp/obss_ul_flows.sh /tmp/web_loop.sh"],
                   check=True, timeout=20)

    # Phase 1: sinks on both ends (sim installs PacketSinks first).
    j = jump()
    try:
        j.run("cd /tmp && wget -T 8 -q -O obss_dl_sinks.sh "
              "http://192.168.2.150/obss_dl_sinks.sh && "
              "chmod +x obss_dl_sinks.sh && sh obss_dl_sinks.sh", timeout=40)
    finally:
        j.close()
    ssh(OW1, "sh /tmp/obss_ul_sinks.sh", timeout=30)
    time.sleep(2)

    # Phase 2: sources.
    j = jump()
    try:
        j.run("cd /tmp && wget -T 8 -q -O obss_dl_flows.sh "
              "http://192.168.2.150/obss_dl_flows.sh && "
              "chmod +x obss_dl_flows.sh && sh obss_dl_flows.sh", timeout=40)
    finally:
        j.close()
    ssh(OW1, "sh /tmp/obss_ul_flows.sh", timeout=30)


def stop_obss():
    ssh(OW1, "killall udp_rate tcp_rate udp_sink tcp_sink 2>/dev/null; "
             "killall wget 2>/dev/null; sleep 2; "
             "killall -9 udp_rate tcp_rate udp_sink tcp_sink 2>/dev/null; "
             "true", timeout=25)
    j = jump()
    try:
        j.run("killall udp_rate tcp_rate udp_sink tcp_sink 2>/dev/null; "
              "sleep 2; "
              "killall -9 udp_rate tcp_rate udp_sink tcp_sink 2>/dev/null",
              timeout=25)
    finally:
        j.close()


def gw_stats(test):
    out = ssh(ORIN, f"grep 'stats:' /tmp/cca_{test}_gw.log | tail -1",
              timeout=20)
    if not out.strip():
        return {}
    try:
        return json.loads(out.strip()[len("stats: "):].replace("'", '"'))
    except ValueError:
        return {}


def main():
    test = (sys.argv[1] if len(sys.argv) > 1 else "b").lower()
    obss = test == "a"
    # Sync board clocks to ORIN (the gateway host) -- video deadline uses
    # the sender t_send against the gateway wall clock, so boards must agree
    # with the gateway to well under the 100 ms DDL.
    t0_epoch = int(ssh(ORIN, "date +%s").strip())

    # one-shot NTP sync to Orin (second-truncated date -s would break the
    # 50 ms encode-time window and force arrival-based deadlines)
    for host in (OW2, OW3):
        ssh(host, "ntpd -n -q -p 192.168.240.20 >/dev/null 2>&1", timeout=30)
    skew = {}
    for name, host in (("orin", ORIN), ("ow2", OW2), ("ow3", OW3)):
        skew[name] = int(ssh(host, "date +%s").strip()) - t0_epoch
    print("clock skew vs orin(s):", skew, flush=True)

    if obss:
        start_obss()
        time.sleep(5)

    j = jump()
    try:
        s0 = sample(j)
    finally:
        j.close()

    gw = subprocess.Popen(
        ["ssh", "-o", "StrictHostKeyChecking=no", "-i", KEY, f"root@{ORIN}",
         "rm -f /tmp/cca_%s_gw.jsonl; cd /tmp/rtc_demo && timeout -s INT 150 "
         "env PYTHONPATH=/tmp/rtc_demo/pyav_pkgs:/tmp/rtc_demo python3 "
         "rtc_gateway_orin.py --iface eno1 --laptop-mac %s --model "
         "qwen2.5-vl-3b-instruct --port 9999 --ledger /tmp/cca_%s_gw.jsonl "
         "> /tmp/cca_%s_gw.log 2>&1; echo GW_DONE"
         % (test, LAPTOP_MAC, test, test)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    time.sleep(5)

    vf = subprocess.run(
        ["ssh", "-o", "StrictHostKeyChecking=no", "-i", KEY, f"root@{OW3}",
         f"/tmp/vflood br-lan {LAPTOP_MAC} {GW_MAC} {VIDEO_FPS} "
         f"{VIDEO_SECONDS} 28 1400"],
        capture_output=True, text=True, timeout=VIDEO_SECONDS + 60)
    print("vflood:", (vf.stdout or vf.stderr).strip()[:160], flush=True)
    gw.wait(timeout=90)

    j = jump()
    try:
        s1 = sample(j)
    finally:
        j.close()
    if obss:
        stop_obss()

    dur = VIDEO_SECONDS

    def rate(bits):
        return round(bits * 8 / dur / 1e6, 3)

    res = {"test": test, "obss": obss, "duration_s": dur}
    for node in ("ow2", "ow3"):
        sv0, sv1 = s0[f"{node}_survey"], s1[f"{node}_survey"]
        act = sv1["active_ms"] - sv0["active_ms"]
        busy = sv1["busy_ms"] - sv0["busy_ms"]
        res[f"cca_{node}_busy_pct"] = round(100.0 * busy / act, 2) if act else None
    st0, st1 = s0["ow3_sta"], s1["ow3_sta"]
    dpk = st1.get("tx_packets", 0) - st0.get("tx_packets", 0)
    drt = st1.get("tx_retries", 0) - st0.get("tx_retries", 0)
    res["retry_ow3_ul_pct"] = round(100.0 * drt / dpk, 2) if dpk else None
    res["main_offered_mbps"] = rate(st1.get("tx_bytes", 0) -
                                    st0.get("tx_bytes", 0))
    # 4addr station stats live on the AP/VLAN netdev, not the parent dump
    rx = {}
    for k in ("r0", "r1"):
        pass
    st0_v = s0.get("ow2_sta1_rx", 0)
    st1_v = s1.get("ow2_sta1_rx", 0)
    res["main_delivered_mbps"] = rate(st1_v - st0_v)
    st0, st1 = s0["ow2_sta"], s1["ow2_sta"]
    dpk2 = st1.get("tx_packets", 0) - st0.get("tx_packets", 0)
    drt2 = st1.get("tx_retries", 0) - st0.get("tx_retries", 0)
    dpk = st1.get("tx_packets", 0) - st0.get("tx_packets", 0)
    drt = st1.get("tx_retries", 0) - st0.get("tx_retries", 0)
    res["retry_ow2_dl_pct"] = (round(100.0 * drt2 / dpk2, 2)
                               if dpk2 else None)
    res["bg_ul_mbps"] = rate(s1["ow1_sta_tx_sum"] - s0["ow1_sta_tx_sum"])
    res["bg_dl_mbps"] = rate(s1["ow4_ap_tx"] - s0["ow4_ap_tx"])
    g = gw_stats(test)
    res["gw_video_frames"] = g.get("video_frames")
    res["gw_video_bytes"] = g.get("video_bytes")
    res["gw_video_expired"] = g.get("video_expired")
    res["gw_deadline_encode_base"] = g.get("video_deadline_encode_base")
    res["gw_deadline_arrival_base"] = g.get("video_deadline_arrival_base")
    res["video_delivery_pct"] = (round(100.0 * g["video_frames"] /
                                       (VIDEO_FPS * dur), 2)
                                 if g.get("video_frames") is not None else None)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    with open(f"/tmp/cca_ab_{test}.json", "w") as fh:
        json.dump(res, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
