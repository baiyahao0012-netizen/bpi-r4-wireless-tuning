#!/bin/sh
# Restore OW1 source-address policy routing for the active OBSS STA vifs.
# The vif names depend on band/enable order, so resolve the device from the
# source address. Tables: 200/201/204/207 for .150/.151/.154/.157.
for pair in "192.168.2.150 200" "192.168.2.151 201" "192.168.2.154 204" "192.168.2.157 207"; do
    set -- $pair
    src=$1
    tbl=$2
    dev=$(ip -o -4 addr show | awk -v s="$src" 'index($4, s "/") == 1 {print $2; exit}')
    ip rule add from "$src" lookup "$tbl" pref "$tbl" 2>/dev/null || true
    [ -n "$dev" ] && ip route add 192.168.2.0/24 dev "$dev" src "$src" table "$tbl" 2>/dev/null || true
done
ip rule | grep 192.168.2
