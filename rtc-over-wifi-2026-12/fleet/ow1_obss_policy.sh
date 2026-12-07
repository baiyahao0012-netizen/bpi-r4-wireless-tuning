#!/bin/sh
# Restore OW1 source-address policy routing for the 3 active OBSS STA vifs.
# Without these rules all uplink traffic from .150/.154/.157 leaves via sta7,
# which overloads one 6 Mbps station and destroys the 0.03x work point.
set -e
ip rule add from 192.168.2.150 lookup 200 pref 200 2>/dev/null || true
ip rule add from 192.168.2.154 lookup 204 pref 204 2>/dev/null || true
ip rule add from 192.168.2.157 lookup 207 pref 207 2>/dev/null || true
ip route add 192.168.2.0/24 dev phy0.0-sta0 src 192.168.2.150 table 200 2>/dev/null || true
ip route add 192.168.2.0/24 dev phy0.0-sta4 src 192.168.2.154 table 204 2>/dev/null || true
ip route add 192.168.2.0/24 dev phy0.0-sta7 src 192.168.2.157 table 207 2>/dev/null || true
ip rule
ip route show table 200
ip route show table 204
ip route show table 207
