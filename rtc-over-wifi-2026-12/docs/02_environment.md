# 02 环境与复现

**最后更新：2026-12-07**

## 1. 笔记本（Windows）

| 项 | 值 |
|---|---|
| 工作区 | `D:\Desktop\RTC over Wi-Fi`（原始工作区） |
| Git 归档 | `D:\Desktop\AI 辅助对话\rtc-over-wifi-2026-12\`，分支 `handoff/rtc-over-wifi-2026-12-07` |
| Python | `D:\Bai_Yahao\Software\Python\python.exe`（3.10） |
| 有线网卡 | Realtek PCIe GbE，`192.168.240.10` |
| 内置 Wi-Fi | Realtek 8852CE，`192.168.3.46`（只上网，不打流） |
| USB Wi-Fi | MediaTek Wi-Fi 6/6E USB，`WLAN 3`，OBSS `192.168.2.126` |
| 抓包 | Npcap + Scapy |
| 依赖 | `scapy`, `paramiko`, `av`, `opencv-python`, `numpy`, `requests` |

## 1.5 2026-12-08 5G 迁移后的最新现场（以本节为准）

- **主链路**：OW3 `phy0.1-sta0`（5G **ch36 / EHT20**，SSID `RTC-LINK-5G24`）
  → OW2 `phy0.1-ap0`（同参）；OW2 旧 5G STA、OW1 旧 5G AP、OW3 旧 2.4G STA 均已禁用
  （配置保留可回滚，备份 `wireless.bak5g_20261208`）。
- **OBSS**：OW4 `OBSS-LOAD5`（radio1，ch36 EHT20，psk2/obss12345678）；
  OW1 启用 3 个 5G OBSS STA（`.150/.154/.157` → `phy0.1-sta0/1/2`），
  源地址策略路由由动态版 `ow1_obss_policy.sh` 恢复（table 200/204/207）。
  OW4 的 2.4G `OBSS-LOAD` 保留（笔记本 USB OBSS STA 仍在其上，跨频）。
- **tc**：OW1/OW2/OW3/OW4 的 `br-lan + lan1/2/3` 均为 root `fq_codel`
  （脚本 `/root/set_fq_codel.sh`，已写入 `/etc/rc.local`）。
- **口径**：与仿真一致（802.11be / 5 GHz / 20 MHz / ch36——交付材料未记录信道号，
  按 ns-3 默认）；**0.03× 需在 5G 重新标定，历史 2.4G 数据不可混表**。
- 详细迁移记录与事故处理见 [experiments/EXP-2026-12-08-5G-MIGRATION.md](experiments/EXP-2026-12-08-5G-MIGRATION.md)。

## 2. BPI-R4 节点

| 节点 | 系统/内核 | 关键模块 | 地址 |
|---|---|---|---|
| OW3 | OpenWrt 24.10.0 r28427 / 6.6.73 合并内核 | `mac80211.ko` md5 `f452c68ca1085362cf3b8b1dacc8b9f3` | `192.168.240.13` |
| OW2 | OpenWrt 24.10 / **6.6.73 合并内核**（2026-12-07 刷入 OW3 FIT；2026-12-08 换自制 mac80211） | `mac80211.ko` md5 `7db32f9527dc15805f67a4e06faf5efe`（500 ms 寿命 + `rtc_txq_max_pkts=500` 队列上限 + `ampdu/amsdu` 审计字段），参数 `/sys/module/mac80211/parameters/rtc_txq_{lifetime_ms,max_pkts}` 默认 500 | `192.168.240.12` |
| OW1 | OpenWrt 24.10 / 6.6.73 合并内核 | 同 OW3 的合并模块 | `192.168.240.11` |
| OW4 | OpenWrt 24.10 / MT7996 | 2.4G OBSS AP | `192.168.2.1` |

**T2 当前实测端口/载波（2026-12-07 纠错）：**

> OW2 已于 2026-12-07 刷入 OW3 的合并 FIT/模块（备份在 `/overlay/rtc_backup_20261207/`
> 与 `D:\Download\ow2_*_20261207.*`）。preflight 需加 `--allow-ow2-merged`。
> **2026-12-08**：OW2 换成自制 `mac80211.ko`（500 ms TXQ 寿命，见
> [13_ow2_mac80211_build.md](13_ow2_mac80211_build.md)）；并用
> `uci delete wireless.rtc_sta5.network && uci commit wireless` **持久化**移除了
> 5G STA 的桥接（此前每次重启后 5G STA 回桥，与 lan2 有线形成环路风暴）。
> 重启后仍需确认 `brctl show br-lan` 不含 `phy0.1-sta0`；OW2 NTP 默认关闭，
> 重启会丢时间，实验前先 `date -s` 同步（preflight 已检查）。

**qdisc / MAC 队列实测（2026-12-07）：**

| 位置 | 实测 | 说明 |
|---|---|---|
| OW3 `br-lan/lan2/phy0.0-sta0` | `noqueue`；`lan2` 另有 ingress | **不是 tc fq_codel** |
| OW2/OW1 | 未安装 `tc` | 不能设 tc qdisc |
| Orin `eno1` | `mq` + `pfifo_fast` | 不是 fq_codel |
| mac80211 AQM | `phy0/aqm` 与 `netdev:<if>/stations/<peer>/aqm` | **fq_codel/AQL 在 mac80211 内部** |

- OW2 `aqm` 累计：`fq_overlimit=158539`、`fq_overmemory=158539`、
  `fq_collisions=1738801`；OW3 `fq_overlimit=82`；
- 站点级 `stations/<peer>/aqm` 按 TID 给出 `drops/overlimit/collisions/tx-packets`
  （`mac_probe.py` 已加 `ow2_aqm_*`/`ow3_aqm_*` 列）；
- **没有逐包 AQM drop 事件**；逐帧只有 `wifi_dscp` 的 `acked/dropped/retry`。
- **分析假设**：AP 与算力平台（OW2↔OW1↔Orin）视为**有线无损、零延时**；
  实测 1GbE、0% 丢包、RTT 0.565–0.9 ms，只影响绝对时延，不影响机制比较。

| 设备 | 端口/接口 | 实测 | 说明 |
|---|---|---|---|
| OW3 | `lan2` | carrier 1，1000 Mbps | 接笔记本 |
| OW3 | `phy0.0-sta0` | `RTC-LINK-24`，ch11/20 MHz/EHT20 | 唯一 RTC 无线跳 |
| OW2 | `lan2` | carrier 1，1000 Mbps | 接 OW1 `lan2` |
| OW2 | `lan3` | carrier 0，speed -1 | 未接 |
| OW2 | `phy0.0-ap0` | `RTC-LINK-24`，ch11/EHT20 | 2.4G AP |
| OW2 | `phy0.1-sta0` | `RTC-LINK-5G`，ch36/80 MHz；**无 master、无 IP** | 仅关联，未桥接，不承载 RTC 数据 |
| OW1 | `lan2` | carrier 1，1000 Mbps | 接 OW2 `lan2` |
| OW1 | `lan3` | carrier 1，1000 Mbps | 接 Orin `eno1` |
| OW1 | `phy0.1-ap0` | `RTC-LINK-5G`，ch36/80 MHz | 仍开着，但 T2 不承载 RTC 数据 |
| OW1 | `phy0.0-sta0/4/7` | `OBSS-LOAD`，ch11；`.150/.154/.157` | 3 个实际使用的 OBSS STA，不在 `br-lan` |
| OW4 | `lan3` | carrier 0 | 未接 OW1；只做空口 OBSS |
| OW4 | `phy0.0-ap0` | `OBSS-LOAD`，ch11/EHT20；AP `192.168.2.1` | 管理 `br-lan` 是 `192.168.1.1` |
| Orin | `eno1` | 1000 Mbps full，`192.168.240.20/24` | RTC 数据面 |
| Orin | `wlP1p1s0` | `192.168.3.203/24` | 管理入口 |

> **拓扑纠错**：归档的 2026-12-07 30 s/500 s/100 题数据是在 **T1 两跳**（OW3→OW2 2.4G，OW2→OW1 5G，OW2 `lan3` 未接）上跑的；审计时 OW1 `lan2` 还接过 OW4 `lan3`。T1 不是 T2 单跳，不能把上面的 T2 端口表套到归档数据上。详见 [11_topology_correction.md](11_topology_correction.md)。
>
> OW4 历史文档写 ch6；2026-12-07 实测为 **ch11**（与 OW2 同信道），以实测为准。

## 3. Orin

| 项 | 值 |
|---|---|
| 系统 | Ubuntu 22.04（Jetson AGX Orin） |
| 有线 | `eno1 192.168.240.20/24` |
| Wi-Fi | `wlP1p1s0 192.168.3.203/24`（管理入口） |
| vLLM | 目标 `Qwen/Qwen3-VL-2B-Instruct`，`127.0.0.1:8000`，`--max-num-seqs 1`。**2026-12-07 实测仍 serving `qwen2.5-vl-3b-instruct`**，切换需重启 vLLM；网关启动会打印模型名不匹配告警 |
| 网关 | `/tmp/rtc_demo/rtc_gateway_orin.py`，监听 UDP 9999 |
| PyAV | `/tmp/rtc_demo/pyav_pkgs` |

**SSH 访问注意**：从笔记本直接 `ssh root@192.168.240.20` 在 2026-12-07 会出现 banner/认证异常；可用：

```sh
ssh -i ~/.ssh/id_ed25519_rtc_fleet root@192.168.3.203
```

Orin 上再用 `--iface eno1` 访问 RTC 数据面。不要把 RDP 文件、密码、私钥提交到 Git。

## 4. 构建

### 4.1 真机 Python

```sh
python fleet/rtc_camera_client.py --help
python fleet/rtc_gateway_orin.py --help
```

网关部署（Orin）：

```sh
scp -O -i ~/.ssh/id_ed25519_rtc_fleet \
  fleet/rtc_gateway_orin.py fleet/reliable.py fleet/rtc_proto.py \
  fleet/rtc_fb_events.py fleet/fb_receiver.py \
  root@192.168.3.203:/tmp/rtc_demo/
```

启动（目标模型 `Qwen/Qwen3-VL-2B-Instruct`；若 vLLM 仍 serving 旧名，启动会告警）：

```sh
cd /tmp/rtc_demo
PYTHONPATH=/tmp/rtc_demo/pyav_pkgs:/tmp/rtc_demo \
  python3 rtc_gateway_orin.py --iface eno1 \
  --laptop-mac 40:c2:ba:52:70:95 \
  --model Qwen/Qwen3-VL-2B-Instruct \
  --ledger /tmp/rtc_gateway_ledger.jsonl
```

### 4.2 反馈 agent

```sh
# OpenWrt SDK 交叉编译
aarch64-openwrt-linux-musl-gcc -O2 -static -o rtc_fb_agent fleet/rtc_fb_agent.c
```

部署/启动见 [OW2_AP_FEEDBACK.md](OW2_AP_FEEDBACK.md)；`fleet/start_fb_agent.sh` 可启停。**OW2 反馈尚未真机部署；归档 2026-12-07 长跑 `video_mac_*=0`，OW3/OW2 MAC 事件没有实际进入长跑结果。**

### 4.3 OBSS 工具

`fleet/obss_tools.c` + `fleet/build_obss_tools.sh` 生成 aarch64 的
`udp_rate/tcp_rate/tcp_sink/udp_sink`（2026-12-08 起与仿真生成器/AC/收端对齐，
见 [EXP-2026-12-08-OBSS-SIM-ALIGN.md](experiments/EXP-2026-12-08-OBSS-SIM-ALIGN.md)）：

```sh
GCC=<aarch64-openwrt-linux-musl-gcc> fleet/build_obss_tools.sh /tmp
```

- `udp_rate -M weibull|lev|cbr`：视频类 Weibull 帧长（scale=6950×rate/2M、shape 0.8099）、
  游戏类 LEV 间隔/包长、bulk 定速 1448 B；`-T` 同时设 IP_TOS 与 SO_PRIORITY(=tos>>5)
  对齐仿真 AC（游戏 0xc0→VO、视频 0xb8→VI、其余 0x70→BE）。
- `udp_rate -n N` 表示每周期 N 包，总速率不变；不要把它实现成“N 倍速率”。
- `udp_sink` 为收端计数（含 IP_RECVTOS 直方图）；`obss_flows.py` 两阶段启动
  （先收端后发端）+ 逐源 ARP 预热。
- 输出复制到 `backups/`（Git 忽略），再部署到 OW1/OW4 `/tmp`。
- OW1 启动前必须恢复 [ow1_obss_policy.sh](../fleet/ow1_obss_policy.sh) 的源地址策略路由。
- OW3 主链路需要 [ow3_main_rate.sh](../fleet/ow3_main_rate.sh)（EHT MCS9）和 [ow3_edca.sh](../fleet/ow3_edca.sh) apply `lan2`。

## 5. 重要备份（大文件，未纳入 Git）

| 文件 | 大小 | md5/说明 |
|---|---:|---|
| `backups/ow1_fit_20261201.bin` | 16,982,016 B | `3c5442cc3093fb929bf79ed6d7d13dfb` |
| `backups/ow3_fit_20261201.bin` | 16,982,016 B | `478d3eaeefbeb51387dede826ff2e93b` |
| `backups/ow3_modules_20261201.tar.gz` | 14,120,892 B | OW3 `/lib/modules/6.6.73` 打包 |
| `backups/ow1_config_20261201.tar.gz` | 8,125 B | OW1 配置 |
| `backups/ow4_rootfs_data_upper_20261203.tar.gz` | 204,862 B | OW4 overlay 备份 |

这些文件保留在本地 `backups/`，`.gitignore` 排除；需要回滚/复现时按 [OW1_MERGED_KERNEL_PORT.md](OW1_MERGED_KERNEL_PORT.md) 和 [02_environment.md](02_environment.md) 操作。

## 6. 敏感信息

- `fleet/inventory.json`、`fleet/captures/`、`fleet/keys/`、`*.rdp`、`*.cmd` 已在 `.gitignore` 排除。
- 文档不记录 root 密码、私钥、API key。
- 任何实验日志中的 SSH/凭据片段不得进入 Git。
