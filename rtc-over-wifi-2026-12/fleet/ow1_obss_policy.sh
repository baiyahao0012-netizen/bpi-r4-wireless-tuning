#!/bin/sh
# Restore OW1 source-address policy routing for the active OBSS STA vifs.
# The vif names depend on band/enable order, so resolve the device from the
# source address. IPs .150-.157 map to tables 200-207 (one per STA).
for i in 0 1 2 3 4 5 6 7; do
    src="192.168.2.$((150 + i))"
    tbl=$((200 + i))
    dev=$(ip -o -4 addr show | awk -v s="$src" 'index($4, s "/") == 1 {print $2; exit}')
    ip rule add from "$src" lookup "$tbl" pref "$tbl" 2>/dev/null || true
    [ -n "$dev" ] && ip route add 192.168.2.0/24 dev "$dev" src "$src" table "$tbl" 2>/dev/null || true
done
ip rule | grep 192.168.2
