# 01 系统架构

**最后更新：2026-12-07（拓扑纠错）**

> **先读 [11_topology_correction.md](11_topology_correction.md)。** 本文区分三种状态：**T2 当前实测单跳**、**T1 归档实验数据两跳**、**T0 目标单跳**。不要把 T1 写成“当前”，也不要把 T2 写成“OW2 5G 回程”。

## 1. 真机拓扑

### 1.1 T2：当前实测拓扑（2026-12-07 纠错后）

```mermaid
flowchart LR
    L["笔记本<br/>192.168.240.10<br/>RTC 客户端"]
    O3["OW3<br/>br-lan 192.168.240.13<br/>2.4G STA"]
    O2["OW2<br/>br-lan 192.168.240.12<br/>2.4G AP"]
    O1["OW1<br/>br-lan 192.168.240.11<br/>5G AP + OBSS STA"]
    OR["Orin<br/>192.168.240.20<br/>vLLM + RTC 网关"]
    O4["OW4<br/>OBSS-LOAD AP<br/>192.168.2.1"]

    L ---|"有线 1G<br/>笔记本 ↔ OW3 lan2"| O3
    O3 -->|"2.4G ch11 EHT20<br/>唯一无线跳"| O2
    O2 ---|"有线 1G<br/>OW2 lan2 ↔ OW1 lan2"| O1
    O1 ---|"有线 1G<br/>OW1 lan3 ↔ Orin eno1"| OR
    O4 -.->|"2.4G ch11 OBSS<br/>竞争，不是 RTC 数据"| O2
    O1 -.->|"2.4G ch11 OBSS STA<br/>.150/.154/.157"| O4
    L -.->|"USB WLAN 3<br/>192.168.2.126<br/>只做 OBSS"| O4
```

- OW3 的 2.4G STA 是**唯一 RTC 无线跳**；OW3 同时也是上行 `wifi_dscp` 反馈点。
- OW2 是 2.4G AP；T2 中通过 `lan2` 有线接 OW1。OW2 的 `phy0.1-sta0` 仍关联 OW1 5G AP，但**没有桥进 `br-lan`、没有 IP、没有承载 RTC 数据**。
- OW1 是 T2 的有线转接节点（`lan2`↔`lan3`）；5G AP 仍开着但不承载 RTC 数据。OW1 还提供 3 个 OBSS STA vif（`.150/.154/.157`）。
- OW4 是同信道 2.4G OBSS AP；`lan3` 无载波，只通过空口参与 OBSS。笔记本 USB 网卡是第 4 个 OBSS STA。
- Orin 接 OW1 `lan3`，跑 vLLM + RTC 网关；Orin 另有 Wi-Fi `192.168.3.203` 供管理和实验控制。

**T2 端口/载波事实：**

| 设备 | 端口 | 状态 | 对端 |
|---|---|---|---|
| 笔记本 | 有线 | 1 Gbps，`.10` | OW3 `lan2` |
| OW3 | `lan2` | carrier 1，1000 Mbps | 笔记本 |
| OW3 | `phy0.0-sta0` | `RTC-LINK-24`，ch11/20 MHz | OW2 `phy0.0-ap0` |
| OW2 | `lan2` | carrier 1，1000 Mbps | OW1 `lan2` |
| OW2 | `lan3` | carrier 0 | 未接 |
| OW2 | `phy0.1-sta0` | `RTC-LINK-5G`，ch36/80 MHz；**无 master、无 IP** | OW1 5G AP（仅关联） |
| OW1 | `lan2` | carrier 1，1000 Mbps | OW2 `lan2` |
| OW1 | `lan3` | carrier 1，1000 Mbps | Orin `eno1` |
| OW4 | `lan3` | carrier 0 | 未接 |
| Orin | `eno1` | 1000 Mbps full，`.20` | OW1 `lan3` |

### 1.2 T1：归档实验数据所属拓扑（2026-12-07 数据）

```mermaid
flowchart LR
    L["笔记本<br/>192.168.240.10"]
    O3["OW3<br/>2.4G STA<br/>192.168.240.13"]
    O2["OW2<br/>2.4G AP + 5G STA<br/>192.168.240.12"]
    O1["OW1<br/>5G AP<br/>192.168.240.11"]
    OR["Orin<br/>192.168.240.20"]
    O4["OW4<br/>OBSS-LOAD AP<br/>192.168.2.1"]

    L ---|"有线 1G"| O3
    O3 -->|"2.4G ch11"| O2
    O2 -->|"5G ch36 VHT80<br/>OW2 5G STA ↔ OW1 5G AP"| O1
    O1 ---|"有线 lan3"| OR
    O1 ---|"有线 lan2 ↔ OW4 lan3<br/>审计时存在，逐次实验待核实"| O4
    O4 -.->|"2.4G ch11 OBSS"| O2
    L -.->|"USB WLAN 3<br/>192.168.2.126"| O4
```

- T1 是**两跳无线**：OW3→OW2 2.4G，OW2→OW1 5G。
- OW2 `lan3` 未接；OW2 用 5G STA 回 OW1，5G STA 当时被桥进 `br-lan`。
- OW1 `lan2` 在审计时接 OW4 `lan3`，OW4 的 LAN 被桥进 RTC `br-lan`；这不是视频必经路径，但会造成广播/ARP 泄漏和 OBSS 隔离性下降。
- **归档的 30 s、500 s、100 题、FEC 对照数据都属于 T1**，不是 T2，也不是单跳。
- T1 的逐次实验接线状态没有完整日志；OW4 有线桥接的精确起止时间**待核实**。

### 1.3 T0：目标单跳拓扑

```text
笔记本 --有线--> OW3 --2.4G--> OW2 --有线--> OW1 --有线--> Orin
```

T0 与 T2 的数据路径相同；T2 已接近 T0，但**尚未在 T2 上重跑基线**。T0 的额外要求：OW2 5G STA 不桥接、OW4 不接 RTC `br-lan`、只保留 OW3↔OW2 的 2.4G 无线跳、所有实验记录 `carrier`/`brctl show` 证据。

> `AB_TRANSPORT_REMOVAL_PLAN.md`/`OBSS_OW4.md` 里的 2026-12-03 拓扑更新属于历史；当前以本文件和 [11](11_topology_correction.md) 为准。

## 2. 硬件角色

| 节点 | 型号/系统 | 角色 | 关键配置 |
|---|---|---|---|
| 笔记本 | Windows + Realtek 有线 + USB MediaTek WLAN | RTC 客户端/管理 | 有线 `192.168.240.10`；USB `WLAN 3` 做 OBSS |
| OW3 | BPI-R4，OpenWrt 24.10，6.6.73，mt7996e | 2.4G STA / 终端侧桥 / 上行反馈 | 合并内核 `mac80211.ko`，`wifi_dscp`；`lan2` 接笔记本 |
| OW2 | BPI-R4，OpenWrt 24.10 官方 | 2.4G AP；T2 有线 `lan2` 接 OW1；T1 5G STA 接 OW1 | 官方固件，不修改；2.4G `RTC-LINK-24` ch11/EHT20 |
| OW1 | BPI-R4，OpenWrt 24.10，6.6.73 | T2 有线转接 + 5G AP（空载）+ OBSS STA；T1 5G AP 数据回程 | 合并内核；3 个可用 STA vif；策略路由 |
| OW4 | BPI-R4，OpenWrt 24.10 | 2.4G OBSS AP | `OBSS-LOAD` ch11/EHT20，AP `192.168.2.1`，管理 `br-lan` `192.168.1.1` |
| Orin | Jetson AGX Orin，Ubuntu 22.04 | vLLM + RTC 网关 | Qwen2.5-VL-3B，vLLM `127.0.0.1:8000`，网关 `eno1` |

## 3. 软件模块

### 3.1 客户端（笔记本）

`fleet/rtc_camera_client.py`：

- 读视频/摄像头 → H.264 编码 → `0x88B5` 分片；
- 发送问题 `0x88B6`，接收回答，发应用 ACK `0x88B8`；
- 接收 OW3 MAC 事件（UDP 9999）和网关视频 ACK `0x88B7`；
- `--fixed-fec` 固定 10+1；默认动态 FEC；
- `--no-fec` 关闭 FEC；
- `--iface` 是**笔记本有线口**，不是 Wi-Fi 网卡。

### 3.2 网关（Orin）

`fleet/rtc_gateway_orin.py`：

- AF_PACKET 绑定 `eno1`；
- H.264 重组/解码；FEC 单缺片恢复；
- 调 vLLM，流式回答；
- `ReliableBuffer` 维护回答 chunk，应用 ACK/RTO；
- 消费 OW2 AP MAC 反馈（role=3），做 AP 入队/出队/ACK/drop 处理和立即重传；
- 视频 ACK/FrameAck 回客户端。

### 3.3 反馈 agent（OW1/OW3/OW2）

`fleet/rtc_fb_agent.c`：

- 读 `/sys/kernel/debug/tracing/trace_pipe` 的 `mac80211:wifi_dscp`；
- `skb→tag` 关联 ACK；
- UDP 44 B 事件；
- `--role ow3|ow1_5g|ow2_ap`、`--filter1/2`、`--iface`；
- 角色写入 `reserved`，Python 用 `rtc_fb_events.py` 解析。

### 3.4 协议

`fleet/rtc_proto.py`：

- EtherType：`0x88B5` 视频、`0x88B6` 问答、`0x88B7` 控制/ACK、`0x88B8` 应用 ACK；
- RTCP 头：magic/ver/type/tag/t_send；
- 视频/问题/回答/ACK/组位图/FrameAck/FEC 结构；
- tag 在 Ethernet 后偏移 6（整帧 20），内核 tracepoint 读它。

### 3.5 仿真

- `wifi-mixed-traffic`，802.11be 5GHz 20MHz，A/B 模板 `traffic-baseline.toml` / `traffic-l2-native.toml`；
- L2 使用 `PacketSocket`/自定义 EtherType，背景仍 IP；
- 仿真结果与设计见 [SIM_DEV_L2_ALIGNMENT.md](SIM_DEV_L2_ALIGNMENT.md)、[PROJECT_DELIVERY_2026-12-04.md](PROJECT_DELIVERY_2026-12-04.md)。

## 4. 数据流

### 4.1 T2 视频上行

```text
笔记本编码 AU
  → P.video_frag() 0x88B5 分片
  → 笔记本有线口 .10
  → OW3 lan2 → OW3 br-lan
  → OW3 phy0.0-sta0（2.4G STA，唯一无线跳）
  → OW2 phy0.0-ap0（2.4G AP）
  → OW2 br-lan → OW2 lan2（有线 1G）
  → OW1 lan2 → OW1 br-lan → OW1 lan3（有线 1G）
  → Orin eno1
  → gateway 重组 → FEC 恢复 → H.264 解码
  → 0x88B7 bitmap/FrameAck → 原路回客户端
```

### 4.2 T2 文本

```text
问题 0x88B6 上行：与视频上行同路径
回答 chunk 0x88B6 下行：与视频 ACK 下行同路径
应用 ACK 0x88B8 上行：与问题上行同路径
OW2 AP 的 TX 反馈（ENQ/DEQ/ACK/drop）→ Orin，触发/抑制重传（未部署）
```

### 4.3 T1 数据流（仅用于解释归档数据）

```text
视频/问题上行：
  笔记本 → OW3 → 2.4G → OW2 → 5G → OW1 → 有线 → Orin

回答/视频 ACK 下行：
  Orin → 有线 → OW1 → 5G → OW2 → 2.4G → OW3 → 笔记本
```

T1 的 5G 段是 `OW2 5G STA ↔ OW1 5G AP`；OW2 是二层转发节点，不是 RTC 端点。

### 4.4 三种 ACK

| 名称 | 层 | 谁产生 | 谁消费 | 含义 |
|---|---|---|---|---|
| Wi-Fi MAC ACK | 802.11 MAC | 接收 MPDU 的 Wi-Fi 设备 | 发送端驱动/`wifi_dscp` | 单个 MPDU 在**这一跳**被 MAC 收到；不是端到端 |
| 视频位图/FrameAck `0x88B7` | RTC L2 | Orin 网关 | 笔记本客户端 | 网关收到哪些分片/整帧是否完成；用于 FEC/RTX |
| 应用 ACK `0x88B8` | RTC L2 | 笔记本客户端 | Orin 网关 | 回答 chunk 已被客户端应用层收到；用于 `ReliableBuffer` |

**T2 MAC ACK 归属：**

- 视频/问题上行最后一跳：OW3 2.4G STA → OW2 2.4G AP；MAC ACK 在 OW3。
- 回答下行最后一跳：OW2 2.4G AP → OW3 2.4G STA；MAC ACK 在 OW2（未部署 tracepoint）。
- OW1 5G AP 不在 T2 数据路径；它的 MAC 事件不是 T2 的最后一跳。

**T1 MAC ACK 归属：**

- 视频/问题上行最后一跳：OW3。
- 回答下行第一跳：OW1 5G AP → OW2 5G STA；OW1 5G ACK 不是最后一跳。
- 回答下行最后一跳：OW2 2.4G AP → OW3；OW2 未部署 tracepoint。

## 5. 关键设计边界

- OW2 不是本项目可改的 AP：官方固件没有 AP 侧 tracepoint，也不能做 TC/queue/EDCA 调度；`OW2_AP_FEEDBACK.md` 的反馈方案需要额外内核/模块，当前未真机部署。
- T2 是 2.4G 单无线跳；T1 是 2.4G + 5G 两跳；仿真为 5G 单跳、AI server 在 AP。三者不能直接数值等价。
- 真机 MTU 1500、视频 payload 1400；仿真 L2 最大 2296。
- 视频 FEC 当前是同一 XOR 多副本；接收端每组只补 1 片。
- 归档 100 题长跑 `video_mac_* = 0`，没有实际使用 MAC 快路径；结果靠 `0x88B7` 位图 + 应用 ACK/RTO。
- 48.66% 是网关重组完成率，含 874 个 `decoded=false`；可用解码帧率 41.67%。详见 [11](11_topology_correction.md) 和 [06](06_experiment_results.md)。

## 6. 关联文档

- **拓扑唯一事实源：[11_topology_correction.md](11_topology_correction.md)**
- 代码细节：[03_code_guide.md](03_code_guide.md)
- 环境/IP：[02_environment.md](02_environment.md)
- 实验设计：[05_experiment_design.md](05_experiment_design.md)
- 已知问题：[07_issues_and_solutions.md](07_issues_and_solutions.md)
- 新 AI 交接：[10_handoff.md](10_handoff.md)
