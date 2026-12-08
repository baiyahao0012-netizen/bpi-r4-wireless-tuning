#!/bin/sh
# Restore OW1 source-address policy routing for the 3 active OBSS STA vifs.
# Without these rules all uplink traffic leaves via one STA, which overloads
# a single station and destroys the 0.03x work point.
# The vif names depend on enabled order / band (phy0.0-sta* on 2.4G,
# phy0.1-sta* on 5G), so resolve the device from the source address.
for pair in "192.168.2.150 200" "192.168.2.154 204" "192.168.2.157 207"; do
    set -- $pair
    src=$1
    tbl=$2
    dev=$(ip -o -4 addr show | awk -v s="$src" '$4 == s "/24" {print $2; exit}')
    [ -n "$dev" ] || dev=$(ip -o -4 addr show | awk -v s="$src" 'index($4, s "/") == 1 {print $2; exit}')
    ip rule add from "$src" lookup "$tbl" pref "$tbl" 2>/dev/null || true
    [ -n "$dev" ] && ip route add 192.168.2.0/24 dev "$dev" src "$src" table "$tbl" 2>/dev/null || true
done
ip rule
for t in 200 204 207; do ip route show table $t; done
