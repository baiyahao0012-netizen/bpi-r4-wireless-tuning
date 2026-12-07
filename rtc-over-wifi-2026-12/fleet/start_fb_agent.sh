#!/bin/sh
# Start/stop rtc_fb_agent on an OpenWrt node.
#
# Usage:
#   start_fb_agent.sh start <role> <dest_ip:port> [iface] [filter]
#   start_fb_agent.sh stop
#   start_fb_agent.sh status
#
# Roles:
#   ow3      laptop-side STA: uplink video + question TX
#   ow1_5g   OW1 5G AP: downlink answer TX (5G hop)
#   ow2_ap   OW2 2.4G AP: downlink answer TX (last Wi-Fi hop, feedback only)
#
# Filter: all | video | q | ans | ctrl
set -eu

ACTION=${1:-status}
ROLE=${2:-ow3}
DEST=${3:-192.168.240.10:9999}
IFACE=${4:-}
FILTER=${5:-all}
AGENT=/tmp/rtc_fb_agent
TRACE=/sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable

case "$ACTION" in
start)
    [ -x "$AGENT" ] || { echo "missing $AGENT"; exit 1; }
    echo 1 > "$TRACE" 2>/dev/null || true
    pkill -f rtc_fb_agent 2>/dev/null || true
    if [ -n "$IFACE" ]; then
        setsid "$AGENT" --role "$ROLE" --dest "$DEST" --iface "$IFACE" \
            --filter1 "$FILTER" >/tmp/rtc_fb_agent.log 2>&1 </dev/null &
    else
        setsid "$AGENT" --role "$ROLE" --dest "$DEST" \
            --filter1 "$FILTER" >/tmp/rtc_fb_agent.log 2>&1 </dev/null &
    fi
    sleep 0.3
    echo "started $ROLE -> $DEST filter=$FILTER"
    pgrep -f rtc_fb_agent || true
    ;;
stop)
    echo 0 > "$TRACE" 2>/dev/null || true
    pkill -f rtc_fb_agent 2>/dev/null || true
    echo "stopped"
    ;;
status)
    echo "tracepoint: $(cat "$TRACE" 2>/dev/null || echo n/a)"
    pgrep -f rtc_fb_agent || echo "agent: not running"
    ;;
*)
    echo "usage: $0 start|stop|status <role> <dest> [iface] [filter]" >&2
    exit 2
    ;;
esac
