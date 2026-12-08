#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统计两个"架构盲区"（只统计，不参与可靠性决策）：

  * downlink: 网关看到 AP MAC acked=1（送达 OW3）的答案块中，
    客户端从未收到的数量 —— "MAC 说送达但端到端没到"。
  * uplink:   客户端发出过的问题 qid 中，网关 ledger 没有收到记录的数量。

用法:
    python3 blind_metrics.py <client.json> <gateway_ledger.jsonl>
"""
import json
import sys
from collections import defaultdict


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    client = json.load(open(sys.argv[1], encoding="utf-8"))
    sends = {}          # (qid, seq) -> mac_acked
    questions_rx = set()
    for line in open(sys.argv[2], encoding="utf-8"):
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("event") == "ap_mac" and ev.get("acked"):
            sends[(ev["qid"], ev["seq"])] = True
        elif ev.get("event") == "question":
            questions_rx.add(ev["qid"])

    rx = set()
    for qid, seqs in client.get("stats", {}).get("answers_rx", []):
        for s in seqs:
            rx.add((qid, s))

    mac_acked = set(sends)
    down_missing = sorted(mac_acked - rx)
    down_extra = sorted(rx - mac_acked)

    qinfo = client.get("stats", {}).get("questions_sent_qids")
    if qinfo is None:
        qinfo = []  # 旧客户端没有该字段时仅输出网关侧
    up_missing = sorted(set(qinfo) - questions_rx)

    out = {
        "downlink_mac_acked_chunks": len(mac_acked),
        "downlink_rx_chunks": len(rx),
        "blind_downlink_mac_acked_not_recv": len(down_missing),
        "blind_downlink_examples": down_missing[:10],
        "downlink_rx_without_mac_ack": len(down_extra),
        "uplink_questions_sent": len(qinfo),
        "uplink_questions_recv": len(questions_rx),
        "blind_uplink_sent_not_recv": len(up_missing),
        "blind_uplink_examples": up_missing[:10],
    }
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
