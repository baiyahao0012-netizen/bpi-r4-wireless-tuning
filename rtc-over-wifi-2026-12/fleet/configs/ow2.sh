#!/bin/sh
# OW2: transparent L2 bridge.
# 5 GHz STA -> OW1 (WDS/4addr), 2.4 GHz AP -> OW3 (WDS/4addr).
# No routing, no NAT, no DHCP, no firewall. br-lan 192.168.240.12/24.
set -eu
. /tmp/rtc_lib.sh

ROLE=ow2
HOSTNAME=rtc-ow2
LAN_IP=192.168.240.12
SSID5='RTC-LINK-5G'
SSID24='RTC-LINK-24'
KEY='rtc12345678'
CH5=36
CH24=6
HT5='VHT80'
HT24='HT20'
TX5=20
TX24=20

[ "$(id -u)" = "0" ] || die "run as root"

RADIO5=$(find_radio 5g) || die "no 5 GHz radio found"
RADIO24=$(find_radio 2g) || die "no 2.4 GHz radio found"
log "role=$ROLE host=$HOSTNAME ip=$LAN_IP radio5=$RADIO5 radio24=$RADIO24"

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
configure_radio "$RADIO24" 2g "$CH24" "$HT24" "$TX24"

# Uplink to OW1
add_iface rtc_sta5 "$RADIO5" sta "$SSID5" "$KEY"
# Downlink for OW3
add_iface rtc_ap24 "$RADIO24" ap "$SSID24" "$KEY"

commit_all
restart_wifi
