#!/bin/sh
# Set fq_codel as the root qdisc on the wired data/bridge ports.
# Wireless netdevs are noqueue by design; they are skipped.
for d in "$@"; do
    [ -d "/sys/class/net/$d" ] || continue
    tc qdisc replace dev "$d" root fq_codel 2>/dev/null \
        && echo "$d: fq_codel" || echo "$d: fail"
done
