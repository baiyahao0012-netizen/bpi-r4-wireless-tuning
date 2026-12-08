# OW1 合并内核移植记录（2026-12-01）

## 1. 目标

给 OW1（算力侧 NIC）拿到与 OW3 相同的合并内核 + `wifi_dscp` tracepoint，
用于回答方向的 5G 入口 MAC ACK/retry 反馈。

## 2. 硬件/软件一致性

| 项 | OW1 | OW3 |
|---|---|---|
| 型号 | `Bananapi BPI-R4 2.5GE PoE` | 同左 |
| OpenWrt | 24.10.0 r28427 | 同左 |
| 内核 | 6.6.73 | 同左 |
| FIT 分区 | `/dev/mmcblk0p7`，16,982,016 B | 同左 |

两台的 FIT 分区大小、cmdline、overlay 布局完全一致。

## 3. 备份（Windows）

```text
D:\Desktop\RTC over Wi-Fi\backups\
  ow1_fit_20261201.bin            md5 3c5442cc3093fb929bf79ed6d7d13dfb
  ow1_config_20261201.tar.gz      md5 6c15cbd0e972d9cffdd8e679aad254df
  ow3_fit_20261201.bin            md5 478d3eaeefbeb51387dede826ff2e93b
  ow3_modules_20261201.tar.gz     md5 6f159a31f57b4b917b920de6287ce2ba
```

OW1 上另有：
- `/tmp/ow1_modules_live.tar.gz`（刷之前的官方模块）
- `/tmp/ow3_fit.bin`
- `/tmp/ow3_modules.tar.gz`

## 4. 操作步骤

### 4.1 写入 OW3 的 FIT 到 OW1

```bash
# OW1
dd if=/tmp/ow3_fit.bin of=/dev/mmcblk0p7 bs=4096 count=4146 conv=fsync
sync
reboot
```

验证读回：

```bash
dd if=/dev/mmcblk0p7 bs=4096 count=4146 2>/dev/null | md5sum
# 478d3eaeefbeb51387dede826ff2e93b
```

### 4.2 关键坑：官方模块遮蔽合并模块

第一次重启后：

- 内核是合并内核（`Linux 6.6.73 #2 SMP Mon Nov 2 ...`）；
- `iw dev` 为空，dmesg 报
  `.gnu.linkonce.this_module section size must match`；
- `/lib/modules/6.6.73/mac80211.ko` 仍是官方 `d562be21...`（0x280），
  与合并内核（0x480）不匹配。

原因：OW3 的 FIT 里 rootfs 仍是官方模块；OW3 实际使用的是 **overlay 里的合并模块**。
OW1 没有这份 overlay，所以加载了官方模块。

解决：把 OW3 的 `/lib/modules/6.6.73`（127 个文件，50.2 MB）打包，复制到 OW1 的 overlay：

```bash
# OW3
tar -czf /tmp/ow3_modules.tar.gz -C /lib/modules 6.6.73
# 经 Windows/Orin 中转
# OW1
tar -xzf /tmp/ow3_modules.tar.gz -C /lib/modules
sync
reboot
```

### 4.3 验证

```text
uname -r                                 6.6.73
md5sum /lib/modules/6.6.73/mac80211.ko   f452c68ca1085362cf3b8b1dacc8b9f3
iw dev                                   phy0.1-ap0  RTC-LINK-5G  ch36 80MHz
wifi_dscp format                         tag / dropped / ts_real
```

OW2 的 5G STA 重新连上 OW1：

```text
SSID: RTC-LINK-5G   signal: -41 dBm
```

OW1 的 overlay 配置（`br-lan .11`、5G AP、lan3 接 Orin）保持不变；
`rc.local` 中的 nft guard、NTP 也正常生效。

## 5. 回答方向 5G ACK 验证

- OW1 启动 `/tmp/rtc_fb_agent --dest 192.168.240.20:9999 --filter1 ans`
  （只转发 dir=0、tag 高两位 `0x80000000` 的 answer TX 事件）；
- Orin 网关的 UDP 监听收到 `mac5g` 事件：

```json
{"event": "mac5g", "qid": 5, "seq": 0, "acked": 1, "retry": 0}
```

- OW1 的 tracepoint 日志同时出现：

```text
ENQ tag=2147504128 dir=0 len=75
DEQ tag=2147504128 dir=0 len=75
ACK tag=2147504128 dir=0 len=75 acked=1
```

说明 5G 入口 MAC ACK 已经可用；回答方向现在有：
**OW1 5G TX ACK + OW3 2.4G RX + 客户端应用 ACK** 三层反馈。

## 6. 回滚

如果 OW1 无法启动：

1. 串口进入 U-Boot/OpenWrt；
2. 用备份 `ow1_fit_20261201.bin` 写回 `/dev/mmcblk0p7`；
3. 或重新刷官方 `openwrt-24.10.0-bpi-r4-poe-sysupgrade.itb`，再恢复配置。

## 7. 注意

- OW1 的 `/rom/lib/modules/6.6.73` 仍是官方模块（只读），但 overlay 的合并模块会覆盖；
- 不要把官方 FIT 和合并模块混用：内核和模块的 `struct module` 必须一致；
- 以后升级内核时，FIT 和 overlay 模块要一起更新。
