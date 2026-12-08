# 13 OW2 mac80211 定制模块构建（backports-6.12.6 + 354/RTC/360/500 ms）

**最后更新：2026-12-08**

本文记录 OW2 `mac80211.ko`（含 `wifi_dscp` RTC 扩展与 500 ms TXQ 寿命）的完整可复现构建流程。
产物：`mac80211.ko` md5 `7db32f9527dc15805f67a4e06faf5efe`（2026-12-08 第三版：500 ms 寿命 +
`rtc_txq_max_pkts` 队列上限 + `ampdu/amsdu` 审计字段），vermagic `6.6.73 SMP mod_unload aarch64`，
`__this_module=0x480`，未定义符号与 f452 完全一致。

## 1. 前提

- SDK：`openwrt-sdk-24.10.0-mediatek-filogic_gcc-13.3.0_musl.Linux-x86_64`（内核 6.6.73，GCC 13.3，musl）。
- SDK 内核构建树 `build_dir/target-aarch64_cortex-a53_musl/linux-mediatek_filogic/linux-6.6.73`
  是**裁剪树**（只有模块构建所需的头/autoconf/Module.symvers，无 Kconfig，不能 `syncconfig`）。
- 板端合并内核对齐：**tracing/KALLSYMS 开启**（`struct module=0x480`）。若用 SDK 原始 `.config`
  （`FTRACE=n, KALLSYMS=n`）编译，模块 `struct module` 只有 0x280，加载会被拒绝。
- 依赖补丁：`_work_merge/other_src/354-...patch`、`_work_merge/360-wdrr-private-scheduler.patch`；
  本仓库 `fleet/apply_rtc_feedback.py`、`fleet/500-rtc-txq-lifetime.patch`。

## 2. SDK 包裁剪（只需 mac80211/cfg80211）

`package/kernel/mac80211/Makefile`：

1. 清空 `PKG_DRIVERS`（否则 prepare 会下载 broadcom-wl 等全部驱动源码，极慢）；
2. 注释 `include ath.mk / broadcom.mk / intel.mk / marvell.mk / ralink.mk / realtek.mk`；
3. 注释 `config-y += WL_MEDIATEK` 与 `config-y += WL_TI WILINK_PLATFORM_DATA`
   （否则仍会编译 mt7601u/wlcore 等无关驱动）。

`$SDK/.config`：`CONFIG_PACKAGE_kmod-mac80211=m`、`CONFIG_PACKAGE_kmod-cfg80211=m`、
`CONFIG_PACKAGE_MAC80211_DEBUGFS=y`、`CONFIG_PACKAGE_MAC80211_MESH=y`、
**`CONFIG_PACKAGE_MAC80211_TRACING=y`**（生成 `CONFIG_MAC80211_TRACING`），然后 `make defconfig`。

## 3. 内核配置对齐（tracing 布局）

SDK 内核树缺 Kconfig，`make syncconfig` 不可用。做法：

1. 备份 `.config`、`include/generated/autoconf.h`、`include/config/auto.conf`；
2. 在 `linux-6.6.73/.config` 增加：
   `TRACEPOINTS/TRACING/EVENT_TRACING/NOP_TRACER/TRACE_CLOCK/RING_BUFFER/DYNAMIC_EVENTS/SYNTH_EVENTS/FTRACE/BINARY_PRINTF=y`，
   `KALLSYMS/MODULES_TREE_LOOKUP/STACKTRACE=y`，关闭 `FUNCTION_TRACER/DYNAMIC_FTRACE/FTRACE_SYSCALLS/KPROBES/KPROBE_EVENTS/ENABLE_DEFAULT_TRACERS/FUNCTION_GRAPH_TRACER/HIST_TRIGGERS`；
3. 用脚本按 kconfig 规则从 `.config` **机械重生成**：
   - `include/generated/autoconf.h`：`=y → #define CONFIG_X 1`，`=m → #define CONFIG_X_MODULE 1`，字符串保留引号；
   - `include/config/auto.conf`：逐行 `CONFIG_X=value`，**字符串去掉引号**（kconfig 对 auto.conf 不做 escaping），`m` 保持 `=m`；
4. `touch` 两个生成文件使其比 `.config` 新（`KBUILD_EXTMOD` 构建不会触发 syncconfig，但避免误触发）。

验证：编译任意小模块，`readelf -SW modtest.ko | grep this_module` 应为 `0x480`，vermagic 与 f452 一致。

## 4. prepare 与补丁顺序

```sh
S=/tmp/sdk/openwrt-sdk-24.10.0-mediatek-filogic_gcc-13.3.0_musl.Linux-x86_64
BD=$S/build_dir/target-aarch64_cortex-a53_musl/linux-mediatek_filogic/backports-6.12.6
touch $S/staging_dir/host/.prereq-build        # 跳过宿主 ncurses 检查（宿主缺 libncurses 头）
cd $S && make package/kernel/mac80211/prepare CONFIG_AUTOREMOVE= -j4

cd $BD
patch -p1 < .../354-wifi-mac80211-add-dscp-latency-tracepoint.patch
python3 rtc-over-wifi-2026-12/fleet/apply_rtc_feedback.py $BD   # RTC EtherType/tag/dropped/ts_real
patch -p1 < .../360-wdrr-private-scheduler.patch
patch -p1 < rtc-over-wifi-2026-12/fleet/600-rtc-txq-queue-model.patch
```

**注意**：`CONFIG_AUTOREMOVE` 默认为开，`compile` 结束会清空 `backports-6.12.6/`（只留 `.pkgdir` 与零字节 stamp）。
所有构建必须带 `CONFIG_AUTOREMOVE=`。

## 5. 编译

```sh
cd $S && make package/kernel/mac80211/compile KBUILD_MODPOST_WARN=1 CONFIG_AUTOREMOVE= -j4
```

- `KBUILD_MODPOST_WARN=1` 必须：SDK 的 `linux-6.6.73/Module.symvers` 来自 stock 内核（无 tracing），
  modpost 会把 `trace_event_*` 等符号当 undefined 报错；板端合并内核实际导出这些符号
  （证据：新模块与 f452 的 `nm -u` 集合完全一致，f452 在板端可加载运行）。
- 产物：`$BD/.pkgdir/kmod-mac80211/lib/modules/6.6.73/mac80211.ko`。

## 6. 已知构建坑

| 现象 | 原因 | 处理 |
|---|---|---|
| prepare 卡在下载 broadcom-wl 等 12 MB 驱动 | `PKG_DRIVERS`/驱动 .mk 未裁剪 | 见第 2 节 |
| `can't find file Kconfig` | SDK 内核树是裁剪树 | 手工生成 autoconf/auto.conf（第 3 节） |
| `error: this 'if' clause does not guard... [-Werror=misleading-indentation]` | `apply_rtc_feedback.py` 早期版本插入块首行无缩进 | 已修复：`ind1()` 整体缩进 + 精确起止替换 |
| `comparison of distinct pointer types`（typecheck） | `MS2TIME()` 宏结果是 `long`，`codel_time_t` 是 `u32` | 500 ms 补丁中 `(codel_time_t)(...)` 显式转换 |
| `ERROR: modpost: "trace_event_raw_init" ... undefined!` | Module.symvers 是 stock 版本 | `KBUILD_MODPOST_WARN=1`（见第 5 节） |
| 模块加载失败/布局不符 | 内核 autoconf 未开 tracing（`struct module` 0x280 vs 0x480） | 第 3 节；用 `readelf` 验证 |
| `apply_rtc_feedback.py` 把 tx.c 删掉几千行 | 旧正则 `.*?` 从 ENQ 块一路吞到 DEQ 锚点 | 已重写为 `replace_block()`（精确起止 + 最大跨度 4 KB 拒绝） |

## 7. 部署/回滚

```sh
# 备份（设备）
cp /lib/modules/6.6.73/mac80211.ko /overlay/rtc_backup_20261207/mac80211_f452_20261208.ko
cp /lib/modules/6.6.73/mac80211.ko /lib/modules/6.6.73/mac80211.ko.f452bak
# 替换
cp mac80211_rtc500.ko /lib/modules/6.6.73/mac80211.ko && sync
ubus call system reboot
# 验证
cat /sys/module/mac80211/parameters/rtc_txq_lifetime_ms   # 500
ls /sys/kernel/debug/tracing/events/mac80211/wifi_dscp    # enable
# 回滚
cp /lib/modules/6.6.73/mac80211.ko.f452bak /lib/modules/6.6.73/mac80211.ko && sync
ubus call system reboot
```

**重启后必须检查**：`brctl show br-lan | grep phy0.1-sta0` 为空（2026-12-08 已通过
`uci delete wireless.rtc_sta5.network` 持久化）；OW2 时钟（NTP 关闭）用 `date -s` 同步。
