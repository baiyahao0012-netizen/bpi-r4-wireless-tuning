#!/bin/sh
# Force the OW3 2.4G STA main-link TX rate to EHT MCS9.
# Without this the rate control may fall to 6 Mbps; the 6 Mbps RTC video
# then saturates its own uplink even with OBSS 0.03x.
set -e
IFACE=${1:-phy0.0-sta0}
iw dev "$IFACE" set bitrates eht-mcs-2.4 9
iw dev "$IFACE" link | grep -E 'rx bitrate|tx bitrate' || true
