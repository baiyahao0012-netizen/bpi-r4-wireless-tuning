#!/bin/sh
# OW3: terminal-side edge bridge + 2.4 GHz STA (WDS/4addr).
# LAN1 -> laptop. WAN unused. br-lan 192.168.240.13/24.
set -eu
. /tmp/rtc_lib.sh

ROLE=ow3
HOSTNAME=rtc-ow3
LAN_IP=192.168.240.13
SSID24='RTC-LINK-24'
KEY='rtc12345678'
CH24=6
HT24='HT20'
TX24=20

[ "$(id -u)" = "0" ] || die "run as root"

RADIO24=$(find_radio 2g) || die "no 2.4 GHz radio found"
log "role=$ROLE host=$HOSTNAME ip=$LAN_IP radio24=$RADIO24"

backup_config
reset_wifi_ifaces
set_hostname "$HOSTNAME"
set_lan_ip "$LAN_IP"
set_bridge
disable_services
harden_l2
install_key
disable_ntp

configure_radio "$RADIO24" 2g "$CH24" "$HT24" "$TX24"
add_iface rtc_sta24 "$RADIO24" sta "$SSID24" "$KEY"

# 5 GHz radio is unused on OW3 for now. It can later become an OBSS
# generator for the OW1<->OW2 5 GHz link.
RADIO5=$(find_radio 5g || true)
if [ -n "$RADIO5" ]; then
    uci set "wireless.$RADIO5.disabled=1"
    log "radio $RADIO5 (5G) disabled"
fi
RADIO6=$(find_radio 6g || true)
if [ -n "$RADIO6" ]; then
    uci set "wireless.$RADIO6.disabled=1"
    log "radio $RADIO6 (6G) disabled"
fi

commit_all
restart_wifi
