# 重传机制（硬件 demo 当前范围）

> **历史文档，拓扑已过时。** 本文中的 ch6、OW3 STA2 有线、OW2→OW1 路径是 2026-12-03 的历史描述；2026-12-07 数据是 T1 两跳，当前 T2 是单跳。不要按本文拓扑直接复现。详见 [11_topology_correction.md](11_topology_correction.md)。

> 2026-12-03 范围修正：硬件 demo **暂不实现** `GameServer::WifiAwareGcc` 的
> 调帧率/码率算法。当前只做传输层重传机制，视频固定 **25 fps / 6 Mbps /
> 1280×720**，与 `traffic-l2-native.toml` 的固定基线对齐。
>
> 参考仿真：`contrib/genai/model/sparkrtc` 的接收端 ACK + 发送端 RTX，
> 以及 `contrib/genai/model/ai-text-reliability.*` 的 MAC 丢包触发重传。

---

## 1. 当前链路

```text
笔记本 —有线— OW3(2.4G STA) —2.4G ch6 HT20— OW2(2.4G AP) —有线— Orin
```

- 测试流量只走 `0x88B5`（视频）/`0x88B6`（问答）/`0x88B7`（视频反馈）/
  `0x88B8`（文本 ACK）。
- OW2 保持官方固件、默认队列；不做 AP 侧调度。
- OW1 2.4G STA 关联 OW4 `OBSS-LOAD`（同信道 ch6），只作为 OBSS 干扰源。

## 2. 视频重传（0x88B7 帧位图）

### 2.1 协议

`0x88B7` 控制帧：

```text
RTCP(18B) | frame_idx u32 | frag_total u16 | bitmap_len u16 | bitmap
```

- `bitmap` 第 `i` 位 = 分片 `i` 已收到；网关在帧重组期间回传。
- 控制帧 tag = `0xC0000000 | frame_idx`，与文本 ACK 的 tag 类一致。

### 2.2 接收端（Orin 网关）

1. 收到一帧的第一个分片后启动 40 ms 定时器；
2. 定时器到点回传当前位图；未收齐则每 40 ms 再回一次，最多 3 轮；
3. 帧收齐后立即回 **all-ones 位图**（最终 ACK）；
4. 200 ms 内未收齐的帧标记 `video_expired`，不再等待；
5. 每条 `video_frame`/`video_expired` 写入 `rtc_gateway_ledger.jsonl`，
   含 `idx/bytes/frags/latency_ms`，用于计算帧投递率和重组时延。

### 2.3 发送端（笔记本）

1. 每帧所有分片只发一次；
2. 收到位图后只补发缺失分片（选择性重传），不整帧重发；
3. 最多 3 轮，超过 200 ms 的帧直接放弃（实时视频不补过期帧）；
4. 统计 `video_frames_acked` / `video_frames_dropped` /
   `video_retx_frags` / `video_bytes`；
5. `--no-video-retx` 可关闭 ACK 处理，作为“无重传”基线。

### 2.4 与仿真的对应

| 仿真 | 硬件 demo |
|---|---|
| `GameClient::ReplyACK`：组解码完成后回 `AckPacket`，携带组内已收包 + `last_pkt_id` | 0x88B7：每帧位图 + `frame_idx` |
| `GameServer::CheckRetransmission`：按 `m_curRxHighestGlobalId` 找洞，`RetransmitGroup` 重组重传 | 按位图找缺失分片，只补缺失分片 |
| 反馈间隔 40 ms（`PacketReceiver::m_feedback_interval`） | 40 ms ACK 定时器 |
| 有 FEC（`FECPacket`） | 无 FEC，只做重传 |
| UDP 1460B / L2 2296B | Ethernet 1500B（payload 1448B） |

差异：仿真以“组”为单位整组重传，硬件按分片选择性重传；硬件没有 FEC。
两者都属于“接收端反馈 + 发送端只修复缺失数据”，硬件实现更细粒度。

## 3. 文本重传

### 3.1 当前实现（应用层 ACK/位图）

- 问题：`0x88B6`，`ReliableSender` 存后发；接收端按 `qid` 去重；
- 回答：`0x88B6` + `0x88B8` 累积 ACK + 32 位位图；
- 发送端缓冲深度 64，最多 8 次，RTO 300 ms；
- 客户端按 `(qid, seq)` 去重；重复 chunk 只补 ACK。

### 3.2 与仿真的差距

仿真 `ai-text-reliability` 的 v2 机制是：

- 发送端保存记录；
- 本地 MAC/TC 丢包事件 → 立即补发同一份字节；
- MAC ACK/BlockAck → 删除记录；
- **没有应用层 NACK，没有接收端 RTO，没有尾探测**。

硬件约束：OW2 是官方固件，没有 `mac80211:wifi_dscp` tracepoint；
OW3（STA）有 tracepoint，能提供上行 MAC ACK/drop。因此：

- **上行问题**可以用 OW3 的 MAC 事件直接触发重传/取消（与仿真一致）；
- **下行回答**的 Wi-Fi 发送点在 OW2，拿不到逐 MPDU ACK；当前用
  OW3 RX 事件 + 0x88B8 位图作为代理。报告里必须注明这是代理口径。

## 4. 测试方法与数据

### 4.1 数据

- `video.mp4`：1280×720，25 fps，500 s，12500 帧；
- `questions.csv`：sample_1，100 题，`time_stamp` 2.5 s–497.5 s，
  约每 5 s 一题，全部 Single/Concurrent；
- prompt：`Answer: X` 多选契约，A–D；
- 模型：Qwen3-VL-2B-Instruct，vLLM `127.0.0.1:8000`。

### 4.2 固定基线

- 25 fps、720p、目标 6 Mbps；
- JPEG quality 由 2 s 窗口码率控制稳定在 q10–13，实测约 6.3 Mbps；
- **不启用** `--adaptive`。

### 4.3 实验臂

| 臂 | OBSS | 视频重传 | 目的 |
|---|---|---|---|
| A | 关 | 开 | 基线 |
| B | 开 | 开 | 重传在干扰下的作用 |
| C | 开 | 关 | 无重传对照 |

- OBSS：OW1 2.4G STA → OW4 `http://192.168.2.1/obss.bin`
  循环下载；实测 OW2/OW3 ch6 CCA busy 约 90%。
- 每个臂先跑 10 题/65 s 冒烟，再跑完整 100 题/500 s。
- 每臂开始前重启 Orin 网关，清空 qid 缓存；`--run-nonce` 写入 system prompt，
  避免 vLLM prefix cache 跨臂复用导致 TTFT 失真。

### 4.4 指标

- 视频：发送帧数、完成帧数、过期帧数、帧投递率、重组时延 p50/p95/p99、
  重传分片数/字节；
- 文本：TTFT p50/p95、ITL p50/p95、完成率、正确率、重复推理次数；
- 空口：OW2/OW3 ch6 CCA busy、OW3 station dump retry/failed、MCS；
- 时间线：每秒发送 fps/码率/quality/scale。

## 5. 已跑结果（10 题冒烟，2026-12-03）

| 臂 | 发送帧 | 完成帧 | 过期 | 重传分片 | 码率 | TTFT p50 | ITL p50 | 正确 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A 无 OBSS，重传开 | 1626 | 1626 | 0 | 121 (0.34%) | 6.29 Mbps | 755.8 ms | 67.8 ms | 9/10 |
| B OBSS，重传开 | 1626 | 1625* | 0 | 1003 (2.80%) | 6.26 Mbps | 337.9 ms** | 67.4 ms | 8/10 |
| C OBSS，重传关 | 1626 | 1624 | 3 | 0 | 6.31 Mbps | 648.7 ms | 68.2 ms | 9/10 |

\* 最后一帧在 65 s 截止时仍在途，未计入完成帧。
\** B 臂 TTFT 受 vLLM prefix cache 影响（与 A 臂同图同 prompt），
不是网络变快；C 臂已用 `--run-nonce` 清 cache，A/B 需按同样方式重跑。
C 臂 1624 完成 + 3 过期 = 1627 个事件，是因为其中一帧先过期、后到的
分片又把它补完；按唯一帧计，完成率仍约 99.9%。

**问题所用帧是否陈旧**（网关 `used_frame_idx` vs `requested_frame_idx`）：

| 臂 | 回退到旧帧的题数 | 陈旧程度 |
|---|---:|---|
| A 无 OBSS，重传开 | 0/10 | — |
| B OBSS，重传开 | 0/10 | — |
| C OBSS，重传关 | 3/10 | 42.7 / 47.8 / 86.3 ms |

这是重传机制最直接的作用：OBSS 下不重传时有 3 帧过期，3 道题只能拿
旧帧推理（旧 43–86 ms）；打开 0x88B7 反馈重传后过期帧为 0，10 道题
全部用请求的目标帧，代价是 2.8% 的分片重传。

网关重组时延：

| 臂 | p50 | p95 | p99 | max |
|---|---:|---:|---:|---:|
| A | 8.3 ms | 22.4 ms | — | 109.8 ms |
| B | 10.8 ms | 43.0 ms | 67.9 ms | 118.8 ms |

结论（初步）：在 OW2 CCA busy ≈92% 的 OBSS 下，0x88B7 反馈重传把
分片重传率从 0.34% 提高到 2.80%，换来 **0 过期帧、0 旧帧回退**；
不重传时 3/10 道题只能使用旧 43–86 ms 的帧。重组时延 p95 从 22 ms
升到 43 ms，仍低于 200 ms 截止线。6 Mbps 业务在 130 Mbps HT20 链路上
只占少量空口，因此干扰主要体现为尾时延和个别帧过期，而不是持续丢包。

### 5.1 完整 100 题 / 500 s（OBSS：重传开 vs 关）

| 指标 | B：重传开 | C：重传关 |
|---|---:|---:|
| 发送帧 / 码率 | 12500 / **6.48 Mbps** | 12500 / **6.53 Mbps** |
| 重传分片 | **9930 / 285082 = 3.48%** | 0 |
| 网关重组完成 | **12407 / 12500 = 99.26%** | **12415 / 12500 = 99.32%** |
| 过期事件 / 唯一未完成 | 100 / 86 | 91 / 80 |
| 客户端 200 ms ACK | 12340 acked + 160 dropped | 不处理 ACK |
| 问答 | **100/100，88% 正确** | **100/100，85% 正确** |
| TTFT mean / p50 / p95 | 713.3 / 747.7 / 869.1 ms | 716.2 / 682.2 / 805.7 ms |
| ITL mean / p99 | 67.8 / 127.2 ms | 67.9 / 117.9 ms |
| 网关重组 p50 / p95 / p99 | 9.5 / 46.7 / 89.9 ms | 9.3 / 43.2 / 72.8 ms |
| 使用帧年龄 p50 / p95 | 29.1 / 63.3 ms | 31.4 / 70.3 ms |
| 使用上一完整帧 | 66/100 | 68/100 |
| 模型 TTFT mean / 网络残差 | 679.4 / 33.9 ms | 687.1 / 29.1 ms |
| 问题 RETX 次数 | 67 | 64 |

**关键结论：在当前 6 Mbps / 上行 OBSS / 130 Mbps HT20 条件下，
0x88B7 帧位图重传没有可测收益。**

- C 不重传反而略好：完成率 99.32% vs 99.26%，唯一未完成帧 80 vs 86，
  重组 p99 72.8 vs 89.9 ms，ITL P99 117.9 vs 127.2 ms；
- B 的唯一优势是重组 max 420 ms < C 的 589 ms（单点长尾）；
- 10 题冒烟的“B 0 过期 vs C 3 过期”是小样本噪声，完整 100 题反转；
- 原因：OBSS 是上行竞争而非丢包主导，原始分片多数只是晚到，仍在
  200 ms 内完成；40 ms 位图把排队中的分片误判为缺失，B 多发 3.48%
  重复分片，增加了空口占用和发送线程抖动。

TTFT 拆分：B 的模型 prefill 679.4 ms、网络残差 33.9 ms；C 为 687.1 / 29.1 ms。
TTFT 绝对值由模型决定，重传没有改善网络残差。

## 6. 待办

1. 在更接近仿真瓶颈的场景重测重传收益：视频 12–20 Mbps、经 OW2 的
   下行背景队列、或更低 MCS/带宽；
2. 调整 0x88B7 反馈时序：40 ms 位图过于激进，改为 RTT/缺口确认后再补发，
   避免把排队中的分片误判为丢失；
3. 可选：跑 A 臂（无 OBSS）完整 100 题，补齐三臂；
4. 文本重传按 §3.2 对齐：OW3 MAC ACK/drop 驱动上行问题重传；
   下行回答用 OW3 RX + 0x88B8 位图代理，报告注明；
5. 采集 OW3 station dump（retry/failed/MCS）与 OW2/OW3 CCA。
