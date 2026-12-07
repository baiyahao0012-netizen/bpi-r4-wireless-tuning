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

## 2. BPI-R4 节点

| 节点 | 系统/内核 | 关键模块 | 地址 |
|---|---|---|---|
| OW3 | OpenWrt 24.10.0 r28427 / 6.6.73 合并内核 | `mac80211.ko` md5 `f452c68ca1085362cf3b8b1dacc8b9f3` | `192.168.240.13` |
| OW2 | OpenWrt 24.10 官方 / 6.6.73 | 官方 `mac80211.ko`（不修改） | `192.168.240.12` |
| OW1 | OpenWrt 24.10 / 6.6.73 合并内核 | 同 OW3 的合并模块 | `192.168.240.11` |
| OW4 | OpenWrt 24.10 / MT7996 | 2.4G OBSS AP | `192.168.2.1` |

- OW3 2.4G STA：`phy0.0-sta0`，`RTC-LINK-24` ch11 / 20 MHz / EHT20。
- OW2 2.4G AP：`phy0.0-ap0`，`RTC-LINK-24`；5G STA：`phy0.1-sta0` 到 OW1 `RTC-LINK-5G` ch36/80。
- OW1：`br-lan .11`、5G AP、`lan3` 接 Orin；3 个可用 OBSS STA vif `.150/.154/.157`。
- OW4：`OBSS-LOAD` ch11/EHT20；笔记本 USB 为第 4 个 OBSS STA。

> OW4 历史文档写 ch6；2026-12-07 实测为 **ch11**（与 OW2 同信道），以实测为准。

## 3. Orin

| 项 | 值 |
|---|---|
| 系统 | Ubuntu 22.04（Jetson AGX Orin） |
| 有线 | `eno1 192.168.240.20/24` |
| Wi-Fi | `wlP1p1s0 192.168.3.203/24`（管理入口） |
| vLLM | `Qwen2.5-VL-3B-Instruct`，`127.0.0.1:8000`，`--max-num-seqs 1` |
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
  root@192.168.3.203:/tmp/rtc_demo/
```

启动：

```sh
cd /tmp/rtc_demo
PYTHONPATH=/tmp/rtc_demo/pyav_pkgs:/tmp/rtc_demo \
  python3 rtc_gateway_orin.py --iface eno1 \
  --laptop-mac 40:c2:ba:52:70:95 \
  --model qwen2.5-vl-3b-instruct \
  --ledger /tmp/rtc_gateway_ledger.jsonl
```

### 4.2 反馈 agent

```sh
# OpenWrt SDK 交叉编译
aarch64-openwrt-linux-musl-gcc -O2 -static -o rtc_fb_agent fleet/rtc_fb_agent.c
```

部署/启动见 [OW2_AP_FEEDBACK.md](OW2_AP_FEEDBACK.md)；`fleet/start_fb_agent.sh` 可启停。

### 4.3 OBSS 工具

`fleet/obss_tools.c` + `fleet/build_obss_tools.sh` 生成 aarch64 的 `udp_rate/tcp_rate/tcp_sink`：

```sh
wsl -d Ubuntu -- bash "/mnt/d/Desktop/RTC over Wi-Fi/fleet/build_obss_tools.sh"
```

- 输出复制到 `backups/`（Git 忽略），再部署到 OW1/OW4 `/tmp`。
- `udp_rate -n N` 表示每周期 N 包，总速率不变；不要把它实现成“N 倍速率”。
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
