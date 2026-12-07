#!/bin/sh
# OW3 egress EDCA mapping for RTC-over-MAC frames.
#
# Only the OW3 STA egress is touched.  OW2 (the AP) is not modified and does
# not run any queue/scheduler change; this script just marks the skb priority
# before mac80211 selects the 802.11 TID/AC.
#
# Usage:
#   ow3_edca.sh apply <wired-iface> [video_tid] [q_tid] [ctrl_tid]
#   ow3_edca.sh clear <wired-iface>
#   ow3_edca.sh show  <wired-iface>
#
# Defaults: video=5 (VI), question=4 (VI), control/ACK=6 (VO).
# The wired interface is the one facing the laptop; frames arrive there and
# are bridged/forwarded to the 2.4G STA interface.
set -eu

ACTION=${1:-}
IFACE=${2:-}
VIDEO_TID=${3:-5}
Q_TID=${4:-4}
CTRL_TID=${5:-6}

usage() {
    echo "usage: $0 apply|clear|show <wired-iface> [video_tid] [q_tid] [ctrl_tid]" >&2
    exit 2
}

[ -n "$ACTION" ] && [ -n "$IFACE" ] || usage

case "$ACTION" in
apply)
    # Remove an old ingress qdisc first so re-running is idempotent.
    tc qdisc del dev "$IFACE" ingress 2>/dev/null || true
    tc qdisc add dev "$IFACE" handle ffff: ingress

    # EtherType is at offset 12 of the Ethernet header on ingress.
    # skbedit priority writes skb->priority, which mac80211 uses for TID/AC.
    tc filter add dev "$IFACE" parent ffff: protocol all u32 \
        match u16 0x88b5 0xffff at 12 \
        action skbedit priority "$VIDEO_TID"
    tc filter add dev "$IFACE" parent ffff: protocol all u32 \
        match u16 0x88b6 0xffff at 12 \
        action skbedit priority "$Q_TID"
    tc filter add dev "$IFACE" parent ffff: protocol all u32 \
        match u16 0x88b7 0xffff at 12 \
        action skbedit priority "$CTRL_TID"
    tc filter add dev "$IFACE" parent ffff: protocol all u32 \
        match u16 0x88b8 0xffff at 12 \
        action skbedit priority "$CTRL_TID"

    echo "OW3 EDCA mapping on $IFACE: video=$VIDEO_TID q=$Q_TID ctrl=$CTRL_TID"
    echo "Verify: tc -s filter show dev $IFACE parent ffff:"
    ;;
clear)
    tc qdisc del dev "$IFACE" ingress 2>/dev/null || true
    echo "cleared ingress qdisc on $IFACE"
    ;;
show)
    tc -s filter show dev "$IFACE" parent ffff:
    ;;
*)
    usage
    ;;
esac
