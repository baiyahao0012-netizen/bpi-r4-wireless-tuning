# RTC over Wi-Fi 项目完整交付文档

> **历史报告（2026-12-04），拓扑待核实。** 本文不是 2026-12-07 的 T1/T2 结论；其中的“当前拓扑/当前结果”不能直接当 T2 单跳。引用前先看 [11_topology_correction.md](11_topology_correction.md)。

**日期**：2026-12-04  
**状态**：阶段交付 / 可复现测试床 + 部分协议对齐 + 明确问题清单  
**代码目录**：`D:\Desktop\RTC over Wi-Fi\fleet`  
**文档目录**：`D:\Desktop\RTC over Wi-Fi\docs`  
**适用对象**：接手分析的另一个 AI / 后续实验执行者

---

## 0. 一页摘要

### 已完成

- 2.4G ch11 / EHT20 测试床恢复：笔记本—OW3 STA—OW2 AP—OW1—Orin。
- OW4 `OBSS-LOAD` 恢复；9 类背景业务脚本化；OW1 3 个可用 STA + 笔记本外插 USB 网卡作为第 4 个 OBSS STA。
- L2 RTC demo：H.264 720p25 / 6 Mbps、Qwen2.5-VL-3B、sample_1 100 题、JPEG q85、最新完整帧。
- TCP/WebSocket 对照组：单条 WebSocket、H.264 AU + JSON、无应用 ACK。
- 旧协议 100 题标定：0.03× 时 L2 ACK 21.33 → 16.95，命中 20→16；0.14× 崩溃到 12.21。
- 协议对齐：100 ms deadline、FrameAck、FEC、组 ACK/RTX、文本 streamId/replyIdx/totalChunks。
- 动态 FEC：按仿真 `WebRTCAdaptivePolicy` 查表实现（`fec_array_webrtc` + `adjust_rtt_array_webrtc`）。

### 当前最重要的问题

1. **完全照仿真的动态 FEC 在 2.4G/1500B 上自激崩溃**：无 OBSS 短测只有 40/243 帧完成，FEC rate 到 1.0（20 数据 + 20 重复 FEC），空口被压垮。
2. **新协议下 0.03× 不再命中 16 fps**：5 题短测 19.89 → 17.88；0.06× 才到 16.69。
3. **字节级仿真格式未实现**：当前是自定义 RTCP 头，不是 `NetworkPacket(4B)+VideoPacket(31B)+DataPacket(8B)`；文本不是 56B 头；ACK/FrameAck 不是仿真 PacketType。
4. **OW2 不改导致 AP 侧 TC/MAC、下行 MAC ACK、EDCA 无法复现**；文本下行只能用应用 ACK/RTO 代理。
5. **5G/9 STA/49.4 Mbps 不可达**：当前 2.4G、4 个 OBSS STA、0.03× 1.485 Mbps。

### 需要下一个 AI 决策的 3 件事

1. FEC 是否改为“独立校验（ULPFEC/RS）+ 非 max 损失过滤 + rate 上限”，还是保留仿真表但限幅？
2. 0.03 还是 0.06？主指标用 ACK fps、网关 fps、帧龄还是 TTFT？
3. 是否值得把 demo 重写成仿真字节级头；FEC digest tag、2296B、文本 MAC 事件三处如何取舍？

---

## 0.1 重要修正：对照臂的定义

之前的表格把“旧协议 L2”放在对照位置，这是不准确的。正确划分是：

| 臂 | 定义 | 说明 |
|---|---|---|
| **L2 实验臂 v1（历史）** | 自定义 0x88B5/0x88B6，200 ms deadline、无 FEC、3 STA | 只是 L2 臂的旧版本，**不是对照** |
| **L2 实验臂 v2（当前）** | 自定义 L2，100 ms、FEC、FrameAck、4 STA | 当前 L2 实验臂 |
| **传统五层栈对照** | 应用 → 传输 → 网络 → 链路 → PHY；当前实现为 **TCP/WebSocket → IP → Wi-Fi → PHY** | 真正的对照组 |
| **UDP/IP 对照（报告口径）** | 应用 → UDP → IP → Wi-Fi → PHY | 报告里有 UDP 臂；当前 demo **尚未实现** |

因此：

- 旧 L2 v1 的 21.33 / 16.95 / 12.21 是 **L2 臂的历史版本数据**，不是对照组。
- 旧 L2 v2 的 19.89 / 17.88 / 16.69 是 **L2 臂的新版本数据**。
- 真正的对照组目前只有 **TCP/WebSocket** 的 0.14× 数据（100 题和 10 题）；**0.03× 的 TCP 对照还没有跑**。
- 如果技术报告要求的是 UDP/IP 对照，那么当前还缺一个 **UDP/IP 实验臂**；需要确认对照到底是 TCP、UDP，还是两者都要。

### 0.1.1 现有对照数据（TCP/WebSocket，0.14×）

| 组 | 网关 fps | TTFT p50 | send_block max | 备注 |
|---|---:|---:|---:|---|
| TCP 无 OBSS（100 题） | 24.93 | 1.37 s | 1.11 s | 吞吐基线 |
| TCP + 0.14×（100 题） | 24.42 | 2.36 s | 2.23 s | 吞吐几乎不掉，HOL 尾部变差 |
| TCP 无 OBSS（10 题） | 24.39 | 0.72 s | 26.8 ms | — |
| TCP + 0.14×（10 题） | 21.67 | 0.76 s | 838 ms | — |

**缺口**：0.03× 下 TCP/WebSocket 对照尚未测；UDP/IP 对照尚未实现。

### 0.1.2 仿真基线（UDP 视频 + TCP 文本）已实现并做 0.03× 短测

已新增：

- `fleet/udp_camera_client.py`：H.264 AU 分片后走 **UDP**（`idx/frag_idx/frag_total + payload`），文本问题/回答走 **WebSocket/TCP**。
- `fleet/udp_gateway_orin.py`：UDP 视频重组 + H.264 解码 + 最新帧；WebSocket/TCP 文本 + vLLM。

短测：5 题 / 约 32 s，2.4G，4 个 OBSS STA：

| 组 | 发送帧 | 网关解码 | 解码率 | 约 fps | TTFT p50 | send_block p50 | 答对/格式 |
|---|---:|---:|---:|---:|---:|---:|---:|
| UDP 视频 + TCP 文本，无 OBSS | 814 | 791 | 97.2% | 24.7 | 0.46 s | 0.8 ms | 3/5，5/5 |
| UDP 视频 + TCP 文本，0.03× | 814 | 724 | 88.9% | 22.6 | 1.49 s | 0.7 ms | 3/5，5/5 |

注意：

- 这是 **纯 UDP 视频**（无应用层 ACK/RTX/FEC）第一版；仿真的 `traffic-baseline.toml` 视频仍是 SparkRTC over UDP，带 ACK/FrameAck/RTX/FEC。因此它更接近“UDP best-effort”对照，而不是完整的 SparkRTC-over-UDP 基线。
- 文本走 WebSocket/TCP，和仿真 `ai-text-transport="websocket"` 一致。
- 0.03× 下 UDP 解码率 97.2% → 88.9%（-8.3 pp），约 24.7 → 22.6 fps；L2 新协议 0.03× 网关约 18.0 fps，但 L2 有 100 ms deadline/FEC/应用 ACK，完成语义不同，不能直接拿绝对 fps 对比。
- TTFT 0.46 → 1.49 s 受 vLLM 冷/热状态影响较大，不能全部归因于网络；需要同状态多跑几次才能下结论。

**下一步**：如果要严格复刻仿真的 UDP 基线，需要在 UDP 视频上补 ACK/FrameAck/RTX/FEC；当前 `udp_camera_client/udp_gateway_orin` 只是“UDP 视频 + TCP 文本”的无反馈版本。

### 0.1.3 如果采用我们的 L2 结果（0.03×）

新协议 L2（100 ms、固定 10+1 FEC、FrameAck、4 STA）5 题/32 s：

| 组 | 发送帧 | ACK/网关帧 | ACK/网关 fps | 相对无 OBSS | dropped | TTFT p50 | 答对/格式 |
|---|---:|---:|---:|---:|---:|---:|---:|
| L2 无 OBSS | 763 | 637 | 19.89 | — | 59 | 1.99 s | 4/5，5/5 |
| L2 + 0.03× | 812 | 572 / 576 | 17.88 / 18.0 | **-10.1%** | 87 | 1.75 s | 3/5，4/5 |

与同短测的 UDP 视频 + TCP 文本对比：

| 组 | 发送 | 完成/解码 | fps | 相对无 OBSS | TTFT p50 |
|---|---:|---:|---:|---:|---:|
| L2 + 0.03×（100 ms deadline） | 812 | 576 网关 | 18.0 | -9.5% | 1.75 s |
| UDP + 0.03×（无 deadline） | 814 | 724 解码 | 22.6 | -8.5% | 1.49 s |

**关键口径问题**：

- L2 有 **100 ms deadline**；UDP 当前没有 deadline，晚到但能解码的帧仍被计入，所以 UDP 的 22.6 fps 偏高。
- 要公平比较，UDP 视频也必须加 100 ms deadline（或只统计 100 ms 内完成的帧）；当前 UDP 结果只能作为“无 deadline 的 best-effort”参考。
- L2 新协议 0.03× 是 **-10.1%**，不是旧协议 100 题 0.03× 的 **-20.5%**（16.95，200 ms、无 FEC、3 STA）。如果目标是 20→16，新 L2 需要 0.06×（16.69）或更高，而不是 0.03×。

---

## 1. 原始需求与约束

### 1.1 目标

在 BPI-R4 三节点 + Orin 上复现仿真技术报告的：

- **L2 RTC-over-MAC**：视频/文本直接走 802.11 链路层，不经 IPv4/UDP/TCP；
- **TCP/WebSocket 对照组**：同样视频/文本走 TCP 原生栈，允许 HOL；
- **OBSS 9 类背景**：同信道、重叠 BSS，双向 UDP/TCP/HTTP 混合业务；
- **四组对比**：L2/TCP × OBSS 开/关；
- 指标：TTFT、ITL、完成率、正确率、视频帧投递率、帧龄、重传、CCA/MAC retry；
- 目标：OBSS 下 L2 相对无干扰下降约 20%（例如 20 → 16 fps）。

### 1.2 用户明确约束/决策

| 约束 | 内容 |
|---|---|
| 数据面 | 笔记本—有线—OW3(2.4G STA)—2.4G—OW2(2.4G AP)—有线—OW1—有线—Orin |
| OBSS AP | 必须是 OW4；OW1 只能做 OW4 的 STA；OW4 不能停用 |
| 频段 | 2.4G ch11 / 20 MHz / EHT20；不切 5G |
| 笔记本 Wi-Fi | 内置网卡不参与打流，只用于上网；外插 USB 网卡可作为 STA |
| OW2 | 官方固件，**不修改** |
| OBSS 规模 | 不能 160 Mbps；标定到 L2 相对无 OBSS 下降 3–5 fps / 20→16 |
| 对照 | TCP/WebSocket 原生栈，不是 UDP/IP 同可靠性 |
| AI 调度 | **不做**（WifiAwareGcc / 调帧率码率 / AI-first MAC/TC quota） |
| EDCA | 后续明确“只做动态 FEC”，EDCA 未做 |
| 测试量 | 后期要求“不必做完整测试，30–60 s 即可”；后又“不必再测 OBSS” |
| 动态 FEC | 最后要求“完全按仿真实现，看看效果并分析原因” |

### 1.3 仿真技术报告基线

| 项 | 仿真 |
|---|---|
| 链路 | 5G ch36 / 20 MHz / 802.11be |
| 背景 | 9 个背景 STA，1× 合计 49.512 Mbps |
| 视频 | H.264 720p25 / 6 Mbps / GOP |
| 视频 deadline | `rtc-ddl-ms = 100` |
| L2 包长 | `l2-max-packet = 2296` |
| SparkRTC 头 | `NetworkPacket(4B) + VideoPacket(31B) + DataPacket(8B)` |
| FEC/反馈 | FEC + ACK + FrameAck + RTX；`WebRTCAdaptivePolicy` |
| 文本 | 0x88B6，56B 头（streamId/totalChunks）；v2 本地 MAC/TC 事件补发，无 NACK/RTO |
| AP 侧 | fq-codel / quota / fcfs / EDCA / TC |
| 指标 | TTFT、ITL、完成率、正确率、视频帧投递率 |

---

## 2. 测试床

### 2.1 拓扑

```text
主链路：
笔记本 —有线— OW3(2.4G STA) —2.4G ch11— OW2(2.4G AP) —有线— OW1 —有线— Orin

OBSS：
OW1 的 3 个可用 STA vif（.150/.154/.157） —2.4G ch11— OW4 OBSS-LOAD
+ 笔记本外插 USB 网卡（第 4 个 OBSS STA） —2.4G— OW4 OBSS-LOAD
```

### 2.2 节点/地址

| 节点 | 地址 | 角色 |
|---|---|---|
| 笔记本有线 | 192.168.240.10 | RTC 客户端 / 管理 |
| OW1 | 192.168.240.11 | 主链路 AP 侧 + OBSS STA |
| OW2 | 192.168.240.12 | 主链路 2.4G AP（官方固件，不改） |
| OW3 | 192.168.240.13 | 主链路 2.4G STA（7 个 vif，3 个可用） |
| Orin | 192.168.3.203 / 192.168.240.20 | vLLM + RTC 网关 |
| OW4 | 192.168.2.1 | OBSS AP `OBSS-LOAD`，ch11/EHT20 |
| 笔记本外插 STA | 192.168.2.126 | 第 4 个 OBSS STA（MediaTek USB，`WLAN 3`） |

### 2.3 固定参数

| 项 | 值 |
|---|---|
| 视频 | H.264 libx264，1280×720，25 fps，目标 6 Mbps，GOP 50，zerolatency |
| 模型 | Qwen2.5-VL-3B-Instruct，vLLM，JPEG q85，最新完整帧 |
| 数据 | `dataset_ref/sample_1` 100 题，约每 5 s 一题，500 s |
| L2 EtherType | 0x88B5 视频/控制，0x88B6 文本，0x88B7/0x88B8 为 demo 自定义 |
| 主链路 MAC | 笔记本有线 `40:c2:ba:52:70:95`，Orin `4c:bb:47:4c:5f:34` |
| OBSS 规模 | 0.03×，9 类合计 **1.485 Mbps**，4 个 OBSS STA |
| 帧大小 | Ethernet 1500B，视频 payload 1400B；不是仿真 2296B |

### 2.4 关键修复

1. **rtc_guard**：OW1/OW3 遗留 nft bridge 规则只放行 0x88B5–0x88B8，ARP/TCP 全丢。L2 组恢复，TCP 组删除。这是早期“RTC 能通、ping/TCP 不通”的根因。
2. **OW1 路由**：到 `192.168.2.0/24` 的源地址策略路由；默认路由曾指向 `phy0.0-sta2` 导致 ARP 失败，改到 `sta0` 后恢复。
3. **3/7 STA**：7 个 STA 关联，只有 sta0/4/7 能过单播；其余 4 个关联但 100% 丢包。
4. **外插网卡**：MediaTek Wi-Fi 6/6E USB，可做 2.4G STA；**看不到 OW1 5G AP**，所以 5G 主链路不可行。

---

## 3. 已完成工作

### 3.1 基础设施与工具

- `fleet/obss_flows.py`：9 类 OBSS 比例、倍率、4 STA、启动/停止/status/CCA。
- `fleet/laptop_obss_sta.py`：笔记本外插网卡的 DL/UL 各 0.3 Mbps 流量。
- `fleet/mac_probe.py`：OW2/OW3/OW4 的 tx retry/failed/CCA 采样。
- `fleet/run_matrix.py`：四组矩阵、probe、ledger 回收。
- `fleet/tcp_camera_client.py` / `tcp_gateway_orin.py`：TCP/WebSocket 对照。
- `fleet/webrtc_fec_table.py`：仿真 FEC 表 + 公式。

### 3.2 OBSS 9 类

按报告 1.3 节：

| 类 | 方向/协议 | 1× | 0.03× |
|---|---|---:|---:|
| 视频通话 | 双向 UDP | 2 Mbps/方向 | 0.06 Mbps/方向 |
| 在线游戏 | 双向 UDP | 128 Kbps/方向 | 0.00384 Mbps/方向 |
| 下行视频 | 下行 UDP | 10 Mbps | 0.3 Mbps |
| 上行视频 | 上行 UDP | 10 Mbps | 0.3 Mbps |
| 文件上传 | 上行 TCP | 4 Mbps | 0.12 Mbps |
| 邮件 | 双向 TCP | 128 Kbps/方向 | 0.00384 Mbps/方向 |
| 网页 | 下行 HTTP | 1 Mbps | 0.03 Mbps |
| 后台上传 | 上行 UDP | 10 Mbps | 0.3 Mbps |
| 后台下载 | 下行 UDP | 10 Mbps | 0.3 Mbps |

- 0.03× 总 offered = **1.485 Mbps**。
- 4 个 OBSS STA：OW1 sta0/4/7 + 笔记本外插网卡。
- 扫档：0.02×–0.14×；0.04× 以上 dropped 急升、重传反而下降（机制从修复转为放弃）。

### 3.3 L2 RTC demo

- 视频：H.264，25 fps，720p，6 Mbps，GOP 50，无 B 帧。
- 发送：0x88B5 分片，每片 1400B；视频帧位图 ACK（0x88B7）。
- 文本：0x88B6 问题/回答；0x88B8 累积 ACK + 32 位位图。
- 网关：H.264 解码、JPEG q85、vLLM、最新完整帧。
- 指标：TTFT、ITL、完成率、正确率、帧投递、重传分片、帧龄。

### 3.4 TCP/WebSocket 对照

- 单条 WebSocket；客户端发送 `idx/pts + H.264 AU`，问题 JSON；网关流式返回 JSON chunk。
- TCP 负责可靠/有序；无应用 ACK、无位图、无选择性重传；允许 HOL。
- 结果：吞吐几乎不掉，但 `send_block` 和 TTFT 尾部明显变差。

### 3.5 协议对齐

| 项 | 状态 |
|---|---|
| 视频 deadline 200 → **100 ms** | 已完成 |
| FrameAck（解码后帧级 ACK） | 已完成 |
| FrameAck 完成确认/晚到救回 dropped | 已完成 |
| FEC XOR（每 10 数据 + 1 校验） | 已完成 |
| FEC 可变 group：`start_idx/data_count` | 已完成 |
| 组 ACK：`group_id/last_pkt_id/frag_total/bitmap` | 已完成 |
| 组级 RTX | 已完成（默认开） |
| 文本 `streamId/replyIdx/totalChunks` | 已完成（语义级，不是 56B 字节级） |
| 动态 FEC：仿真 `WebRTCAdaptivePolicy` 查表 | 已完成，但实测崩溃（见第 5 节） |
| EDCA 映射 | 未做 |
| 56B 文本头 / NetworkPacket/VideoPacket/DataPacket 字节级 | 未做 |
| 2296B L2 包 | 未做 |

### 3.6 动态 FEC 的完整仿真实现

- 从仿真提取：
  - `fec_array_webrtc[16269]`
  - `adjust_rtt_array_webrtc[100]`
- 文件：`fleet/webrtc_fec_table.py`
- 公式：
  - `loss_index = round(loss/0.01)`（0–50%）
  - `group_index = (round((group_size-5)/5)*5+5 - 5)/5`
  - `bitrate_index = round(bitrate-2)`（2–30 Mbps）
  - `rate = fec_array[loss_idx*319 + group_idx*29 + bitrate_idx] / group_size`
  - `rate *= adjust_rtt[rtt_ms]/100`
  - `fec_count = round(group_size * rate)`
- 损失过滤：1 s 短窗聚合，10 s 长窗取 **max**（照仿真 `WebRtcLossFilter`）。
- 受 Ethernet 1500B 限制，group size 上限从仿真 48 降到 **28**。

---

## 4. 测试方法与结果

### 4.1 旧协议 100 题（2.4G/3 STA/200 ms/无 FEC）

| 组 | ACK fps | 网关 fps | 备注 |
|---|---:|---:|---|
| L2 无 OBSS | 21.33 | 22.49 | 基线 |
| L2 + 0.02× | 19.15 | 21.41 | 偏轻 |
| **L2 + 0.03×** | **16.95** | **19.21** | 命中 20→16 |
| L2 + 0.04× | 14.86 | 17.20 | 偏强 |
| L2 + 0.06× | 14.88 | 17.79 | — |
| L2 + 0.08× | 13.23 | 16.61 | — |
| L2 + 0.14× | 12.21 | 14.67 | 崩溃点，dropped 6087/12500 |
| TCP 无 OBSS | — | 24.93 | — |
| TCP + 0.14× | — | 24.42 | TTFT p50 2.36 s；send_block max 2.23 s |

- 0.03× 是“MAC 修复仍在工作”的膝点：重传 8704、dropped 3900、网关完成率 76.8%。
- 0.14× 重传反而降到 3813，说明帧在 deadline 内等不到补片，机制已放弃。
- 10 题 0.14× 四组：L2 ACK 19.71→16.61；TCP 24.39→21.67，send_block max 838 ms。

### 4.2 新协议短测（100 ms/FEC/FrameAck/4 STA）5 题/32 s

| 组 | 发送帧 | FrameAck/ACK fps | 网关 fps | FEC 包 | 备注 |
|---|---:|---:|---:|---:|---|
| L2 无 OBSS | 763 | 19.89 | 19.89 | 2039 | 固定 10+1 |
| L2 + 0.03× | 812 | 17.88 | 18.0 | 2172 | 固定 10+1 |
| L2 + 0.06× | 725 | 16.69 | 16.7 | 1939 | 固定 10+1 |

- 新协议下 0.03× 只有 **17.88**，不是旧口径的 16.95；0.06× 才到 16.69。
- 原因：100 ms deadline + FEC 开销 + 4 个 OBSS STA + FrameAck 完成口径变化。

### 4.3 仿真完整动态 FEC（无 OBSS，2 题/12 s）

| 配置 | 发送帧 | ACK/FrameAck | dropped | FEC 包 | 现象 |
|---|---:|---:|---:|---:|---|
| 固定 10+1（之前） | 301 | 228 | 73 | 822 | 能跑 |
| **仿真完整动态 FEC** | 243 | **40** | **138** | **4805** | 崩溃 |

时间线：

```text
(group=20, rate=1.0, count=20)
(group=19, rate=1.0, count=19)
...
```

即 **100% FEC 开销**，网关大量 `video_expired`。

### 4.4 关键结论

1. 旧协议 0.03× 能稳定命中 16.95；新协议把 deadline 收紧到 100 ms、加 FEC/FrameAck/4 STA 后，0.03× 只有 17.88。
2. 仿真完整 FEC 表在 2.4G/1500B 上会 100% FEC 自激，帧完成率从 228/301 掉到 40/243。
3. TCP 的退化主要是 HOL/时延尾部；L2 的退化是 ACK 丢失/旧帧/帧龄。
4. 绝对 TTFT/ITL 不能与仿真 5G/49.4 Mbps 直接比，只能比趋势。

---

## 5. 当前问题与根因

### P0-1：仿真 FEC 策略在 2.4G/1500B 上正反馈崩溃

原因链：

1. 仿真 `WebRtcLossFilter` 是 **10 s 取 max**；一次瞬态坏秒会锁死 10 s。
2. Demo 的 loss 估计来自 ACK 位图/过期帧，是“应用层缺片比例”，不是仿真的 packet-level loss；100 ms + 40 ms ACK 下会高估。
3. 仿真 `FECPacket` 的多个 FEC 包是 **同一个 XOR 的重复**，不是独立校验；`fec_count=20` 只能恢复 1 个缺失片，其余 19 个纯开销。
4. 2.4G/1400B/100 ms 初始余量小，100% FEC 直接把空口压垮，形成“FEC 越多 → 越拥塞 → loss 越高 → FEC 更多”的正反馈。

结论：**完全照仿真 FEC 表不可直接用于当前 demo**；之前把高 loss 下限压到 10+1 是数据驱动的保护，不是随意简化。

### P0-2：0.03× 在新协议下不再命中 16 fps

- 旧：0.03×、3 STA、200 ms、无 FEC → ACK 16.95。
- 新：0.03×、4 STA、100 ms、FEC/FrameAck → ACK 17.88；0.06× → 16.69。
- 用户要求“固定 0.03”，但目标 16 未达成；需要决定是改口径、改 scale（0.06），还是改协议/FEC。

### P0-3：字节级仿真格式未实现

当前 demo 是自定义 `RTCP(18B)` + 自定义头，不是仿真的：

- `NetworkPacket(4B) + VideoPacket(31B) + DataPacket(8B)`；
- ACK 是 0x88B5 里的 PacketType=4，不是 0x88B7 位图；
- FrameAck 是 0x88B5 里的 PacketType=5，不是 0x88B7；
- 文本是 56B 小端头（magic/textSize/sequenceId/flags/diagPairId/diagReplyIdx/t0/t1/t2/streamId/totalChunks），当前是 qid/seq/flags；
- 仿真 FEC 的 digest 表在 ns-3 `FecMetadataTag` 里，**不在线上**；真实 demo 要恢复必须额外带 digest 表；
- 2296B vs 1400B payload。

### P0-4：文本 MAC 事件驱动只完成上行

- 仿真 v2：`MacTxDrop`/TC drop → 立即补发，`AckedMpdu` → 删除，无 NACK/RTO。
- Demo：上行问题用 OW3 `wifi_dscp` + `rtc_fb_agent`；下行回答因 OW2 官方固件没有 tracepoint，只能用 0x88B8 应用 ACK + RTO 300 ms 代理。
- 56B 文本头没有 RTCP offset 20 的 tag，改成字节级后上行 MAC 事件映射也会失效；仿真用 skb UID，demo 没有。

### P1-1：OW2 AP 侧不可控

- OW2 官方固件，不改；没有 `fq-codel`/`quota`/`fcfs`、AP 侧 EDCA、`AckedMpdu`/`MacTxDrop`。
- 仿真 340 ms ITL P99 的 AP 调度收益无法复现。
- 这是用户明确的约束。

### P1-2：5G / 9 STA / 49.4 Mbps 不可达

- 当前 2.4G ch11；外插网卡看不到 OW1 5G AP；OW2 5G 是 STA，不是 AP。
- OW1 只有 3 个 STA vif 能过单播；加外插网卡共 4 个 OBSS STA。
- 9 类 0.03× 1.485 Mbps，不是 49.4 Mbps。
- 绝对吞吐/时延不能与仿真报告直接比，只能比趋势。

### P1-3：EDCA 未做

- 视频 VI / 文本 BE 的 TID 映射未加；发送侧仍基本 BE。
- 需要在 OW3 STA egress 做 `tc`/skb priority 映射；OW2 不改。
- EDCA 只解决同 BSS 内视频 vs 文本/ACK，不解决跨 BSS OBSS 排队。

### P1-4：完整 100 题最终四组未跑

- 用户要求“不必做完整测试，30–60 s 即可”，后来“不必再测 OBSS”。
- 当前只有旧协议 100 题 + 新协议 5 题短测。
- 最终四组表、100 题完成率/正确率未产出。

---

## 6. 关键决策与原因

1. **2.4G ch11 而非 5G**：OW4 是 2.4G AP，外插网卡看不到 OW1 5G AP；5G 主链路不可行。
2. **方案 A：外插网卡做第 4 个 OBSS STA**，主链路仍 OW3，OW2 不改；保留 OW3 的 Linux MAC 事件。
3. **0.03× 固定**：用户指定；旧协议命中 16.95，新协议 17.88，需要后续决策。
4. **100 ms + FEC + FrameAck + 组 ACK**：按仿真对齐；但 100 ms/2.4G/1500B 余量小。
5. **动态 FEC 先保守 10/20，后按仿真表**：仿真表实测崩溃，证明保守下限是必要的。
6. **不做 AI 调度/EDCA**：用户明确“只做动态 FEC”。
7. **不做完整 100 题**：用户要求短测/停测。

---

## 7. 未完成/偏差清单

| 项 | 仿真 | Demo 现状 | 原因 |
|---|---|---|---|
| AP 侧 TC/MAC | fq-codel/quota/fcfs/EDCA | 无 | OW2 官方固件，不改 |
| 下行 MAC ACK | AckedMpdu/MacTxDrop | 应用 ACK+RTO | OW2 无 tracepoint |
| EDCA | 视频 VI/文本 BE | 基本 BE | 用户只要求动态 FEC |
| 2296B | l2-max-packet=2296 | 1400B payload | Ethernet 1500/OW2 桥 |
| 5G/9STA/49.4Mbps | 5G ch36/9 STA | 2.4G/4 STA/1.485Mbps | 硬件拓扑 |
| AI 调度 | GCC/调帧率码率 | 固定 25fps/6Mbps | 用户明确不做 |
| 文本 v2 | MAC/TC 事件、无 RTO | 上行 MAC 事件；下行应用 RTO | OW2 限制 |
| 字节级头 | NetworkPacket/VideoPacket/DataPacket/56B | 自定义 RTCP/头 | 未重写 |
| FEC digest | ns-3 PacketTag | 未实现/需额外 digest 表 | tag 不在线上 |
| 完整 100 题四组 | 100 题 | 仅短测 | 用户停测 |

---

## 8. 给另一个 AI 的问题

1. **FEC**：应该保留仿真表，还是改成“独立校验（ULPFEC/RS）+ 非 max 损失过滤 + rate 上限”？如果保留仿真表，如何避免 10 s max 的正反馈？
2. **0.03 还是 0.06**：新协议下 0.03=17.88、0.06=16.69；用户要求 0.03，但目标是 16。应该改 scale、改口径，还是改 FEC/100 ms？
3. **字节级对齐**：是否值得把 demo 重写成 `NetworkPacket/VideoPacket/DataPacket` + 56B 文本头？FEC digest tag 和 2296B 两处无法完全字节级，如何处理？
4. **文本 MAC 事件**：在 OW2 不改的前提下，是否接受下行应用 ACK 代理？还是加 side-channel/刷 OW2？
5. **主指标**：ACK fps、网关 fps、帧龄、TTFT，哪个作为 20→16 的主口径？不同口径结论不同。
6. **4 个 OBSS STA vs 9 个**：4 个是否足够代表仿真？是否需要再找可用 vif/硬件？
7. **完整实验**：是否需要在当前新协议下重跑 100 题四组，还是先用 30 s 短测选方案？

---

## 9. 关键文件与数据

### 代码

- `fleet/rtc_camera_client.py`：H.264、L2 发送、FEC、FrameAck、文本、动态 FEC。
- `fleet/rtc_gateway_orin.py`：重组、FEC 恢复、FrameAck、JPEG q85、vLLM。
- `fleet/rtc_proto.py`：自定义 RTCP/视频/文本/ACK/FEC 头。
- `fleet/rtc_state.py` / `reliable.py`：文本 ReliableSender/Buffer。
- `fleet/webrtc_fec_table.py`：仿真 `fec_array_webrtc`/`adjust_rtt_array_webrtc` + 公式。
- `fleet/obss_flows.py`：9 类 OBSS、4 STA、CCA/status。
- `fleet/laptop_obss_sta.py`：外插网卡 DL/UL 0.3 Mbps。
- `fleet/run_matrix.py`：四组矩阵、probe、ledger。
- `fleet/mac_probe.py`：OW2/OW3/OW4 retry/CCA 采样。
- `fleet/tcp_camera_client.py` / `tcp_gateway_orin.py`：TCP/WebSocket 对照。

### 文档

- `docs/PROJECT_DELIVERY_2026-12-04.md`：本文档。
- `docs/DELIVERY_STATUS_2026-12-04.md`：上一版交付/问题清单。
- `docs/FINAL_REPORT_2026-12-04.md`：最终报告（旧协议 100 题 + 标定 + 问题）。
- `docs/MATRIX_4GROUP.md`：四组/标定记录。
- `docs/RETX_MECHANISM.md`：重传机制。
- `docs/SIM_VS_HW_RETX_COMPARISON.md`：仿真 vs 硬件对比。
- `docs/SIM_DEV_L2_ALIGNMENT.md`：仿真 9 类/参数对齐。

### 原始数据

- `C:\Users\15732\AppData\Local\Temp\opencode\final003`：L2 0.03× 旧协议。
- `...\final003tcp`：TCP 0.03× 旧协议。
- `...\short003`：新协议 5 题 L2 off/0.03×。
- `...\short006`：新协议 5 题 0.06×。
- `...\simfec2`、`...\simfec3`：仿真完整动态 FEC 崩溃测试。
- `...\matrix_q10_014`：10 题 0.14× 四组。
- `...\matrix_q100_014`：100 题 0.14×（部分 Temp 文件已被系统清理，汇总在 `docs/FINAL_REPORT_2026-12-04.md`）。
- 仿真代码：`C:\Users\15732\AppData\Local\Temp\opencode\ns3-agent-dev_l2`（`.git` 需重建 config/HEAD；commit `9deefb4f8313213899d6e66fcf7f1097f562abda`）。

---

## 10. 当前现场状态

- RTC/TCP 网关：已停止。
- OBSS 流量：已停止；`rtc_guard` 已撤掉。
- 笔记本外插 `WLAN 3`：已恢复 `DianGroup103`；内置 `WLAN` 未动。
- 电源：AC 睡眠/休眠=从不，DC=180 min；未设置 2 分钟后休眠/8:00 唤醒（测试结束时用户在用机）。
- 没有后台测试在跑。

---

## 11. 附录：仿真的线上字节布局（供字节级对齐参考）

### 视频/控制：0x88B5，全部大端

**NetworkPacket（4B）**：`packet_type` u32 BE。  
`DATA_PKT=0, DUP_FEC_PKT=1, FEC_PKT=2, RTX_REQ_PKT=3, ACK_PKT=4, FRAME_ACK_PKT=5, NETSTATE_PKT=6`

**VideoPacket（31B）**：

```
u64 encode_time_ms
u16 global_id
u32 group_id
u16 group_data_num
u16 group_fec_num
u16 pkt_id_in_group
u32 batch_id
u16 batch_data_num
u16 batch_fec_num
u16 pkt_id_in_batch
u8  tx_count
```

**DataPacket（8B）**：`u32 frame_id, u16 frame_pkt_num, u16 pkt_id_in_frame`

**DATA 线上头** = 4 + 31 + 8 = 43B + payload。  
**FEC 线上头** = 4 + 31 + 2B digest_count + XOR payload；digest 明细在 ns-3 `FecMetadataTag`，不在线上。

**AckPacket**：

```
u32 count
count × { u32 group_id, u16 pkt_id_in_group }
u16 last_pkt_id
```

**FrameAckPacket**：

```
u32 frame_id
u64 frame_encode_time_us
```

### 文本：0x88B6，56B 小端

```
0  magic = 0x31504354  u32
4  textSize            u32
8  sequenceId          u32
12 flags               u32  (REQUEST=1, RESPONSE=2, FIN=4)
16 diagPairId          u32
20 diagReplyIdx        u32
24 t0                  u64
32 t1                  u64
40 t2                  u64
48 streamId            u32
52 totalChunks         u32
```

---

## 12. 一句话总结

**测试床、9 类 OBSS、L2/TCP 四组、100 ms/FrameAck/FEC/组 ACK/文本头/4th STA 都做了；旧协议 0.03× 能做到 16.95，但新协议 + 仿真完整 FEC 表在 2.4G/1500B 上会 100% FEC 自激崩溃（40/243），0.03× 新协议只有 17.88。当前最需要决策的是：FEC 是否改成独立校验/限幅、0.03 还是 0.06、以及是否值得做字节级仿真头和文本 MAC 事件。**
