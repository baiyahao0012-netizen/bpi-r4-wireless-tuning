# OW4 OBSS 干扰源配置与实测（2026-12-03）

> **历史文档，拓扑已过时。** 本文写于 2026-12-03，描述的是当时的 OW3/OW2/OW1 接线与 ch6；2026-12-07 实际是 T1 两跳（ch11）或 T2 单跳（OW2 lan2 有线回 OW1）。不要按本文的 ch6/OW3 STA2 有线描述配置当前实验。详见 [11_topology_correction.md](11_topology_correction.md)。

> **2026-12-03 拓扑更新（历史）**：当时记录 OW3 的 STA2 网卡改为有线接入 OW2 AP 的 LAN，2.4G 空口不再承载 RTC 数据；OW2 仍是 AP。该描述与 2026-12-07 的 T1（两跳无线）和 T2（单跳 2.4G）都不同，已过时。当前拓扑见 [11_topology_correction.md](11_topology_correction.md)。下文是 2.4G OBSS 的历史配置与实测记录。

## 1. 目的与拓扑

用新接入的 OW4 在 OW2 附近制造 **同信道、重叠覆盖的第二个 BSS**，对 OW2 的 2.4G AP（`RTC-LINK-24`，ch6 / HT20）施加可控 OBSS 干扰。

- OW2：官方固件，`RTC-LINK-24` AP，ch6 / 20 MHz，**不做任何修改**。
- OW4：OpenWrt 24.10，MT7996，2.4G AP `OBSS-LOAD`，ch6 / 20 MHz，独立网段 `192.168.2.0/24`。
- OW1：2.4G radio 作为 OBSS 客户端，关联 `OBSS-LOAD`，通过 HTTP 下载产生下行负载。
- 干扰强度通过负载档位控制；OW4 物理位置离 OW2 很近，实测 OBSS-LOAD 在 OW2 处约 **-9 dBm**。

## 2. OW4 配置

### 2.1 无线

```uci
config wifi-device 'radio0'
	option type 'mac80211'
	option path 'soc/11300000.pcie/pci0000:00/0000:00:00.0/0000:01:00.0'
	option radio '0'
	option band '2g'
	option channel '6'
	option htmode 'HT20'
	option disabled '0'
	option country 'CN'
	option txpower '20'

config wifi-iface 'obss_ap'
	option device 'radio0'
	option network 'obss'
	option mode 'ap'
	option ssid 'OBSS-LOAD'
	option encryption 'psk2'
	option key '<OBSS_WIFI_PASSWORD>'
	option ieee80211w '0'
	option wmm '1'
	option isolate '0'
	option disassoc_low_ack '0'
```

- BSSID：`aa:3b:72:cc:92:0a`
- `radio1`（5G）和 `radio2`（6G）保持 `disabled='1'`，避免影响 RTC 5G 链路。
- `disassoc_low_ack=0`：负载下 OW1 STA 的上行 ACK 会变差，避免 AP 因低 ACK 主动踢站。

### 2.2 网络与隔离

```uci
config interface 'obss'
	option proto 'static'
	option ipaddr '192.168.2.1'
	option netmask '255.255.255.0'

config dhcp 'obss'
	option interface 'obss'
	option start '100'
	option limit '50'
	option leasetime '12h'
```

防火墙新增独立 zone，只允许 AP 本机输入，不允许转发到 LAN/WAN：

```uci
config zone
	option name 'obss'
	option network 'obss'
	option input 'ACCEPT'
	option output 'ACCEPT'
	option forward 'REJECT'
```

> 不加这个 zone 时，`phy0.0-ap0` 不在任何 zone，nft `input` 默认 drop，DHCP Discover 到不了 dnsmasq，STA 拿不到地址。

### 2.3 负载文件

```sh
dd if=/dev/zero of=/www/obss.bin bs=1M count=10
```

uhttpd 监听 `0.0.0.0:80`，OBSS 客户端可从 `http://192.168.2.1/obss.bin` 下载。

## 3. OW1 OBSS 客户端

OW1 2.4G radio 原本禁用。新增 STA：

```uci
config wifi-device 'radio0'
	option band '2g'
	option channel '6'
	option htmode 'HT20'
	option disabled '0'
	option country 'CN'
	option txpower '20'

config wifi-iface 'obss_sta'
	option device 'radio0'
	option network 'obsssta'
	option mode 'sta'
	option ssid 'OBSS-LOAD'
	option encryption 'psk2'
	option key '<OBSS_WIFI_PASSWORD>'
	option ieee80211w '0'
	option wmm '1'

config interface 'obsssta'
	option proto 'dhcp'
	option defaultroute '0'
	option peerdns '0'
	option metric '100'
```

- 接口：`phy0.0-sta0`，MAC `22:a7:0e:68:79:42`
- 关联信号：约 **-47 dBm**
- DHCP 地址：`192.168.2.118/24`
- OW1 5G AP `RTC-LINK-5G` 不受影响；OW2 的 5G STA 仍为 -39 dBm / 780–1053 Mbps。

备份与回滚：

```sh
# 配置前已备份
/etc/config/wireless.bak.obss
/etc/config/network.bak.obss

# 回滚
cp /etc/config/wireless.bak.obss /etc/config/wireless
cp /etc/config/network.bak.obss /etc/config/network
wifi reload
```

## 4. 负载与实测

### 4.1 负载方式

在 OW1 上循环下载（每轮 10 MB）：

```sh
for i in 1 2 3 4 5 6 7 8; do
	wget -q -O /dev/null http://192.168.2.1/obss.bin
done
```

本轮共传输约 **87.7 MB**，持续约 24 s，平均约 **29 Mbps**（2.4G HT20 的实际上限附近）。

### 4.2 OW2 2.4G 信道统计（10 s 窗口）

在 OW2 上读取 `iw dev phy0.0-ap0 survey dump` 的 2437 MHz 项：

| 指标 | 空载 | OBSS 负载 | 变化 |
|---|---:|---:|---:|
| channel active time | 10,006 ms | 10,006 ms | — |
| channel busy time | 5,446 ms (54.4%) | 8,936 ms (89.3%) | **+34.9 pp** |
| channel receive time | 3,916 ms (39.1%) | 8,013 ms (80.1%) | **+41.0 pp** |
| channel BSS receive time | 0 ms | 0 ms | 0 |
| channel transmit time | 33 ms | 29 ms | — |

- `channel BSS receive time` 始终为 0：OW2 的 `RTC-LINK-24` 本身没有业务/客户端，busy 增量来自 **OBSS-LOAD 的下行帧**。
- OW2 扫描到 `OBSS-LOAD`：**-9 dBm**，BSS Load `142/255`，station count 1。
- OW4 AP 侧 station dump（OW1）：
  - tx bytes：10,991,737 → 98,706,579（+87.7 MB）
  - tx retries：525 → 3,433
  - tx failed：535 → 3,443
  - tx bitrate：130 Mbps MCS15；OW1 rx bitrate 43.3 Mbps MCS10

### 4.3 关于 txpower

运行时执行：

```sh
iw dev phy0.0-ap0 set txpower fixed 500
```

`iw dev ... info` 显示 `txpower 5.00 dBm`，但 OW2 扫描到的 OBSS-LOAD 仍为 **-9 dBm**，OW1 关联信号仍为 -46 dBm，说明该驱动/固件没有把运行时 txpower 真正应用到 AP 发射。已恢复为 20 dBm。

> 若要降低干扰强度，优先用 **距离/衰减器**，或在 UCI 里改 `txpower` 后 `wifi reload` 再复测；不要依赖运行时 `iw set txpower`。

## 5. 当前状态与阻塞

- OW4 `OBSS-LOAD` 已起来：ch6 / HT20 / 20 dBm，`192.168.2.1/24`，防火墙 zone `obss`，DHCP 正常。
- OW1 2.4G STA 已关联，`192.168.2.118`，可 ping 通 `192.168.2.1`。
- OW2 5G 链路正常（`RTC-LINK-5G`，-39 dBm）。
- **OW3 的 2.4G STA 当前未关联**：
  - OW2 日志：`36:19:86:e0:1e:ff` 于 2025-02-06 06:49:57 因 inactivity 被 disassociate/deauthenticate，WDS STA 接口已移除。
  - OW2 `phy0.0-ap0 station dump` 为空。
  - `192.168.240.13` 不可达。
  - 因此 `RTC-LINK-24` 的 2.4G 业务链路当前是断的，无法测 OBSS 对 OW3↔OW2 的实际重传/TTFT 影响。
- 需要恢复 OW3：给 OW3 断电重启，或把笔记本网线接回 OW3 后重新拉起 2.4G STA；恢复后再跑 0/20/30 Mbps 档位和 A/B 矩阵。

## 6. 复现命令

```sh
# OW4：确认 AP
iw dev phy0.0-ap0 info
iw dev phy0.0-ap0 station dump

# OW1：确认 STA 与地址
iw dev phy0.0-sta0 link
ip addr show phy0.0-sta0

# OW2：10 s 窗口的信道统计
iw dev phy0.0-ap0 survey dump | grep -A6 '2437 MHz'

# OW1：加载（另开 SSH）
for i in 1 2 3 4 5 6 7 8; do
	wget -q -O /dev/null http://192.168.2.1/obss.bin
done
```
