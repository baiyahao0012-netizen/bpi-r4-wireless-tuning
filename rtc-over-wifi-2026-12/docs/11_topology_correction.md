# 11 网络拓扑纠错（唯一事实源）

**纠错日期：2026-12-07**
**适用范围：`D:\Desktop\AI 辅助对话\rtc-over-wifi-2026-12\` 及其 Git 归档**

> 本文件是拓扑的唯一事实源。任何 AI/人需要描述测试床、解释实验结果、设计新实验或修改反馈代码时，必须先读本文件，再读 [01_architecture.md](01_architecture.md) 和 [10_handoff.md](10_handoff.md)。
>
> 本文件同时区分三种状态：**T2 当前实测拓扑**、**T1 归档实验数据所属拓扑**、**T0 目标单跳拓扑**。三者不能混写。

---

## 1. 结论摘要

1. **当前测试床（T2）是单跳 2.4G 数据路径**：

   ```text
   笔记本 --有线--> OW3 --2.4G ch11--> OW2 --有线 lan2--> OW1 --有线 lan3--> Orin
   ```

   OW2 的 5G STA 仍然关联到 OW1，但**没有桥进 `br-lan`、没有 IP、没有承载 RTC 数据**。OW4 的 `lan3` 没有载波，OW4 只作为 2.4G OBSS AP。

2. **归档的 2026-12-07 实验数据（30 s 冒烟、500 s 100 题、FEC 对照）不是在 T2 上跑的**。这些数据属于 **T1**：

   ```text
   笔记本 --有线--> OW3 --2.4G--> OW2 --5G--> OW1 --有线--> Orin
   ```

   T1 是**两跳无线**（OW3→OW2 2.4G，OW2→OW1 5G），并且审计时 OW1 `lan2` 还接过 OW4 `lan3`，OW4 的 LAN 被桥进 RTC 二层域。T1 的逐次实验接线状态没有完整日志，OW4 有线桥接的精确起止时间**待核实**；但“OW2 `lan3` 未接、OW2 用 5G STA 回 OW1”有明确的接口/MAC 证据。

3. **T0 是目标单跳拓扑**，与 T2 的数据路径相同；T2 已经接近 T0，但**尚未在 T2 上重跑基线**。因此：

   - 不能把 T1 的 48.66%、12.19 fps、17.9 fps、0.03× 正常点当作 T2/单跳结论；
   - 不能把 T1 数据与 ns-3 单跳仿真直接做数值对比；
   - 不能把“OW1 5G MAC ACK”当作 T2 的最后一跳反馈；
   - 不能把“OW2 5G STA 回程”写进 T2 的数据流。

4. **原有文档的核心错误**是把 T1 写成“当前实际数据路径”，并在部分文档中把 OW2/OW1/OW3 的端口写成 `LAN1`、把 OW2 写成“5G STA 回 OW1”、把 OW4 写成“只提供空口 OBSS”。实际端口、载波和桥表与这些描述不一致。

5. **归档长跑中 MAC 反馈并未生效**：`obss003_full_100.json` 的 `video_mac_acked/failed/dropped/retx_frags` 全部为 0；`full100_gw.jsonl` 中没有 `ap_mac`/`mac5g` 事件。归档结果实际上是**应用层位图 ACK + 应用 ACK/RTO** 的结果，不是“两级 MAC ACK”的结果。OW2 AP 反馈代码仍未真机部署。

---

## 2. 核查方法与证据

### 2.1 核查时间与方式

- 时间：2026-12-07。
- 方式：只读检查笔记本、OW1、OW2、OW3、OW4、Orin 的接口、载波、桥表、MAC 学习、无线关联、IP/路由；不跑性能实验。
- 设备访问：OW1/OW2/OW3/Orin 用测试床 SSH key；OW4 经 OW1 的 2.4G OBSS STA 跳转（`fleet/ow4_jump.py`）。

### 2.2 T2 当前实测证据

| 检查点 | 实测结果 | 说明 |
|---|---|---|
| 笔记本有线 | `192.168.240.10/24`，Realtek 1 Gbps，MAC `40:c2:ba:52:70:95` | RTC 客户端从有线口发帧 |
| 笔记本 USB | `WLAN 3`，`192.168.2.126/24`，MAC `90:de:80:1c:6a:7a` | 只做第 4 个 OBSS STA，不走 RTC 数据 |
| OW3 `lan2` | `carrier=1`，`speed=1000` | 接笔记本 |
| OW3 `phy0.0-sta0` | SSID `RTC-LINK-24`，2462 MHz，20 MHz，4addr；signal −44 dBm；审计时 RX 206.5 / TX 154.8 Mbit/s | 唯一的 RTC 无线跳 |
| OW2 `lan2` | `carrier=1`，`speed=1000` | 接 OW1 `lan2` |
| OW2 `lan3` | `carrier=0`，`speed=-1` | 未接线 |
| OW2 `phy0.0-ap0` | SSID `RTC-LINK-24`，ch11，20 MHz | 2.4G AP |
| OW2 `phy0.1-sta0` | SSID `RTC-LINK-5G`，5180 MHz，80 MHz；**无 master、无 IP** | 仅关联，未桥接，不在 RTC 数据路径 |
| OW1 `lan2` | `carrier=1`，`speed=1000` | 接 OW2 `lan2` |
| OW1 `lan3` | `carrier=1`，`speed=1000` | 接 Orin `eno1` |
| OW1 `phy0.1-ap0` | SSID `RTC-LINK-5G`，ch36，80 MHz | 仍开着，但 T2 不承载 RTC 数据 |
| OW1 `phy0.0-sta0/4/7` | SSID `OBSS-LOAD`，ch11；IP `.150/.154/.157`；不在 `br-lan` | 3 个实际使用的 OBSS STA vif |
| OW4 `lan3` | `carrier=0` | 当前未接 OW1 |
| OW4 `phy0.0-ap0` | SSID `OBSS-LOAD`，ch11；AP IP `192.168.2.1` | 只做空口 OBSS AP；管理 `br-lan` 是 `192.168.1.1` |
| Orin `eno1` | `1000Mb/s`，`full`，`carrier=1`，`192.168.240.20/24` | RTC 网关 + vLLM 数据面 |
| Orin `wlP1p1s0` | `192.168.3.203/24` | 管理入口 |

### 2.3 T2 的 MAC/桥表证据

- **OW2 `br-lan`**：成员为 `lan2`、`eth1`、`phy0.0-ap0`、`phy0.0-ap0.sta1`、`lan3`、`lan1`；**不包含 `phy0.1-sta0`**。
- **OW2 `br-lan` 的 `lan2` 端口**学到：
  - `22:a7:0e:68:79:40`（OW1 `br-lan` MAC）
  - `36:19:86:e0:1e:ff`（OW3 2.4G STA MAC）
  - `40:c2:ba:52:70:95`（笔记本有线 MAC）
  - `4c:bb:47:4c:5f:34`（Orin `eno1` MAC）
- **OW3 `br-lan` 的 `phy0.0-sta0` 端口**学到：
  - `22:a7:0e:68:79:40`（OW1）
  - `82:33:2c:1c:8c:18`（OW2）
  - `4c:bb:47:4c:5f:34`（Orin）
- **OW3 `br-lan` 的 `lan2` 端口**学到笔记本 `40:c2:ba:52:70:95`。
- **OW1 `br-lan` 的 `lan2` 端口**学到 `36:19:86:e0:1e:ff`（OW3 STA）和 `40:c2:ba:52:70:95`（笔记本）。
- **OW4 `br-lan`** 只有本地 MAC；`lan3` 无载波；没有学到 OW1/OW2/OW3/Orin 的 MAC。

这些表项共同证明：T2 的数据路径是 `OW3 2.4G STA → OW2 2.4G AP → OW2 lan2 有线 → OW1 lan2 → OW1 lan3 有线 → Orin`，**只有一段 2.4G 无线**。

### 2.4 T1 归档实验数据的证据

以下证据来自 2026-12-07 实验后审计（与归档数据同一测试床、同一日期）：

| 检查点 | 实测结果 | 说明 |
|---|---|---|
| OW2 `lan3` | `carrier=0`，`speed=-1`，rx/tx 0 | 有线回程没有接在 `lan3` |
| OW2 `phy0.1-sta0` | 已连 OW1 `RTC-LINK-5G`，链路速率 1300 Mbit/s | 5G STA 是当时的回程 |
| OW2 `br-lan` | 当时包含 `phy0.1-sta0` | 5G STA 被桥进二层 |
| OW1 `lan2` | `carrier=1`，1000 Mbps | 当时接的是 OW4 `lan3` |
| OW1 `lan3` | `carrier=1`，1000 Mbps，rx 516,160 包 | 接 Orin |
| OW1 `br-lan` 的 `lan2` 端口 | 学到 OW4 `br-lan` MAC `aa:3b:72:cc:92:08` | 证明对端是 OW4，不是 OW2 |
| OW4 `lan3` | `carrier=1`，1000 Mbps | 当时接 OW1 `lan2` |
| OW4 `br-lan` | 学到 OW1/OW3/Orin/OW2 的 MAC | OW4 LAN 被桥进 RTC 二层域 |

因此 T1 的实际数据路径是：

```text
笔记本 --有线--> OW3 --2.4G--> OW2 --5G--> OW1 --有线--> Orin
```

并且审计时还存在一条**非数据面的有线桥接**：

```text
OW1 lan2 --有线--> OW4 lan3
```

它把 OW4 的 `br-lan`（管理 `192.168.1.1`，AP `192.168.2.1`）和 OW1 的 `br-lan`（`192.168.240.1`）放进了同一个二层域。这不是 RTC 视频的必经路径，但会带来广播/ARP 泄漏、两个子网同 L2、以及 OBSS 与 RTC 隔离性下降。

**待核实**：T1 的每一次 30 s/500 s 运行是否都处于“OW1 lan2 ↔ OW4 lan3”这条有线桥接上，现有日志没有逐次记录。可以确认的是：OW2 `lan3` 未接、OW2 用 5G STA 回 OW1；OW4 有线桥接在实验后审计时存在。不要把“OW4 有线桥接”写成每一次运行的确定事实，但必须把它列为 T1 的已知混杂因素。

---

## 3. 三种拓扑状态

### 3.1 T2：当前实测拓扑（2026-12-07 纠错后）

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

**T2 的关键点：**

- `OW3 → OW2` 是唯一 RTC 无线跳；`OW2 → OW1 → Orin` 全是有线。
- OW2 `phy0.1-sta0` 仍关联 OW1 5G AP，但**没有 `master br-lan`、没有 IP**；不要把它画成数据回程。
- OW4 `lan3` 无载波；OW4 只通过 2.4G 空口参与 OBSS。
- OW1 的 5G AP 仍开着，但 T2 不承载 RTC 数据；它的 MAC 事件不是 T2 的最后一跳反馈。
- OW1 的 `.150/.154/.157` 是 OBSS STA，不是 RTC 客户端；它们不在 `br-lan`。

### 3.2 T1：归档实验数据所属拓扑（2026-12-07 数据）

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

**T1 的关键点：**

- 两段无线：`OW3→OW2` 2.4G，`OW2→OW1` 5G。
- OW2 `lan3` 没有接；OW2 用 5G STA 回 OW1。
- OW1 `lan2` 在审计时接 OW4 `lan3`；OW4 的 LAN 与 RTC `br-lan` 同 L2。
- OW4 既是 2.4G OBSS AP，又通过有线 LAN 进入 RTC 二层域；这会让“OBSS 是外部干扰”的假设不成立。
- 归档的 30 s、500 s、100 题、FEC 对照数据都属于 T1，不是 T2。

### 3.3 T0：目标单跳拓扑

```text
笔记本 --有线--> OW3 --2.4G--> OW2 --有线--> OW1 --有线--> Orin
```

T0 与 T2 的数据路径相同。T0 的额外要求：

- OW2 5G STA 不桥接、不承载数据（T2 已满足“未桥接”）；
- OW4 不接 RTC `br-lan`（T2 已满足“lan3 无载波”）；
- 只保留 OW3↔OW2 的 2.4G 无线跳；
- OW4 只作为同信道 OBSS AP；
- 所有实验必须记录 `carrier`、`brctl show`、`brctl showmacs` 证据，避免再次把“接线状态”写成假设。

**T2 已接近 T0，但没有在 T2 上重跑过基线。** 因此 T2 是“拓扑已修正、数据未重定基线”的状态。

---

## 4. 设备职责

| 设备 | 正确职责 | 不是 |
|---|---|---|
| 笔记本 | RTC 客户端；H.264 编码、分片、FEC、发送、应用 ACK/重传；有线口 `.10` 是 RTC 数据口；USB `WLAN 3` `.126` 只是 OBSS STA | 不是 Wi-Fi STA 数据端点；RTC 不直接走 USB Wi-Fi |
| OW3 | 2.4G STA + 有线桥；把笔记本有线帧桥到 2.4G；视频/问题上行的最后一跳发送端；`wifi_dscp` 反馈点 | 不是 AP；不是 RTC 网关；不终结 RTC 协议 |
| OW2 | 2.4G AP；T2 中通过 `lan2` 有线接 OW1；T1 中通过 5G STA 接 OW1；官方固件，不改队列/EDCA | 不是 RTC 网关；T2 中 5G STA 不在数据路径；OW2 AP 反馈未部署 |
| OW1 | T2 中有线转接（`lan2`↔`lan3`）+ 5G AP（空载）+ OBSS STA 宿主；T1 中是 5G AP 数据回程 + 有线转接 | 不是 RTC 网关；T2 中 5G AP 不是数据路径；`.150/.154/.157` 不是 RTC 客户端 |
| OW4 | 2.4G OBSS AP，SSID `OBSS-LOAD`，ch11；AP IP `192.168.2.1`；管理 `br-lan` `192.168.1.1` | 不是 RTC AP；T2 中不与 RTC `br-lan` 有线相连；不承载 RTC 数据 |
| Orin | RTC 网关 + vLLM；`eno1` `.20` 是数据面；`wlP1p1s0` `.203` 是管理面 | 不是 Wi-Fi STA；RTC 数据从 `eno1` 进出 |

---

## 5. RTC 数据流方向

### 5.1 T2 视频上行

```text
笔记本 CameraClient
  → 笔记本有线口 .10
  → OW3 lan2 → OW3 br-lan
  → OW3 phy0.0-sta0（2.4G STA，唯一无线跳）
  → OW2 phy0.0-ap0（2.4G AP）
  → OW2 br-lan → OW2 lan2（有线 1G）
  → OW1 lan2 → OW1 br-lan → OW1 lan3（有线 1G）
  → Orin eno1
  → Gateway._on_video → 重组/FEC/解码
```

### 5.2 T2 视频 ACK / FrameAck 下行

```text
Orin Gateway
  → Orin eno1 → OW1 lan3 → OW1 br-lan → OW1 lan2
  → OW2 lan2 → OW2 br-lan → OW2 phy0.0-ap0
  → OW3 phy0.0-sta0 → OW3 br-lan → OW3 lan2
  → 笔记本有线口
```

### 5.3 T2 问题/回答/应用 ACK

- 问题 `0x88B6` 上行：与视频上行同路径。
- 回答 `0x88B6` 下行：与视频 ACK 下行同路径。
- 应用 ACK `0x88B8` 上行：与问题上行同路径。
- 视频位图/FrameAck `0x88B7` 下行：与视频 ACK 下行同路径。

### 5.4 T1 数据流（仅用于解释归档数据）

```text
视频/问题上行：
  笔记本 → OW3 → 2.4G → OW2 → 5G → OW1 → 有线 → Orin

回答/视频 ACK 下行：
  Orin → 有线 → OW1 → 5G → OW2 → 2.4G → OW3 → 笔记本
```

T1 的 5G 段是 `OW2 5G STA ↔ OW1 5G AP`；OW2 是二层转发节点，不是 RTC 端点。

---

## 6. ACK 与反馈语义

### 6.1 三种“ACK”不是一回事

| 名称 | 层 | 谁产生 | 谁消费 | 含义 |
|---|---|---|---|---|
| Wi-Fi MAC ACK | 802.11 MAC | 接收 MPDU 的 Wi-Fi 设备 | 发送端驱动/`wifi_dscp` | 单个 MPDU 在**这一跳**被 MAC 收到；不是端到端 |
| 视频位图/FrameAck `0x88B7` | RTC L2 | Orin 网关 | 笔记本客户端 | 网关收到哪些分片/整帧是否完成；用于 FEC/RTX |
| 应用 ACK `0x88B8` | RTC L2 | 笔记本客户端 | Orin 网关 | 回答 chunk 已被客户端应用层收到；用于 `ReliableBuffer` |

### 6.2 T2 的 MAC ACK 归属

| 方向 | 最后一跳 | MAC ACK 观察点 | 说明 |
|---|---|---|---|
| 视频/问题上行 | OW3 2.4G STA → OW2 2.4G AP | OW3（`wifi_dscp`，若 agent 运行） | OW3 是上行最后一跳发送端 |
| 回答/视频 ACK 下行 | OW2 2.4G AP → OW3 2.4G STA | OW2（需要 OW2 tracepoint，未部署） | OW2 是下行最后一跳发送端 |
| 5G AP | 不在 T2 数据路径 | OW1 5G AP 事件**不是** T2 的最后一跳 | 不要把 OW1 5G ACK 当作 T2 回答送达 |

### 6.3 T1 的 MAC ACK 归属

| 方向 | 跳 | MAC ACK 观察点 | 语义 |
|---|---|---|---|
| 视频/问题上行 | OW3 2.4G STA → OW2 2.4G AP | OW3 | 上行最后一跳 |
| 回答下行 | OW1 5G AP → OW2 5G STA | OW1 5G | **第一跳**，不是最后一跳 |
| 回答下行 | OW2 2.4G AP → OW3 2.4G STA | OW2 | **最后一跳**，但 OW2 未部署 tracepoint |

**关键纠正**：`ReliableBuffer.on_mac_ack(True)` 的注释说“AP ACK means the answer reached the last Wi-Fi hop”。这句话只对 **OW2 2.4G AP** 成立；对 **OW1 5G AP** 不成立。T1 中 OW1 5G ACK 只证明回答到了 OW2 5G STA，不证明到了 OW3/笔记本。

当前代码的 `mac5g` 路径在成功时只增加 `mac5g_acked` 计数，**没有**调用 `on_mac_ack`；失败时会 `retry_now`。因此“当前代码用 OW1 5G ACK 抑制 RTO”这个说法不准确；但注释/未来若把 OW1 5G 成功接入 `on_mac_ack`，就会错误抑制末跳重传。必须按 role/hop 区分。

### 6.4 归档长跑的反馈实况

- `obss003_full_100.json`：
  - `video_mac_acked=0`
  - `video_mac_failed=0`
  - `video_mac_dropped=0`
  - `video_mac_retx_frags=0`
- `full100_gw.jsonl`：没有 `ap_mac`、`mac5g` 事件；只有 `video_frame`、`video_expired`、`frame_ack`、`fec_recover`、`answer`。
- 结论：归档 100 题长跑**没有实际使用 MAC 快路径**；视频修复靠 `0x88B7` 位图，回答可靠发送靠应用 ACK/RTO。`test_ap_feedback.py`/`test_video_mac_feedback.py` 是离线单元测试，不等于真机链路生效。

---

## 7. OBSS 流量与被测链路

### 7.1 T2 的 OBSS

- OW4 是 `OBSS-LOAD` AP，ch11/EHT20，AP IP `192.168.2.1`。
- OW1 的 3 个 STA vif：`phy0.0-sta0` `.150`、`phy0.0-sta4` `.154`、`phy0.0-sta7` `.157`；它们关联 OW4，不在 `br-lan`。
- 笔记本 USB `WLAN 3` `.126` 关联 OW4，是第 4 个 OBSS STA。
- 9 类 OBSS 流由 `fleet/obss_flows.py` 在 OW4（AP 侧 DL/HTTP）和 OW1（STA 侧 UL/TCP）以及笔记本 USB 上生成；总 base 49.512 Mbps，0.03× ≈ 1.485 Mbps。
- OBSS 与 RTC 共享 **ch11 空口时间**；T2 中没有 OW4 有线 LAN 桥接，因此 OBSS 不会经有线进入 RTC 二层域。
- `0.03×` 是 offered load，不是信道利用率；CCA 仍可能 70–86%。

### 7.2 T1 的 OBSS 混杂

- T1 中 OW4 `lan3` 接 OW1 `lan2`，OW4 `br-lan` 与 OW1 `br-lan` 同 L2。
- 笔记本有线 `.10` 和 USB `.126` 因此处在同一广播域；OW4 AP 的广播/ARP 可能经 OW1 `lan2` 进入 RTC 路径。
- OW4 的 AP 客户端（包括 OW1 的 3 个 OBSS STA）与 RTC 子网共享 L2，OBSS 与 RTC 的“外部干扰”隔离性下降。
- 因此 T1 的 OBSS 实验不能声称“OBSS 完全外部、与 RTC 二层隔离”。T2 才具备这个隔离条件。

---

## 8. 仿真拓扑与真机拓扑的区别

| 项 | ns-3 仿真 | T2 真机 | T1 归档数据 |
|---|---|---|---|
| 频段/带宽 | 5 GHz，20 MHz | 2.4 GHz ch11，20 MHz | 2.4 GHz + 5 GHz 两跳 |
| 无线跳数 | 1 | 1（2.4G） | 2（2.4G + 5G） |
| AI server 位置 | AP 内部 | Orin，经 OW1 有线 | Orin，经 OW1 有线 + OW2 5G |
| 背景 STA | 9/18/27/72 | 4 个 OBSS STA | 4 个 OBSS STA + 可能的 OW4 LAN 桥接 |
| L2 最大包 | 2296 B | 1500 B MTU，视频 payload 1400 B | 同 T2 |
| AP 可控性 | 完全可控 | OW2 官方固件，不改队列/EDCA | 同 T2 |
| 反馈 | MAC/TC 事件完整 | OW3 上行可观察；OW2 下行不可观察 | OW1 5G 第一跳可观察；OW2 末跳不可观察 |

**结论**：T2 比 T1 更接近仿真，但仍不是仿真等价：2.4G vs 5G、4 vs 18/27 STA、1500 vs 2296 B、OW2 官方固件。T1 多了一跳 5G，且可能有 OW4 LAN 桥接，不能用于“单跳 2.4G”数值结论。

---

## 9. 原有文档错误清单

| 文档 | 原描述 | 问题 | 纠正 |
|---|---|---|---|
| `docs/01_architecture.md` §1 | “当前实际数据路径（2026-12-07 实测）”画成 `OW2 --5G--> OW1` | 这是 T1，不是 T2 当前；T2 是 `OW2 lan2 --有线--> OW1 lan2` | 改为 T2 主图 + T1 历史图 + T0 目标 |
| `docs/00_project_overview.md` 第 12 行 | “OW2（2.4G AP，另用 5G STA 回 OW1）→ OW1 5G AP” | 把 T1 写成当前主链路 | 改为 T2 当前；T1 只用于解释归档数据 |
| `docs/02_environment.md` §2 | 只写 OW2 5G STA 到 OW1；未写 OW2 `lan2` 有线、`lan3` 无载波、OW4 `lan3` 无载波 | 端口/载波事实缺失，容易被读成 T1 | 增加 T2 端口/载波表，注明 5G STA 未桥接 |
| `docs/05_experiment_design.md` §2.1 | 拓扑写成两跳 | 实验设计未区分 T1 数据与 T2 当前 | 标明归档数据 T1；T2 待重跑 |
| `docs/10_handoff.md` §4 | 当前环境写成两跳 | 新 AI 会继续按 T1 分析 | 改为 T2 当前 + T1 数据警告 |
| `README_NETWORK.md` | `LAN1`、ch6、WDS/4addr、OW2 5G STA 回程 | 与 T2 实际端口/信道/桥接不一致 | 顶部加历史/纠错横幅；增加 T2 实测端口表 |
| `docs/06_experiment_results.md` | 30 s 17.9 fps / 500 s 12.19 fps 未标 T1；把 ACK 与网关完成混比 | 数据属于 T1；17.9 是客户端 ACK，12.19 是网关完成 | 加 T1 横幅；改写为 ACK 率/网关完成率分开 |
| `docs/experiments/EXP-2026-12-07-OBSS003-FULL.md` | 拓扑两跳，未标“非单跳” | 读者会把它当单跳 | 加 T1 标签与“不可作单跳结论” |
| `docs/experiments/EXP-2026-12-07-OBSS003-NORMAL.md` | 同上 | 同上 | 同上 |
| `docs/04_implementation.md` §2/§6 | “100 ms/FrameAck 已完成且已验证”“OW2 AP 反馈代码完成” | 长跑 MAC 事件为 0；OW2 未部署 | 区分“应用位图验证”和“MAC 快路径未验证” |
| `docs/03_code_guide.md` §7 | 数据流写 `OW2/OW1`，未区分 5G/有线 | 代码调用链的拓扑假设不清 | 分 T1/T2 写；标注 MAC ACK 归属 |
| `docs/09_todo.md` P0-1 | 直接问“17.9→12.2” | 前提是 T1 且指标口径不同 | 先做 T2 拓扑复核/重定基线，再谈掉点 |
| `docs/08_technical_decisions.md` §5/§7/§8 | 2.4G/5G、OW2 反馈、正常点条件 | 未说明这些决策是在 T1 下调的 | 加 T1/T2 适用范围和重验条件 |
| `docs/FEC_SELF_EXCITATION_2026-12-07.md` | T1 两跳路径 | 未标 T1 | 顶部加 T1 标签 |
| `docs/OBSS_OW4.md`、`RETX_MECHANISM.md`、`SIM_DEV_L2_ALIGNMENT.md`、`SIM_VS_HW_RETX_COMPARISON.md`、`EXPERIMENT_TRAFFIC_RULES.md` | 2026-12-03 的 ch6/OW3 STA2 有线等 | 历史描述被当成当前 | 顶部加历史/纠错横幅，指向本文件 |
| `docs/PROJECT_DELIVERY_2026-12-04.md`、`FINAL_REPORT_2026-12-04.md`、`WEEKLY_REPORT_2026-12-04.md` | 旧报告中的“当前拓扑/当前结果” | 旧报告不是 T2 单跳 | 顶部加历史报告横幅 |

---

## 10. 对代码理解的影响

### 10.1 发送端/接收端

- `rtc_camera_client.py` 的 `--iface` 是**笔记本有线口**，不是 Wi-Fi 网卡；RTC 帧先到 OW3，再由 OW3 的 2.4G STA 发出。
- `rtc_gateway_orin.py` 的 `--iface eno1` 是 Orin 有线口；网关不直接看到 Wi-Fi MAC ACK，只看到桥接后的 L2 帧。
- OW3/OW2/OW1 是二层桥/转发节点，不终结 RTC 协议；FEC/ACK 状态只在笔记本和 Orin。

### 10.2 MAC 反馈

- `rtc_fb_agent.c --role ow3` 观察的是 OW3 2.4G STA 的 TX；它对应**视频/问题上行**的最后一跳。
- `--role ow1_5g` 观察的是 OW1 5G AP 的 TX；在 T1 是回答下行的**第一跳**，在 T2 不在数据路径。
- `--role ow2_ap` 观察的是 OW2 2.4G AP 的 TX；在 T1/T2 都是回答下行的**最后一跳**，但 OW2 官方固件没有 tracepoint，代码未部署。
- `ReliableBuffer.on_mac_ack(True)` 把任意 MAC ACK 当作“最后一跳成功”；这对 OW2 2.4G 成立，对 OW1 5G 不成立。需要按 role/hop 区分，不能共用一个布尔状态。当前 `mac5g` 成功只计数、不调用 `on_mac_ack`；但注释和未来接入有风险。
- `rtc_gateway_orin.py` 的 `mac5g` 分支和 `_on_ap_mac_event` 分支可能同时收到同一 answer chunk 的两跳事件；T1 下要定义聚合规则（第一跳成功不等于末跳成功；末跳失败应立即重传）。

### 10.3 速率/EDCA

- `ow3_main_rate.sh` 固定的是 OW3 `phy0.0-sta0` 的 2.4G 速率；在 T1/T2 都作用于 2.4G 上行。
- `ow3_edca.sh apply lan2` 作用在 OW3 的笔记本入口；在 T1/T2 都适用，但它只影响 OW3 出口的 TID，不改变 OW2。
- `ow1_obss_policy.sh` 只影响 OW1 的 `.150/.154/.157` OBSS STA 上行；与 RTC 数据路径无关，不能把它当成 RTC 路由修复。
- T1 的 5G 回程速率/队列是额外瓶颈；T2 移除该跳后，原先针对 T1 的 MCS9/EDCA 调参可能不再是“正常点”的必要条件，必须重新做消融。

### 10.4 OBSS

- `obss_flows.py` 假设 OW4 AP `192.168.2.1`、OW1 3 个 STA vif；这在 T2 仍成立。
- T1 中 OW4 LAN 桥接会让 OBSS 与 RTC 同 L2；T2 中 OW4 `lan3` 无载波，OBSS 只竞争空口。
- 不要用 T1 的 CCA/完成率直接推断 T2 的 OBSS 工作点。

---

## 11. 对实验设计与数据分析的影响

### 11.1 必须重新定基线

- T1 的 30 s 17.9 fps、500 s 12.19 fps、48.66% 完成率、0.03× 正常点、三条补偿条件，都是 T1 数据。
- T2 已改为单跳，但**没有 T2 的 30 s/500 s 基线**。在 T2 上重跑之前，不能把 T1 的数字当作“当前测试床”的结果。
- T2 基线应先使用默认配置（不固定 MCS9、不做 EDCA 覆盖、不加载 OBSS 策略路由），再逐个加旋钮做消融；否则无法区分“单跳本身”与“T1 补偿配置”的贡献。

### 11.2 17.9 与 12.19 不是同一指标

- 17.9 fps 来自 `smoke_obss003_edca.json` 的 `video_frames_acked=538` / 30 s；这是**客户端位图 ACK 率**。
- 12.19 fps 来自 `full100_gw.jsonl` 的 `video_frame=6083` / 499 s；这是**网关重组完成率**。
- 两者不能直接相减。应按同一指标比较：
  - 客户端 ACK：30 s 538/751 = 71.6%；500 s 5,873/12,500 = 46.98%；
  - 网关完成：30 s 的 EDCA 网关 ledger 未归档（`smoke_obss003_gw.jsonl` 对应的是 fixed 运行，240 帧/30 s，不能代表 EDCA）；500 s 6,083/12,500 = 48.66%。
- 因此 P0-1 应改写为“T2 单跳基线的长跑稳定性”，而不是“17.9→12.19 的同一指标掉点”。

### 11.3 48.66% 是“重组完成”，不是“可解码/可用”

- `full100_gw.jsonl` 的 6,083 个 `video_frame` 中，`decoded=true` 只有 5,209；`decoded=false` 有 874。
- 可用于模型的解码帧率是 5,209/12,500 = **41.67%**，不是 48.66%。
- 266 个完成帧的 `latency_ms > 100 ms`（最大 545.6 ms），说明网关的 100 ms 定时器有粒度漏洞：帧可以在两次 40 ms 检查之间完成，超过 100 ms 仍被记为完成。
- `video_expired` 6,723 是事件数，唯一 idx 是 6,001；有 722 个重复过期事件；193 个帧同时出现在 `video_frame` 和 `video_expired`。`video_expired` 不能直接当“唯一超时帧数”，`completed + expired` 也不能直接相加做 P95。

### 11.4 frame age 的口径

- 网关 `latency_ms = done - first`，`first` 是**第一个分片到达网关**的时间；它不是采集/编码时间到模型输入的时间。
- 因此 91.22 ms 是“重组窗口”，不是仿真意义的 frame age；跨端时钟/源采集时间戳尚未实现。
- 按唯一帧合并（完成 + 仅超时）P95 是 **130.69 ms**；171.30 ms 是“全部事件”含重复过期/完成超时重叠的 P95，不能当唯一帧口径。
- 在 T1 的两跳链路上，第一个分片到达前的排队时延被排除在外，frame age 会被低估。

### 11.5 仍然有效的结论

- 协议/单元测试/FEC 编解码/单缺片恢复；
- 动态 FEC 自激的**机制**（同一 XOR 多副本、loss 估计取 max、rate=1.0 正反馈）；具体数字属于 T1，需在 T2 复测；
- 404 模型名 bug 及修复；
- OW3/OW1 `wifi_dscp` 内核扩展、OW1 合并内核移植（与拓扑无关）；
- 100/100 回答作为 T1 系统联调结果有效，但不能作为 T2 单跳性能结论；
- 固定 10+1 无 OBSS 626/626 是 T1 结果，作为“FEC 编解码/单跳？不，T1”历史基线保留，不能当 T2 单跳。

### 11.6 必须重跑/重验

- T2 的 30 s 和 500 s 视频基线（默认配置 + 逐项消融）；
- T2 的 100 题应用/时延；
- T2 的 TCP/WebSocket、UDP 视频同条件对照；
- T2 的 OBSS 0.03× 标定与 CCA；
- T2 的固定/动态 FEC；
- OW2 AP 反馈真机部署；
- 严格 frame age（源采集时间戳 + 跨端时钟）；
- 100 ms deadline 的严格判定（完成时间 >100 ms 不得计入完成）。

---

## 12. 需要重新审查的代码/实验

| 文件/实验 | 审查点 |
|---|---|
| `fleet/rtc_camera_client.py` | `--iface` 是有线口；`video_mac_*` 在归档长跑为 0；确认 OW3 agent 是否启动、UDP 9999 是否可达 |
| `fleet/rtc_gateway_orin.py` | `_on_ap_mac_event` 的“last Wi-Fi hop”假设；`mac5g` 与 `ap_mac` 双路事件聚合；T2 中 OW1 5G 不在路径 |
| `fleet/reliable.py` | `on_mac_ack` 的 hop 语义；`mac_rto=600 ms` 是否适合回答 E2E；第一跳 ACK 不应抑制末跳重传 |
| `fleet/rtc_fb_agent.c` | role/filter 与 iface；OW3 归档零事件；OW2 未部署；`skb→tag` 关联是否在目标内核生效 |
| `fleet/ow3_edca.sh` | T2 仍作用在 `lan2`；`tc -s filter` 计数为 0 的原因未查清 |
| `fleet/ow3_main_rate.sh` | T2 默认速率未固定；MCS9 是 T1 补偿，需在 T2 做消融 |
| `fleet/ow1_obss_policy.sh` | 只影响 OBSS STA；不要当 RTC 路由修复 |
| `fleet/obss_flows.py` | T2 中 OW4 `lan3` 无载波；确认 OBSS 只走空口；T1 中 OW4 LAN 桥接混杂 |
| `fleet/sim_metrics.py` | `video_frame` 含 `decoded=false`；`video_expired` 重复；`completed+expired` 重复计数；frame age 是重组时延 |
| `EXP-2026-12-07-OBSS003-FULL` | 标 T1；48.66% 需补 decoded 口径；17.9/12.19 不可同指标比较 |
| `EXP-2026-12-07-OBSS003-NORMAL` | 标 T1；538 是客户端 ACK，不是网关完成 |
| `EXP-2026-12-04-L2-100Q` | 旧协议；拓扑无逐次证据；不能当单跳基线 |

---

## 13. 后续 AI 必须遵守的拓扑认知

1. **先看 `docs/11_topology_correction.md`，再看 `01_architecture.md`/`10_handoff.md`。**
2. 描述当前测试床时，默认写 **T2 单跳**；不要把 OW2 5G STA 写成数据回程。
3. 引用 2026-12-07 的 30 s/500 s/100 题数据时，必须写 **T1 两跳历史数据**；不要写成“当前单跳结果”。
4. 不要用 T1 数据与 ns-3 单跳仿真做数值对比；T2 也只能比趋势，不能直接等价。
5. 不要声称 OW1 5G MAC ACK 是 T2 的最后一跳；T2 的末跳是 OW2 2.4G AP。
6. 不要声称归档长跑使用了 MAC 快路径；`video_mac_* = 0` 是硬证据。
7. 任何新实验前，先记录 `ip link`、`cat /sys/class/net/*/carrier`、`brctl show`、`brctl showmacs`、`iw dev`，并把结果写入实验记录。
8. 不要为了“让拓扑看起来对”而改历史数据；保留 T1 标签和纠错说明。
9. 不要未经核实把 OW4 `lan3` 接回 RTC `br-lan`；T2 的 OBSS 隔离依赖它保持断开。
10. 不要擅自 push；Git 操作遵守 `AGENTS.md` 和 `10_handoff.md`。

---

## 14. 待核实项

- T1 的每一次 30 s/500 s 运行是否都处于“OW1 lan2 ↔ OW4 lan3”有线桥接；现有日志没有逐次记录。
- T1 期间 OW2 5G STA 的实际 TX 速率是否长期为 6 Mbps；审计时 `iw link` 显示 TX 6.0 Mbps（可能为空闲速率），需要带负载复测。
- T2 的 OW2 5G STA 是否会在某些配置下被重新桥接；当前 `brctl show` 不包含它，但配置未持久化。
- OW4 管理 `br-lan` `192.168.1.1` 与 AP `192.168.2.1` 的访问路径；T2 中经 2.4G OBSS 链路，不是有线。
- OW1 `lan2`/`lan3` 与 OW2 `lan2` 的线序/端口标签是否会在下次上电时变化；以 `brctl showmacs` 为准。

---

## 15. 证据文件与复现命令

### 15.1 只读核查命令

OpenWrt 的 BusyBox 可能不支持 `ip -br`，用下面的保守命令：

```sh
# 接口/载波/速率
ip link show
for i in lan1 lan2 lan3 phy0.0-ap0 phy0.1-sta0 br-lan; do
  printf "%s carrier=" "$i"; cat /sys/class/net/$i/carrier 2>/dev/null || echo n/a
  printf "%s speed=" "$i"; cat /sys/class/net/$i/speed 2>/dev/null || echo n/a
done

# 桥与 MAC 学习
brctl show
brctl showmacs br-lan

# 无线关联/速率
iw dev
iw dev phy0.0-sta0 link
iw dev phy0.1-sta0 link
```

### 15.2 关键原始数据

- `obss003_full_100.json`：T1 客户端统计（`frames=12500`、`video_frames_acked=5873`、`video_frames_dropped=4925`、`video_mac_*=0`）。
- `full100_gw.jsonl`：T1 网关 ledger（`video_frame=6083`、`decoded=true 5209`、`video_expired` 事件 6723、唯一 6001、`fec_recover=4303`）。
- `smoke_obss003_edca.json`：T1 30 s EDCA 冒烟（`video_frames_acked=538`、`video_frame_acks=501`）。
- `smoke_obss003_gw.jsonl`：T1 fixed 运行网关 ledger（240 `video_frame`、174 `frame_ack`、545 `video_expired` 事件）；**不要拿它代表 EDCA 运行**。
- `docs/02_environment.md`：设备/IP/端口。
- `docs/06_experiment_results.md`：结果表（已加 T1 标注）。

---

## 16. 变更记录

| 日期 | 变更 |
|---|---|
| 2026-12-07 | 新建本文件；确认 T2 单跳、T1 两跳、T0 目标；修正 00/01/02/03/04/05/06/07/08/09/10/README/README_NETWORK/experiments 的拓扑描述；新增 `docs/12_topology_correction_prompt.md` 和根目录 `AGENTS.md`；拓扑纠错 commit `bccf7ac` |
