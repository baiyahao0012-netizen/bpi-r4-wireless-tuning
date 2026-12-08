#!/bin/bash
# Build the aarch64 OBSS traffic tools from obss_tools.c.
#
# Default GCC is the OpenWrt SDK toolchain (same one used for the fleet);
# override with:  GCC=/path/to/aarch64-openwrt-linux-musl-gcc ./build_obss_tools.sh [/outdir]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/obss_tools.c"
OUT="${1:-/tmp}"
GCC="${GCC:-/tmp/sdk/openwrt-sdk-24.10.0-mediatek-filogic_gcc-13.3.0_musl.Linux-x86_64/staging_dir/toolchain-aarch64_cortex-a53_gcc-13.3.0_musl/bin/aarch64-openwrt-linux-musl-gcc}"

"$GCC" -O2 -static -DUDP_RATE -o "$OUT/udp_rate" "$SRC" -lm
"$GCC" -O2 -static -DTCP_RATE -o "$OUT/tcp_rate" "$SRC" -lm
"$GCC" -O2 -static -DTCP_SINK -o "$OUT/tcp_sink" "$SRC" -lm
"$GCC" -O2 -static -DUDP_SINK -o "$OUT/udp_sink" "$SRC" -lm
ls -l "$OUT/udp_rate" "$OUT/tcp_rate" "$OUT/tcp_sink" "$OUT/udp_sink"
file "$OUT/udp_rate"
