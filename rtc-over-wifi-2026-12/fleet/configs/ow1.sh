#!/bin/sh
# OW1: compute-side edge bridge + 5 GHz AP (WDS/4addr).
# LAN1 -> Orin. WAN unused. br-lan 192.168.240.11/24.
set -eu
. /tmp/rtc_lib.sh

ROLE=ow1
HOSTNAME=rtc-ow1
LAN_IP=192.168.240.11
SSID5='RTC-LINK-5G'
KEY='rtc12345678'
CH5=36
HT5='VHT80'
TX5=20

[ "$(id -u)" = "0" ] || die "run as root"

RADIO5=$(find_radio 5g) || die "no 5 GHz radio found"
log "role=$ROLE host=$HOSTNAME ip=$LAN_IP radio5=$RADIO5"

backup_config
reset_wifi_ifaces
set_hostname "$HOSTNAME"
set_lan_ip "$LAN_IP"
set_bridge
disable_services
harden_l2
install_key
disable_ntp

configure_radio "$RADIO5" 5g "$CH5" "$HT5" "$TX5"
add_iface rtc_ap5 "$RADIO5" ap "$SSID5" "$KEY"

# 2.4 GHz radio is unused on OW1 for now. It can later become an OBSS
# generator for the OW2<->OW3 2.4 GHz link.
RADIO24=$(find_radio 2g || true)
if [ -n "$RADIO24" ]; then
    uci set "wireless.$RADIO24.disabled=1"
    log "radio $RADIO24 (2.4G) disabled"
fi

commit_all
restart_wifi
