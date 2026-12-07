#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L2 ping client for the terminal side (Windows / laptop, Npcap + Scapy).

Sends custom EtherType 0x88B5 frames to the Orin and measures RTT of 0x88B6
replies. No IP/UDP/TCP is used for the probe itself.

    python l2ping_win.py --dst-ip 192.168.240.20 --count 200 --interval 0.05

If ARP cannot resolve the destination, pass --dst-mac explicitly.
"""

import argparse
import statistics
import struct
import sys
import threading
import time

try:
    from scapy.all import AsyncSniffer, Ether, Raw, getmacbyip, sendp
    from scapy.arch.windows import get_windows_if_list
except Exception as exc:  # pragma: no cover
    print(f"Scapy/Npcap is required: {exc}", file=sys.stderr)
    raise SystemExit(2)

MAGIC = b"RTCP"
VER = 1
TYPE_REQ = 1
TYPE_REP = 2
ETH_REQ = 0x88B5
ETH_REP = 0x88B6
HDR = struct.Struct("!4sBBIQ")  # magic, ver, type, seq, t_send_ns


def norm_mac(mac):
    return (mac or "").strip().lower().replace("-", ":")


def pick_iface(wanted, wanted_mac, wanted_ip):
    wins = get_windows_if_list()
    for w in wins:
        if not w.get("guid"):
            continue
        w["_npf"] = r"\Device\NPF_" + w["guid"]
    if wanted:
        needle = wanted.lower()
        for w in wins:
            hay = " ".join(str(w.get(k, "")) for k in ("name", "description", "guid", "_npf")).lower()
            if needle in hay:
                return w
        raise SystemExit(f"no interface matching --iface {wanted!r}")
    if wanted_mac:
        for w in wins:
            if norm_mac(w.get("mac")) == norm_mac(wanted_mac):
                return w
        raise SystemExit(f"no interface with MAC {wanted_mac}")
    if wanted_ip:
        for w in wins:
            if wanted_ip in (w.get("ips") or []):
                return w
    # Prefer the Realtek/Intel wired NIC used by the testbed.
    for w in wins:
        desc = (w.get("description") or "").lower()
        if "realtek pcie gbe" in desc or "intel(r) ethernet" in desc or "i225" in desc or "i226" in desc:
            return w
    for w in wins:
        desc = (w.get("description") or "").lower()
        if "wi-fi" in desc or "wireless" in desc or "vmware" in desc or "virtual" in desc:
            continue
        if w.get("mac"):
            return w
    raise SystemExit("no usable Ethernet interface; pass --iface or --src-mac")


def pct(values, p):
    if not values:
        return float("nan")
    vals = sorted(values)
    k = max(0, min(len(vals) - 1, int(round((len(vals) - 1) * p))))
    return vals[k]


def main():
    ap = argparse.ArgumentParser(description="L2 0x88B5/0x88B6 RTT probe")
    ap.add_argument("--iface", default="", help="interface name/description substring")
    ap.add_argument("--src-mac", default="", help="source MAC (default: adapter MAC)")
    ap.add_argument("--dst-mac", default="", help="destination MAC (default: ARP for --dst-ip)")
    ap.add_argument("--dst-ip", default="192.168.240.20")
    ap.add_argument("--count", type=int, default=200)
    ap.add_argument("--interval", type=float, default=0.05, help="seconds between sends")
    ap.add_argument("--payload", type=int, default=1200, help="payload bytes")
    ap.add_argument("--timeout", type=float, default=3.0, help="wait for late replies")
    ap.add_argument("--quiet", action="store_true", help="summary only")
    args = ap.parse_args()

    from scapy.config import conf
    if not getattr(conf, "use_pcap", False):
        print("Npcap not detected by Scapy. Install Npcap (WinPcap API compatible mode).", file=sys.stderr)
        return 3

    w = pick_iface(args.iface, args.src_mac, "192.168.240.10")
    iface = w["_npf"]
    src_mac = norm_mac(args.src_mac or w.get("mac"))
    if not src_mac:
        raise SystemExit("cannot determine source MAC; pass --src-mac")
    dst_mac = norm_mac(args.dst_mac)
    if not dst_mac:
        dst_mac = norm_mac(getmacbyip(args.dst_ip))
    if not dst_mac:
        raise SystemExit(
            f"cannot resolve {args.dst_ip}; ping it first or pass --dst-mac\n"
            f"  ping {args.dst_ip}\n"
            f"  arp -a | findstr {args.dst_ip}"
        )

    print(f"[l2ping] iface={w.get('name')} ({iface})")
    print(f"[l2ping] src={src_mac} dst={dst_mac} dst_ip={args.dst_ip}")
    print(f"[l2ping] count={args.count} interval={args.interval}s payload={args.payload}B")

    payload = b"\xA5" * max(0, args.payload)
    sent = {}
    lock = threading.Lock()
    rtts = []
    rx_count = 0

    def on_pkt(pkt):
        nonlocal rx_count
        try:
            raw = bytes(pkt)
            if len(raw) < 14 + HDR.size:
                return
            if struct.unpack("!H", raw[12:14])[0] != ETH_REP:
                return
            magic, ver, typ, seq, ts = HDR.unpack(raw[14:14 + HDR.size])
            if magic != MAGIC or ver != VER or typ != TYPE_REP:
                return
            now = time.perf_counter_ns()
            with lock:
                t0 = sent.pop(seq, None)
            if t0 is None:
                return
            rtt = (now - t0) / 1e6
            rtts.append(rtt)
            rx_count += 1
            if not args.quiet:
                print(f"rx seq={seq:5d} rtt={rtt:8.3f} ms")
        except Exception:
            return

    sniffer = AsyncSniffer(iface=iface, filter="ether proto 0x88b6", prn=on_pkt, store=False)
    sniffer.start()
    time.sleep(0.2)

    try:
        for seq in range(args.count):
            hdr = HDR.pack(MAGIC, VER, TYPE_REQ, seq, time.perf_counter_ns())
            frame = Ether(dst=dst_mac, src=src_mac, type=ETH_REQ) / Raw(hdr + payload)
            t0 = time.perf_counter_ns()
            with lock:
                sent[seq] = t0
            sendp(frame, iface=iface, verbose=False)
            if not args.quiet:
                print(f"tx seq={seq:5d} len={len(hdr) + len(payload) + 14}")
            deadline = time.perf_counter() + max(0.0, args.interval)
            while time.perf_counter() < deadline:
                time.sleep(0.001)
        # Wait for late replies.
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            with lock:
                pending = len(sent)
            if pending == 0:
                break
            time.sleep(0.05)
    except KeyboardInterrupt:
        print("\n[l2ping] interrupted")
    finally:
        try:
            sniffer.stop()
        except Exception:
            pass

    total = args.count
    lost = total - rx_count
    print("")
    if total:
        print(f"[l2ping] tx={total} rx={rx_count} lost={lost} loss={100.0 * lost / total:.1f}%")
    else:
        print("[l2ping] no frames sent (--count 0)")
    if rtts:
        print(
            "[l2ping] rtt ms: min=%.3f p50=%.3f p95=%.3f p99=%.3f max=%.3f mean=%.3f"
            % (
                min(rtts),
                pct(rtts, 0.50),
                pct(rtts, 0.95),
                pct(rtts, 0.99),
                max(rtts),
                statistics.fmean(rtts),
            )
        )
    else:
        print("[l2ping] no replies. Check: WDS on both ends, bridge membership, dst MAC, firewall.")
    return 0 if lost == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
