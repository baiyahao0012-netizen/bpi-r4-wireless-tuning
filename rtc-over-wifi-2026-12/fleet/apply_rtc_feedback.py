#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Apply the RTC feedback extension on top of the prepared mac80211 source.

Usage:
    python3 apply_rtc_feedback.py <backports-6.12.6-root>

The root must contain net/mac80211/{ieee80211_i.h,trace.h,tx.c,rx.c,status.c}
after the 354 DSCP patch has been applied.

Changes:
  * recognise raw EtherTypes 0x88B5/0x88B6/0x88B7/0x88B8
  * parse the 32-bit RTC tag at payload offset 6
  * tracepoint fields: tag, dropped, ts_real
  * ENQ/DEQ/RX carry the tag; ACK carries dropped + retry, correlated by skb
"""

import re
import shutil
import sys
from pathlib import Path


def tabs(text):
    out = []
    for line in text.splitlines():
        n = len(line) - len(line.lstrip(" "))
        out.append("\t" * (n // 4) + line[n:])
    return "\n".join(out)


def ind1(text):
    """Indent every non-empty line by one level (function body)."""
    return "\n".join(("\t" + line) if line.strip() else line
                     for line in text.splitlines())


HELPERS = tabs(r'''
/*
 * RTC-over-MAC support for the wifi_dscp tracepoint.
 *
 * Raw EtherType frames carry a 32-bit tag at payload offset 6
 * (magic[4] + ver[1] + type[1]); the tag lets userspace correlate the
 * ENQ/DEQ/ACK/RX stages without an IP header.
 */
#define IEEE80211_RTC_ETH_VIDEO 0x88b5
#define IEEE80211_RTC_ETH_QA    0x88b6
#define IEEE80211_RTC_ETH_CTRL  0x88b7
#define IEEE80211_RTC_ETH_ACK   0x88b8

static inline bool ieee80211_rtc_eth(__be16 proto)
{
    switch (ntohs(proto)) {
    case IEEE80211_RTC_ETH_VIDEO:
    case IEEE80211_RTC_ETH_QA:
    case IEEE80211_RTC_ETH_CTRL:
    case IEEE80211_RTC_ETH_ACK:
        return true;
    default:
        return false;
    }
}

static inline u8 ieee80211_rtc_class(__be16 proto)
{
    switch (ntohs(proto)) {
    case IEEE80211_RTC_ETH_VIDEO:
        return 0x88;
    case IEEE80211_RTC_ETH_QA:
        return 0xa0;
    case IEEE80211_RTC_ETH_CTRL:
        return 0xb7;
    case IEEE80211_RTC_ETH_ACK:
        return 0xb8;
    default:
        return 0;
    }
}

static inline int ieee80211_rtc_tag_eth(struct sk_buff *skb,
                                        __be16 *proto_out, u32 *tag)
{
    struct ethhdr eth;
    struct vlan_hdr vh;
    __be32 raw;
    __be16 proto;
    unsigned int off = ETH_HLEN;

    if (skb_copy_bits(skb, 0, &eth, sizeof(eth)))
        return -1;

    proto = eth.h_proto;
    if (proto == htons(ETH_P_8021Q) || proto == htons(ETH_P_8021AD)) {
        if (skb_copy_bits(skb, ETH_HLEN, &vh, sizeof(vh)))
            return -1;
        proto = vh.h_vlan_encapsulated_proto;
        off += sizeof(vh);
    }

    if (!ieee80211_rtc_eth(proto))
        return -1;
    if (skb_copy_bits(skb, off + 6, &raw, sizeof(raw)))
        return -1;

    *proto_out = proto;
    *tag = ntohl(raw);
    return 0;
}

static inline int ieee80211_rtc_tag_80211(struct sk_buff *skb,
                                          __be16 *proto_out, u32 *tag)
{
    static const u8 rfc1042[6] = { 0xaa, 0xaa, 0x03, 0x00, 0x00, 0x00 };
    struct {
        u8 llc[6];
        __be16 proto;
    } __packed snap;
    __be32 raw;
    __le16 fc;
    unsigned int hdrlen;

    if (skb_copy_bits(skb, 0, &fc, sizeof(fc)))
        return -1;
    if (!ieee80211_is_data(fc))
        return -1;

    hdrlen = ieee80211_hdrlen(fc);
    if (skb_copy_bits(skb, hdrlen, &snap, sizeof(snap)))
        return -1;
    if (memcmp(snap.llc, rfc1042, sizeof(rfc1042)) ||
        !ieee80211_rtc_eth(snap.proto))
        return -1;
    if (skb_copy_bits(skb, hdrlen + sizeof(snap) + 6, &raw, sizeof(raw)))
        return -1;

    *proto_out = snap.proto;
    *tag = ntohl(raw);
    return 0;
}

static inline int ieee80211_rtc_parse(struct sk_buff *skb, bool hw_80211_encap,
                                      u8 *class, u32 *tag)
{
    __be16 proto;
    int ret = hw_80211_encap ?
        ieee80211_rtc_tag_eth(skb, &proto, tag) :
        ieee80211_rtc_tag_80211(skb, &proto, tag);

    if (ret)
        return ret;
    *class = ieee80211_rtc_class(proto);
    return 0;
}
''')

TRACE_EVENT = tabs(r'''
TRACE_EVENT(wifi_dscp,
    TP_PROTO(u8 dir, u8 stage, u8 dscp, u16 len,
         const void *skb, u64 ts, u8 acked, u8 retry,
         u32 tag, u8 dropped, u64 ts_real, u8 ampdu, u8 amsdu),

    TP_ARGS(dir, stage, dscp, len, skb, ts, acked, retry,
        tag, dropped, ts_real, ampdu, amsdu),

    TP_STRUCT__entry(
        __field(u8, dir)
        __field(u8, stage)
        __field(u8, dscp)
        __field(u16, len)
        __field(const void *, skb)
        __field(u64, ts)
        __field(u8, acked)
        __field(u8, retry)
        __field(u32, tag)
        __field(u8, dropped)
        __field(u64, ts_real)
        __field(u8, ampdu)
        __field(u8, amsdu)
    ),

    TP_fast_assign(
        __entry->dir = dir;
        __entry->stage = stage;
        __entry->dscp = dscp;
        __entry->len = len;
        __entry->skb = skb;
        __entry->ts = ts;
        __entry->acked = acked;
        __entry->retry = retry;
        __entry->tag = tag;
        __entry->dropped = dropped;
        __entry->ts_real = ts_real;
        __entry->ampdu = ampdu;
        __entry->amsdu = amsdu;
    ),

    TP_printk("dir=%u stage=%u dscp=0x%02x len=%u skb=%p ts=%llu acked=%u retry=%u tag=%u dropped=%u ts_real=%llu ampdu=%u amsdu=%u",
          __entry->dir, __entry->stage, __entry->dscp, __entry->len,
          __entry->skb, __entry->ts, __entry->acked, __entry->retry,
          __entry->tag, __entry->dropped, __entry->ts_real,
          __entry->ampdu, __entry->amsdu)
);
''')

ENQ = tabs(r'''
if (trace_wifi_dscp_enabled()) {
    bool hw = !!(IEEE80211_SKB_CB(skb)->flags &
             IEEE80211_TX_CTL_HW_80211_ENCAP);
    u32 tag = 0;
    u8 rtc_class;
    int dscp = -1;

    if (!ieee80211_rtc_parse(skb, hw, &rtc_class, &tag))
        dscp = rtc_class;
    else
        dscp = hw ? ieee80211_wifi_dscp_eth(skb) :
                ieee80211_wifi_dscp_80211(skb);

    if (dscp >= 0) {
        IEEE80211_SKB_CB(skb)->flags |=
            IEEE80211_TX_CTL_REQ_TX_STATUS;
        trace_wifi_dscp(WIFI_DSCP_DIR_TX, WIFI_DSCP_ENQ, dscp,
                skb->len, skb, ktime_get_ns(), 0, 0,
                tag, 0, ktime_get_real_ns(),
                !!(IEEE80211_SKB_CB(skb)->flags &
                   IEEE80211_TX_CTL_AMPDU),
                !!(IEEE80211_SKB_CB(skb)->control.flags &
                   IEEE80211_TX_CTRL_AMSDU));
    }
}
''')

DEQ = tabs(r'''
if (trace_wifi_dscp_enabled()) {
    bool hw = !!(IEEE80211_SKB_CB(skb)->flags &
             IEEE80211_TX_CTL_HW_80211_ENCAP);
    u32 tag = 0;
    u8 rtc_class;
    int dscp = -1;

    if (!ieee80211_rtc_parse(skb, hw, &rtc_class, &tag))
        dscp = rtc_class;
    else
        dscp = hw ? ieee80211_wifi_dscp_eth(skb) :
                ieee80211_wifi_dscp_80211(skb);

    if (dscp >= 0)
        trace_wifi_dscp(WIFI_DSCP_DIR_TX, WIFI_DSCP_DEQ, dscp,
                skb->len, skb, ktime_get_ns(), 0, 0,
                tag, 0, ktime_get_real_ns(),
                !!(IEEE80211_SKB_CB(skb)->flags &
                   IEEE80211_TX_CTL_AMPDU),
                !!(IEEE80211_SKB_CB(skb)->control.flags &
                   IEEE80211_TX_CTRL_AMSDU));
}
''')

RX1 = tabs(r'''
/* RX stage: only packets/bytes are accounted, no latency. */
if (trace_wifi_dscp_enabled()) {
    __be16 proto;
    u32 tag = 0;
    u8 dscp = 0;

    if (!ieee80211_rtc_tag_eth(rx->skb, &proto, &tag)) {
        dscp = ieee80211_rtc_class(proto);
    } else {
        int v = ieee80211_wifi_dscp_eth(rx->skb);

        if (v >= 0)
            dscp = v;
    }

    if (dscp)
        trace_wifi_dscp(WIFI_DSCP_DIR_RX, WIFI_DSCP_RX, dscp,
                rx->skb->len, rx->skb,
                ktime_get_ns(), 0, 0,
                tag, 0, ktime_get_real_ns(), 0, 0);
}
''')

RX2 = tabs(r'''
/* RX stage: only packets/bytes are accounted, no latency. */
if (trace_wifi_dscp_enabled()) {
    __be16 proto;
    u32 tag = 0;
    u8 dscp = 0;

    if (!ieee80211_rtc_tag_eth(skb, &proto, &tag)) {
        dscp = ieee80211_rtc_class(proto);
    } else {
        int v = ieee80211_wifi_dscp_eth(skb);

        if (v >= 0)
            dscp = v;
    }

    if (dscp)
        trace_wifi_dscp(WIFI_DSCP_DIR_RX, WIFI_DSCP_RX, dscp,
                skb->len, skb, ktime_get_ns(), 0, 0,
                tag, 0, ktime_get_real_ns(), 0, 0);
}
''')

ACK = tabs(r'''
if (trace_wifi_dscp_enabled() && skb->len >= sizeof(__le16) &&
    (info->flags & IEEE80211_TX_CTL_REQ_TX_STATUS) &&
    ((info->flags & IEEE80211_TX_CTL_HW_80211_ENCAP) ||
     ieee80211_is_data(hdr->frame_control)))
    trace_wifi_dscp(WIFI_DSCP_DIR_TX, WIFI_DSCP_ACK, 0, skb->len,
            skb, ktime_get_ns(), acked,
            (u8)min_t(int, retry_count, U8_MAX), 0,
            dropped ? 1 : 0, ktime_get_real_ns(),
            !!(info->flags & IEEE80211_TX_CTL_AMPDU),
            !!(info->control.flags & IEEE80211_TX_CTRL_AMSDU));
''')

FILES = ["ieee80211_i.h", "trace.h", "tx.c", "rx.c", "status.c"]


def main():
    if len(sys.argv) != 2:
        print("usage: apply_rtc_feedback.py <backports-root>")
        return 2
    root = Path(sys.argv[1]) / "net" / "mac80211"
    for f in FILES:
        src = root / f
        if not src.exists():
            print(f"missing {src}")
            return 2
        bak = src.with_suffix(src.suffix + ".rtc_bak")
        if not bak.exists():
            shutil.copy2(src, bak)

    def replace_block(fname, start_marker, end_marker, new_text, label,
                      search_from=0):
        """Replace [start_marker .. end_marker) with new_text.

        The match must stay local (MAX_BLOCK bytes); this prevents a lazy
        wildcard from swallowing whole functions (see 2026-12-08 fix).
        Returns the end offset of the inserted text, or None on failure.
        """
        MAX_BLOCK = 4000
        p = root / fname
        text = p.read_text()
        try:
            idx = text.index(start_marker, search_from)
        except ValueError:
            print(f"FAIL {label}: start marker not found")
            return None
        try:
            e = text.index(end_marker, idx + len(start_marker))
        except ValueError:
            print(f"FAIL {label}: end marker not found")
            return None
        if e - idx > MAX_BLOCK:
            print(f"FAIL {label}: block too large ({e - idx} bytes), refusing")
            return None
        out = text[:idx] + new_text + text[e:]
        p.write_text(out)
        print(f"OK {label}")
        return idx + len(new_text)

    # 1) helpers in ieee80211_i.h (plain marker insert, no removal needed)
    p = root / "ieee80211_i.h"
    text = p.read_text()
    if "IEEE80211_RTC_ETH_VIDEO" not in text:
        marker = "enum ieee80211_status_data {"
        idx = text.index(marker)
        p.write_text(text[:idx] + HELPERS + "\n\n" + text[idx:])
        print("OK i.h helpers")
    else:
        print("skip i.h helpers (already present)")

    # 2) trace event (replace the plain EVENT from patch 354 if present,
    #    otherwise keep an already-extended one)
    p = root / "trace.h"
    text = p.read_text()
    m = re.search(r"TRACE_EVENT\(wifi_dscp,.*?\n\);\n", text, flags=re.S)
    if not m:
        print("FAIL trace event: TRACE_EVENT(wifi_dscp) not found")
        return 1
    if "ts_real" not in m.group(0):
        text = text[:m.start()] + TRACE_EVENT + "\n" + text[m.end():]
        p.write_text(text)
        print("OK trace event")
    else:
        print("skip trace event (already extended)")

    # 3) ENQ and 4) DEQ in tx.c
    follow = replace_block(
        "tx.c",
        "\tif (trace_wifi_dscp_enabled()) {\n",
        "\n\n\tspin_lock_bh(&fq->lock);",
        ind1(ENQ), "tx ENQ")
    if follow is None:
        return 1
    if replace_block(
        "tx.c",
        "\tif (trace_wifi_dscp_enabled()) {\n",
        "\n\n\thdr = (struct ieee80211_hdr *)skb->data;",
        ind1(DEQ), "tx DEQ", search_from=follow) is None:
        return 1

    # 5) RX data and 6) RX 8023 in rx.c
    follow = replace_block(
        "rx.c",
        "\t/* RX stage: only packets/bytes are accounted, no latency. */\n"
        "\tif (trace_wifi_dscp_enabled()) {",
        "\n\n\tres = ieee80211_rx_mesh_data",
        ind1(RX1), "rx data")
    if follow is None:
        return 1
    if replace_block(
        "rx.c",
        "\t/* RX stage: only packets/bytes are accounted, no latency. */\n"
        "\tif (trace_wifi_dscp_enabled()) {",
        "\n\n\tif (fast_rx->internal_forward)",
        ind1(RX2), "rx 8023", search_from=follow) is None:
        return 1

    # 7) ACK in status.c
    if replace_block(
        "status.c",
        "\tif (trace_wifi_dscp_enabled() && skb->len >= sizeof(__le16) &&",
        "\n\n\tif (tx_time_est) {",
        ind1(ACK), "status ACK") is None:
        return 1

    print("all edits applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
