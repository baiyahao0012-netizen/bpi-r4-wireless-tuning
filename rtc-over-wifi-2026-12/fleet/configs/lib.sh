#!/bin/sh
# Shared helpers for the RTC-over-MAC OpenWrt chain.
# Uploaded by fleet.py to /tmp/rtc_lib.sh and sourced by ow1.sh/ow2.sh/ow3.sh.
set -eu

log() { echo "[rtc] $*"; }
die() { echo "[rtc][ERROR] $*" >&2; exit 1; }

backup_config() {
    _ts=$(date +%Y%m%d-%H%M%S)
    for _f in network wireless dhcp firewall system; do
        [ -f "/etc/config/$_f" ] && cp "/etc/config/$_f" "/etc/config/$_f.$_ts.bak" || true
    done
    log "backup suffix .$_ts.bak"
}

# Find a radio UCI section by band. Falls back to legacy hwmode.
find_radio() {
    _band="$1"
    _radios=$(uci show wireless 2>/dev/null | sed -n 's/^wireless\.\(radio[0-9][0-9]*\)\..*/\1/p' | sort -u)
    for _r in $_radios; do
        # Strip accidental literal quotes left by older provisioning runs.
        _bv=$(uci -q get "wireless.$_r.band" | tr -d "'\"")
        if [ "$_bv" = "$_band" ]; then
            echo "$_r"
            return 0
        fi
    done
    for _r in $_radios; do
        _hw=$(uci -q get "wireless.$_r.hwmode" | tr -d "'\"")
        case "$_band:$_hw" in
            5g:11a) echo "$_r"; return 0 ;;
            2g:11g) echo "$_r"; return 0 ;;
        esac
    done
    return 1
}

reset_wifi_ifaces() {
    _i=0
    while [ "$_i" -lt 32 ] && uci -q delete wireless.@wifi-iface[0]; do
        _i=$((_i + 1))
    done
    log "removed $_i wifi-iface section(s)"
}

set_hostname() {
    uci set system.@system[0].hostname="$1"
    uci set system.@system[0].timezone='CST-8'
    uci set system.@system[0].zonename='Asia/Shanghai'
    log "hostname -> $1"
}

set_lan_ip() {
    _ip="$1"
    uci set network.lan.proto='static'
    # ipaddr may be a UCI list (the old BPI-R4 had both 192.168.240.1/24 and
    # 192.168.1.1/24); delete all values before setting the single lab address.
    uci -q delete network.lan.ipaddr || true
    uci set network.lan.ipaddr="$_ip"
    uci set network.lan.netmask='255.255.255.0'
    uci -q delete network.lan.gateway || true
    uci -q delete network.lan.dns || true
    uci -q delete network.lan.ip6assign || true
    uci set network.lan.delegate='0'
    uci set network.lan.ipv6='0'
    log "lan -> $_ip/24"
}

set_bridge() {
    _idx=0
    _found=0
    while uci -q get "network.@device[$_idx]" >/dev/null 2>&1; do
        if [ "$(uci -q get "network.@device[$_idx].name")" = "br-lan" ]; then
            uci set "network.@device[$_idx].stp=0"
            uci set "network.@device[$_idx].igmp_snooping=0"
            uci set "network.@device[$_idx].multicast_querier=0"
            _found=1
            log "br-lan device @device[$_idx]: stp=0 igmp_snooping=0"
            break
        fi
        _idx=$((_idx + 1))
    done
    [ "$_found" -eq 1 ] || log "WARN: br-lan device section not found (default kept)"
}

disable_services() {
    if uci -q get dhcp.lan >/dev/null 2>&1; then
        uci set dhcp.lan.ignore='1'
        uci -q delete dhcp.lan.dhcpv4 || true
        uci -q delete dhcp.lan.dhcpv6 || true
        uci -q delete dhcp.lan.ra || true
        uci -q delete dhcp.lan.ndp || true
    fi
    uci commit dhcp 2>/dev/null || true
    for _s in firewall dnsmasq odhcpd; do
        /etc/init.d/$_s stop 2>/dev/null || true
        /etc/init.d/$_s disable 2>/dev/null || true
    done
    log "dhcp/dnsmasq/odhcpd/firewall disabled"
}

harden_l2() {
    mkdir -p /etc/sysctl.d
    cat > /etc/sysctl.d/99-rtc-l2.conf <<'EOF'
net.bridge.bridge-nf-call-iptables=0
net.bridge.bridge-nf-call-ip6tables=0
net.bridge.bridge-nf-call-arptables=0
net.ipv6.conf.all.disable_ipv6=1
net.ipv6.conf.default.disable_ipv6=1
EOF
    sysctl -p /etc/sysctl.d/99-rtc-l2.conf >/dev/null 2>&1 || true
    # Older images may not read /etc/sysctl.d at boot; append idempotently.
    for _line in \
        'net.bridge.bridge-nf-call-iptables=0' \
        'net.bridge.bridge-nf-call-ip6tables=0' \
        'net.bridge.bridge-nf-call-arptables=0' \
        'net.ipv6.conf.all.disable_ipv6=1' \
        'net.ipv6.conf.default.disable_ipv6=1'; do
        grep -qxF "$_line" /etc/sysctl.conf 2>/dev/null || echo "$_line" >> /etc/sysctl.conf
    done
    log "bridge netfilter off, IPv6 off"
}

install_key() {
    if [ -s /tmp/rtc_fleet.pub ]; then
        mkdir -p /etc/dropbear /root/.ssh
        touch /etc/dropbear/authorized_keys
        _key=$(cat /tmp/rtc_fleet.pub)
        grep -qF "$_key" /etc/dropbear/authorized_keys 2>/dev/null || echo "$_key" >> /etc/dropbear/authorized_keys
        cp /etc/dropbear/authorized_keys /root/.ssh/authorized_keys
        chmod 700 /etc/dropbear /root/.ssh
        chmod 600 /etc/dropbear/authorized_keys /root/.ssh/authorized_keys
        log "ssh key installed"
    else
        log "WARN: /tmp/rtc_fleet.pub missing; password auth only"
    fi
}

disable_ntp() {
    uci set system.ntp.enabled='0' 2>/dev/null || true
    log "ntp disabled (use: fleet.py sync-time)"
}

configure_radio() {
    _r="$1"
    _band="$2"
    _ch="$3"
    _ht="$4"
    _tx="$5"
    uci set "wireless.$_r.disabled=0"
    uci set "wireless.$_r.country=CN"
    uci set "wireless.$_r.channel=$_ch"
    uci set "wireless.$_r.htmode=$_ht"
    uci set "wireless.$_r.txpower=$_tx"
    if [ -n "$(uci -q get "wireless.$_r.band")" ]; then
        uci set "wireless.$_r.band=$_band"
    else
        case "$_band" in
            5g) uci set "wireless.$_r.hwmode=11a" ;;
            2g) uci set "wireless.$_r.hwmode=11g" ;;
        esac
    fi
    log "radio $_r band=$_band ch=$_ch ht=$_ht tx=$_tx"
}

# add_iface <name> <radio> <ap|sta> <ssid> <key>
# Always enables WDS/4addr on both AP and STA sides.
add_iface() {
    _n="$1"
    _r="$2"
    _mode="$3"
    _ssid="$4"
    _key="$5"
    uci set "wireless.$_n=wifi-iface"
    uci set "wireless.$_n.device=$_r"
    uci set "wireless.$_n.network=lan"
    uci set "wireless.$_n.mode=$_mode"
    uci set "wireless.$_n.ssid=$_ssid"
    uci set "wireless.$_n.encryption=psk2"
    uci set "wireless.$_n.key=$_key"
    uci set "wireless.$_n.wds=1"
    uci set "wireless.$_n.ieee80211w=0"
    if [ "$_mode" = "ap" ]; then
        uci set "wireless.$_n.wmm=1"
        uci set "wireless.$_n.isolate=0"
        uci set "wireless.$_n.dtim_period=1"
        uci set "wireless.$_n.disassoc_low_ack=0"
    else
        uci set "wireless.$_n.powersave=0"
    fi
    log "iface $_n: $_mode $_ssid on $_r (wds=1)"
}

commit_all() {
    uci commit network
    uci commit wireless
    uci commit dhcp 2>/dev/null || true
    uci commit firewall 2>/dev/null || true
    uci commit system
    log "uci committed"
}

restart_wifi() {
    wifi reload
    sleep 4
    /etc/init.d/network reload
    sleep 2
    logger -t rtc-fleet "configuration applied"
    echo "RTC_APPLY_DONE"
}
