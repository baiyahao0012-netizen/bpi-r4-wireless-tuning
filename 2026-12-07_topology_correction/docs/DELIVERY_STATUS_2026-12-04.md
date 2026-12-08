# RTC over Wi-Fi 项目交付与问题清单

日期：2026-12-04  
用途：交给另一个 AI 分析当前进展、问题与下一步方案  
代码目录：`D:\Desktop\RTC over Wi-Fi\fleet`  
报告目录：`D:\Desktop\RTC over Wi-Fi\docs`

---

## 1. 项目目标（来自仿真技术报告）

在 BPI-R4 三节点 + Orin 的硬件测试床上复现仿真中的：

- **L2 RTC-over-MAC**：视频/文本直接走 802.11 链路层，不经 IPv4/UDP/TCP；
- **TCP/WebSocket 对照组**：同样视频/文本走 TCP 原生栈，允许 HOL；
- **OBSS 9 类背景**：同信道、重叠 BSS，双向 UDP/TCP/HTTP 混合业务；
- **四组对比**：L2/TCP × OBSS 开/关；
- 指标：TTFT、ITL、完成率、正确率、视频帧投递率、帧龄、重传、CCA/MAC retry；
- 目标：OBSS 下 L2 相对无干扰下降约 20%（例如 20 → 16 fps），并分析 MAC 层可靠性机制的作用。

仿真基线：

- 5G ch36 / 20 MHz / 802.11be；
- 9 个背景 STA，1× 合计 49.512 Mbps；
- 视频 H.264 720p25 / 6 Mbps / GOP；
- `rtc-ddl-ms = 100`；
- `l2-max-packet = 2296`；
- SparkRTC：`NetworkPacket(4B) + VideoPacket(31B) + DataPacket(8B)`；
- FEC/ACK/FrameAck/RTX；
- 文本 0x88B6，56B 头（streamId/totalChunks）；
- AP 侧 TC/MAC 调度（fq-codel、quota/fcfs、EDCA）。

---

## 2. 当前硬件测试床

### 2.1 拓扑

```text
主链路：
笔记本 —有线— OW3(2.4G STA) —2.4G ch11— OW2(2.4G AP) —有线— OW1 —有线— Orin

OBSS：
OW1 的 3 个可用 STA vif（.150/.154/.157） —2.4G ch11— OW4 OBSS-LOAD
+ 笔记本外插 USB 网卡（第 4 个 OBSS STA） —2.4G— OW4 OBSS-LOAD
```

- 主链路：2.4G ch11 / 20 MHz / EHT20；OW2 官方固件，**未修改**。
- OBSS AP：OW4 `OBSS-LOAD`，ch11 / EHT20 / 192.168.2.1。
- OW1：7 个 STA 关联，但只有 **sta0/4/7** 能过单播；其余 4 个关联但数据不通。
- 外插网卡：MediaTek Wi-Fi 6/6E USB（`WLAN 3`，MAC `90:de:80:1c:6a:7a`），可做 2.4G STA；**看不到 OW1 5G AP**，所以 5G 主链路不可行。
- 笔记本内置 `WLAN` 保持在 `DianGroup103` 用于上网，不参与打流。

### 2.2 固定参数

| 项 | 值 |
|---|---|
| 视频 | H.264 libx264，1280×720，25 fps，目标 6 Mbps，GOP 50，zerolatency |
| 模型 | Qwen2.5-VL-3B-Instruct，vLLM，JPEG q85，最新完整帧 |
| 数据 | `dataset_ref/sample_1` 100 题，约每 5 s 一题，500 s |
| L2 EtherType | 0x88B5 视频/控制，0x88B6 文本，0x88B7/0x88B8 为 demo 自定义 |
| 主链路 MAC | 笔记本有线 `40:c2:ba:52:70:95`，Orin `4c:bb:47:4c:5f:34` |
| OBSS 规模 | 0.03×，9 类合计 **1.485 Mbps**，4 个 OBSS STA |
| 帧大小 | Ethernet 1500B，视频 payload 1400B；**不是仿真 2296B** |

---

## 3. 已完成工作

### 3.1 测试床与基础修复

1. OW4 恢复：2.4G `OBSS-LOAD` ch11/EHT20，部署 `udp_rate/tcp_sink/tcp_rate`，时间同步。
2. OW1 路由修复：到 `192.168.2.0/24` 的源地址策略路由（table 200/204/207）。
3. **rtc_guard 根因**：OW1/OW3 上遗留 nft bridge 规则，只放行 0x88B5–0x88B8，ARP/TCP 全丢；L2 组恢复，TCP 组删除。
4. 外插网卡作为第 4 个 OBSS STA：接 OW4，IP 192.168.2.126，承担 class 3 DL / class 4 UL，各 0.3 Mbps，实测正常。

### 3.2 OBSS 9 类与标定

- `obss_flows.py`：9 类比例、倍率、4 STA、启动/停止/status/CCA 采样。
- `laptop_obss_sta.py`：笔记本外插网卡的 DL/UL 0.3 Mbps 流量。
- 扫档：0.02×–0.14×；0.04× 以上出现 dropped 急升、重传反而下降（机制从修复转为放弃）。
- 100 题旧协议结果（3 STA、200 ms、无 FEC）：
  - 0.02×：ACK 19.15 / 网关 21.41
  - **0.03×：ACK 16.95 / 网关 19.21（命中 20→16）**
  - 0.04×：14.86 / 17.20
  - 0.06×：14.88 / 17.79
  - 0.08×：13.23 / 16.61
  - 0.14×：12.21 / 14.67（崩溃点，dropped 6087/12500）

### 3.3 TCP/WebSocket 对照组

- `tcp_camera_client.py` + `tcp_gateway_orin.py`：单条 WebSocket，H.264 AU + JSON，无应用 ACK。
- 旧协议 100 题 0.14×：
  - TCP 无 OBSS 网关 24.93 fps；0.14× 24.42 fps（吞吐几乎不掉）；
  - TTFT p50 1.37 s → 2.36 s；`send_block` p99 238 ms / max 2.23 s；
  - 说明 TCP 的退化主要是 HOL/时延尾部，不是吞吐。
- 10 题 0.14× 四组：L2 ACK 19.71→16.61；TCP 24.39→21.67，send_block max 838 ms。

### 3.4 协议对齐（已完成/部分完成）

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
| 动态 FEC：仿真 `WebRTCAdaptivePolicy` 查表 | **已完成，但实测崩溃（见第 5 节）** |
| EDCA 映射 | 未做 |
| 56B 文本头 / NetworkPacket/VideoPacket/DataPacket 字节级 | 未做 |
| 2296B L2 包 | 未做 |

### 3.5 动态 FEC 的完整仿真实现

- 从仿真提取：
  - `fec_array_webrtc[16269]`
  - `adjust_rtt_array_webrtc[100]`
- 文件：`fleet/webrtc_fec_table.py`
- 公式：`rate = fec_array[loss_idx*319 + group_idx*29 + bitrate_idx] / group_size * adjust_rtt[rtt]/100`
- 损失过滤：1 s 短窗聚合，10 s 长窗取 **max**（照仿真 `WebRtcLossFilter`）。
- 发送：`fec_count = round(group_size * rate)` 个 FEC 包。
- 受 Ethernet 1500B 限制，group size 上限从仿真 48 降到 **28**。

---

## 4. 测试结果（注意口径/阶段）

### 4.1 旧协议（200 ms、无 FEC、3 STA）100 题

| 组 | ACK fps | 网关 fps | 备注 |
|---|---:|---:|---|
| L2 无 OBSS | 21.33 | 22.49 | 基线 |
| L2 + 0.03× | 16.95 | 19.21 | 命中 20→16 |
| L2 + 0.14× | 12.21 | 14.67 | 崩溃点；45/90 题用旧帧，帧龄 p95 3.55 s |
| TCP 无 OBSS | — | 24.93 | — |
| TCP + 0.14× | — | 24.42 | TTFT p50 2.36 s；send_block max 2.23 s |

### 4.2 新协议短测（100 ms、FEC、FrameAck、4 STA）5 题/32 s

| 组 | 发送帧 | FrameAck/ACK fps | 网关 fps | FEC 包 | 备注 |
|---|---:|---:|---:|---:|---|
| L2 无 OBSS | 763 | 19.89 | 19.89 | 2039 | 固定 10+1 版本 |
| L2 + 0.03× | 812 | 17.88 | 18.0 | 2172 | 固定 10+1 版本 |
| L2 + 0.06× | 725 | 16.69 | 16.7 | 1939 | 固定 10+1 版本 |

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

---

## 5. 当前核心问题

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

## 11. 一句话总结

**测试床、9 类 OBSS、L2/TCP 四组、100 ms/FrameAck/FEC/组 ACK/文本头/4th STA 都做了；旧协议 0.03× 能做到 16.95，但新协议 + 仿真完整 FEC 表在 2.4G/1500B 上会 100% FEC 自激崩溃（40/243），0.03× 新协议只有 17.88。当前最需要决策的是：FEC 是否改成独立校验/限幅、0.03 还是 0.06、以及是否值得做字节级仿真头和文本 MAC 事件。**
