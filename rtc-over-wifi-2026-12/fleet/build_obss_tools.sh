#!/bin/bash
set -euo pipefail
GCC=/root/sdk/openwrt-sdk-24.10.0-mediatek-filogic_gcc-13.3.0_musl.Linux-x86_64/staging_dir/toolchain-aarch64_cortex-a53_gcc-13.3.0_musl/bin/aarch64-openwrt-linux-musl-gcc
SRC=/mnt/d/Desktop/RTC\ over\ Wi-Fi/fleet/obss_tools.c
OUT=/mnt/d/Desktop/RTC\ over\ Wi-Fi/backups
"$GCC" -O2 -static -DUDP_RATE -o /tmp/udp_rate "$SRC"
"$GCC" -O2 -static -DTCP_RATE -o /tmp/tcp_rate "$SRC"
"$GCC" -O2 -static -DTCP_SINK -o /tmp/tcp_sink "$SRC"
ls -l /tmp/udp_rate /tmp/tcp_rate /tmp/tcp_sink
file /tmp/udp_rate
cp /tmp/udp_rate /tmp/tcp_rate /tmp/tcp_sink "$OUT"/
