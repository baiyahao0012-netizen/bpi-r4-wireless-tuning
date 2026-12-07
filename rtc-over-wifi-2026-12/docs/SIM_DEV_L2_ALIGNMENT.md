# dev_l2 仿真 vs 实测对齐分析（2026-12-03）

> **历史文档，拓扑已过时。** 本文中的“当前实测”指 2026-12-03 的两级 AP/relay 或 OW3 STA2 有线状态；2026-12-07 归档数据是 T1 两跳，当前 T2 是单跳。不要把本文的“当前”当 T2。详见 [11_topology_correction.md](11_topology_correction.md)。

> **2026-12-03 范围修正（硬件 demo）**：§1.7 的
> `GameServer::WifiAwareGcc` 只是仿真参考，**不在硬件 demo 实现**。
> 当前硬件只做重传机制，视频固定 25 fps / 6 Mbps / 1280×720；
> 实现、协议和已跑结果见 `docs/RETX_MECHANISM.md`。

参考仓库：<https://github.com/mchmch11/ns3-agent>，分支 `dev_l2`，主要代码在 `contrib/genai`。
参考数据：`D:\Download\dataset.zip`（`questions.csv` + `video.mp4`）。

> **2026-12-03 重要修正：仓库里有两个不同的仿真场景，不能混用。**
>
> | 场景 | 代码 | 链路 | 用途 |
> |---|---|---|---|
> | `vlm-wifi-network` | `examples/vlm-wifi-network.cc` | **2.4 GHz, channel 11, 20 MHz, 802.11be**；AP 在中心，AI client STA 在 5 m；OBSS AP 在 4 m，M 个 OBSS 上行 STA（默认 8×20 Mbps） | **调帧率/码率的 Wi-Fi-aware 算法 + OBSS vs baseline** |
> | `wifi-mixed-traffic` | `examples/wifi-mixed-traffic.cc` | **5 GHz, channel 36, 20 MHz, 802.11be**；AP=server，9 类背景业务 | 数据集批量实验、背景负载矩阵 |
>
> 目前“复现调帧率/码率算法、测 OBSS vs baseline”对应的是 **`vlm-wifi-network` 的 2.4G ch11 单跳**，不是 5G ch36 的 `wifi-mixed-traffic`。  
> 如果当前实测是“STA2↔AP 有线无损 + 5G backhaul 无线”，那它对应的是 relay/backhaul 变体，不是 `vlm-wifi-network` 的单跳 2.4G。这一点需要先确认。

---

## 1. 仿真现在实际在跑什么

### 1.1 链路 / PHY

| 项 | 仿真值 | 代码依据 |
|---|---|---|
| 标准 | **802.11be (EHT)** | `examples/wifi-mixed-traffic.cc:137-139` |
| 频段 / 信道 | **5 GHz, channel 36** | `wifi-mixed-traffic.cc:135` |
| 带宽 | **20 MHz** | `phy.Set("ChannelSettings", "{36, 20, BAND_5GHZ, 0}")` |
| 速率控制 | `IdealWifiManager` | `wifi-mixed-traffic.cc:139` |
| 传播模型 | `YansWifiChannelHelper::Default()` | `wifi-mixed-traffic.cc:132-134` |
| 天线 / 发射功率 | 代码未显式设置；ns-3 默认通常为 1 天线、20 dBm（以实际运行参数为准） | `wifi-mixed-traffic.cc` |
| AP / STA 距离 | AP 在中心，AI STA 在 **5 m** 圆环（`radius=5.0`） | `wifi-mixed-config.h:78`、`wifi-mixed-traffic.cc` |
| OBSS AP 距离 | 10 m（`topology=obss` 时） | `wifi-mixed-config.h:91` |
| AP 侧调度 | `fcfs`（`traffic-l2-native.toml` / `traffic-l2-obss.toml`）；`L2-README` v2 又要求 `quota` | 见 §4 的待确认项 |

> 注：`traffic-l2-native.toml` 与 `traffic-l2-obss.toml` 当前都写的是
> `wifi-mac-scheduler = "fcfs"`、`tc-mode = "fq-codel"`；但 `L2-README.md` 的 v2
> 结论说 L2 臂必须用 `quota`，否则回复完整率只有 ~10.8%。这两者需要确认哪个是你当前
> 用来出数据的配置。

### 1.2 拓扑

仓库里的 `WifiMixedTrafficConfig` 有三种 `topology`：

- `direct`（默认）：**AP 同时是 AI server**，AI client 是主 BSS 的 STA；背景业务在同一 BSS。
- `obss`：AI server 固定在 AP，AI client 固定在主 BSS STA；背景业务全部在同信道第二个 BSS（OBSS AP 在 10 m 外）。
- `relay-obss`（历史）：client/server 分居两个 STA，由 AP 中转；背景在 OBSS。

当前 `traffic-l2-native.toml` 没写 `topology`，所以是 `direct`；`traffic-l2-obss.toml` 明确写 `topology="obss"`。

### 1.3 背景业务（低载模板，9 类各 1 个 session）

| 业务 | 方向 / 生成器 | 单 session 速率 | AC |
|---|---|---:|---|
| 视频通话 | 双向 TgaxVideoTraffic | 2 Mbps / 方向 | BE |
| 在线游戏 | 双向 RtaTigMobileGaming | 128 Kbps / 方向，15 ms | VO |
| 下行视频 | 下行 TgaxVideoTraffic | 10 Mbps | VI |
| 上行视频 | 上行 TgaxVideoTraffic | 10 Mbps | VI |
| 文件上传 | 上行 TCP OnOff | 4 Mbps | BE |
| 邮件 | 双向 TCP OnOff | 128 Kbps / 方向 | BE |
| 网页 | 3GPP HTTP | 1 Mbps 统计目标 | BE |
| 后台上传 | UDP OnOff | 10 Mbps | BE |
| 后台下载 | UDP OnOff | 10 Mbps | BE |

- 低载：9 个背景 STA，标称 **49.512 Mbps**。
- 中载：18 个 STA，99.024 Mbps。
- 满载候选：36 个 STA，198.048 Mbps。
- 过载候选：72 个 STA，396.096 Mbps。
- 20 MHz EHT 下背景实际聚合吞吐约 **72 Mbps** 就饱和；198/396 Mbps 是“ offered load”，不是实际吞吐。
- 背景业务始终走 IPv4/UDP/TCP；只有 AI 视频/文本走 L2。这是刻意设计，保证两臂面对同一套背景竞争。

### 1.4 视频 / 文本 / 协议

| 项 | 仿真值 |
|---|---|
| 视频编码 | **H.264**，25 fps，目标 **6 Mbps**，源 1280×720 |
| 视频 AC | VI (`rtc-video-ac="vi"`) |
| RTC 视频 | SparkRTC：`NetworkPacket(4B) + VideoPacket(31B) + DataPacket(8B)`，FEC/ACK/FrameAck/RTX |
| L2 单包预算 | `l2-max-packet=2296`（802.11 MSDU 上限减 8B LLC/SNAP） |
| AI 文本 EtherType | `0x88B6`，AC=BE |
| AI 文本记录头 | **56 B**：magic/textSz/seqId/flags/pairId/replyIdx/t0/t1/t2/streamId/totalChunks |
| 文本可靠性 | v2 当前：**本地 MAC/TC 丢包事件触发立即补发**，MAC ACK/BlockAck 退订；没有应用层 NACK/RTO |
| 请求去重 | 服务端按 `seqId` 去重，重复请求只回 ACK，不重复推理 |
| 流完成 | `streamId + totalChunks` 判断；尾探测 + `STREAM_END`（历史 v2 机制） |
| TC | `fq-codel`（当前 TOML）或 `flow-quota` / `quota`（README v2） |
| MAC | 802.11be EDCA；`traffic-l2-native.toml` 用 `fcfs`，README v2 要求 `quota` |

### 1.5 数据（`dataset.zip`）

- `video.mp4`：**1280×720，25 fps，12500 帧，500 s，约 2.02 GB**。
- `questions.csv`：**100 题**，`time_stamp` 从 2.5 s 到 497.5 s，每 2.5 s 一题。
- 字段：`question_id,time_stamp,question,answer,frames_required,task_type,correct_option,options,temporal_clue_type`。
- 全部是 `frames_required=Single`、`temporal_clue_type=Concurrent`。
- 仿真 `vlm_client.py`：
  - 按 `sample_1` 过滤；按 `time_s` 排序；
  - prompt 要求首行 `Answer: X`，选项 A–D；
  - 视频按 25 fps 播放，题目到时间点发送；
  - 服务端用最新解码帧，编码成 JPEG（quality 85）送 vLLM；
  - 默认模型已是 `Qwen/Qwen3-VL-2B-Instruct`；
  - 指标：TTFT、ITL、完成率、正确率、视频帧投递率、`used_frame_size`。

### 1.6 指标口径

- **TTFT**：客户端首个流式 chunk 到达 − 请求发送（t3−t0）。
- **ITL**：同一请求相邻 chunk 到达时间差，包含 0 ms。
- **完成率**：收到完整 `totalChunks` 的请求 / 计划请求。
- **正确率**：答对题数 / 全部计划题数（100 题）。
- **视频帧投递率**：接收端按帧重组完成的帧 / 发送帧。
- **模型侧**：`model_prefill_ns`、`model_decode_ns`、`model_process_time_ns`，用于把模型时间和网络时间分开。
- 应用层 P95/P99 是“样本均值的分位数”，不是逐包分位数（`README.md:259-268`）。

### 1.7 Wi-Fi-aware 调帧率/码率算法（`vlm-wifi-network`）

这是你目前要复现的“调帧率/码率算法”，代码在 `sparkrtc/game-server.cc` 的
`GameServer::ApplyWifiFeedback` / `SelectTargetFps` / `UpdateResolutionLadder` /
`UpdateBitrate`，由 `--wifi-aware-gcc=1` 打开。**它不是 AI-aware MAC 调度**，
不需要 AI-first/TC quota；它是发送端（AI client STA）根据 Wi-Fi 跨层反馈做的
码率、FPS、分辨率自适应。

#### 反馈（每 200 ms 一个窗口）

`EmitWifiFeedback` 统计：

| 指标 | 含义 |
|---|---|
| `ccaBusyFraction` | CCA busy 时间 / 窗口时间，EWMA α=0.25 |
| `ackedGoodputBps` | 本窗口 MAC ACK 的字节数 × 8 / 窗口秒数，EWMA α=0.25 |
| `queueDelayP95Ms` | 本窗口 MAC 队列时延 P95（ENQ→DEQ/ACK） |
| `retryRatio` | 重传次数 / TX attempts，EWMA α=0.25 |
| `mpduDropRatio` | MPDU drop / completed，EWMA α=0.25 |
| `ewmaMcs` / `phyRateBps` | MCS/PHY rate |
| `queueBytes` / `queueBacklogged` | 队列字节；≥3000 B 或 P95 > low 阈值算 backlog |

#### 状态机与安全码率

- `link_bad`：`retryRatio > 20%` 或 `mpduDropRatio > 3%` 或 MCS 下降 ≥2。
- `contention`：`ccaBusyFraction > 65%` 且 `queueDelayP95Ms > 20 ms`，连续 2 个窗口。
- `recovery`：`queueDelayP95Ms < 10 ms` 且 `retryRatio < 8%`，连续 5 个窗口。
- `stable`：recovery 后再连续 10 个窗口。
- `wifi_safe_bitrate`：**纯 goodput 驱动**
  - 首窗口：`max(800 kbps, measured_goodput_kbps)`
  - 后续：`max(800 kbps, 0.7 * prev + 0.3 * measured_goodput_kbps)`
- 目标码率：`min(控制器码率, wifi_safe_bitrate)`。

#### FPS 与分辨率

- FPS ladder：`25,15,10,5`。
- `SelectTargetFps(targetBitrate, width, height)`：从高到低选第一个满足
  `targetBitrate / fps >= required_bytes_per_frame` 的 FPS；都不满足则取最低 FPS。
- `required_bytes_per_frame`：源分辨率下 **30 KB/帧**（`WifiQualityFloorBytes=30000`），
  按当前分辨率像素数等比缩放。
- FPS 提高有 1 s 的 hold（recovery 后 `m_wifiFpsIncreaseAllowed`）。
- 分辨率 ladder：`1.0, 0.75, 0.5`，**只在 FPS 已经到最低档后**才启用。
  - 降档：`targetBitrate / fps < required_bytes_per_frame(curW, curH)`。
  - 升档：只在 `recovery`/`stable`，且 `bytesPerFrame >= required(upW,upH) * 1.25`。
  - 分辨率变更最小间隔 1.5 s。
- 帧准入：`targetFps / sourceFps` 的 credit，超出则丢帧（`m_wifiAdaptationDrops`）。
- 最终把目标码率/FPS 写给编码器；分辨率变更时对源帧做 bilinear 缩放。

#### 硬件 demo 的映射

- 控制器放在发送端（客户端/摄像头侧），不放在 OW2 AP；**不需要改 AP 队列/调度**。
- 反馈来源：
  - `ackedGoodputBps`：用 0x88B7 帧位图 ACK 的完成帧字节/时间，或网关统计的
    视频 goodput；这是端到端代理，和仿真的 MAC ACK goodput 不完全等价。
  - `retryRatio` / `mpduDropRatio` / `ewmaMcs` / `phyRateBps`：
    - 若无线 STA 是 OW3（2.4G 单跳）：直接用 OW3 上 `rtc_fb_agent` 的 MAC 事件。
    - 若无线 STA 是 OW2（5G）：OW2 是官方固件、没有 tracepoint，只能通过 SSH
      轮询 `iw dev phy0.1-sta0 station dump` / `survey dump` 取
      tx retries/failed、tx bitrate、signal、channel busy；建议 0.5–1 s 一次，
      并记录“这是轮询代理，不是逐 MPDU trace”。
  - `queueDelayP95Ms`：仿真用 MAC 队列 ENQ→DEQ/ACK；硬件上没有 OW2 的队列
    trace，可用 0x88B7 帧 ACK RTT P95 或 AP/网关的帧完成时延 P95 作为代理，
    报告里必须注明口径差异。
- 基线：固定 `25 fps / 6 Mbps / 1280×720`（与 `traffic-l2-native.toml`
  的 `rtc-bitrate=6000`、`codec-fps=25`、`rtc-cc=none` 对齐）；自适应臂打开
  上述控制器。若仿真基线是 GCC 而不是固定码率，需要再加一个“GCC-only”臂。
- 不建议在硬件上改 OW2 的 AP 队列；`traffic-l2-native.toml` 的 `fcfs`/`fq-codel`
  和“不做 AI-aware 调度”一致。

---

## 2. 当前实测是什么

### 2.1 链路

| 项 | 实测当前 |
|---|---|
| 路径 | 笔记本 —有线— OW3 (STA2 NIC) —有线— OW2 (AP) —5G STA— OW1 (5G AP) —有线— Orin |
| 2.4G | OW3 的 2.4G STA 已禁用；OW2 2.4G AP 仍在，但 2.4G 空口不承载 RTC 数据 |
| 5G | OW2 STA ↔ OW1 AP，**VHT80，3SS，1170/1300 Mbps**，-40 dBm |
| 无线跳数 | 只剩 5G 一跳 |
| 背景 | **无** |
| 预检 | `experiment_preflight.py` 全 PASS；L2 探针 0% loss，p50 **3.243 ms** |

### 2.2 视频 / 文本 / 数据

| 项 | 实测当前 |
|---|---|
| 视频源 | 笔记本摄像头（默认 640×480，5 fps，JPEG quality 75） |
| 视频包 | Ethernet 帧 1500 B；18B RTCP + 18B VI 头 + JPEG 分片；每帧 1 次发送 |
| 视频可靠性 | 无 0x88B7 帧位图选择性重传（当前只有整帧/最新帧刷新思路） |
| 文本 | 18B RTCP + qid/seq；应用层 ACK/位图 + 超时重传（`rtc_state.py`） |
| 问题 | 交互输入/固定列表，不是 `questions.csv` 的 100 道多选题 |
| prompt | 中文短答（“只根据图片回答，答案简短”），不是 `Answer: X` 多选契约 |
| 模型 | Qwen3-VL-2B-Instruct，vLLM 127.0.0.1:8000（与仿真默认模型一致） |
| 指标 | TTFT、ITL、answer 数；没有 totalChunks/完成率/正确率/视频帧投递率 |
| 时钟 | Orin/OW1/OW3 skew 0–1 s；TTFT 用客户端本地时钟，跨主机单向时延不可直接精确拆分 |

---

## 3. 差距与对齐优先级

| 优先级 | 维度 | 仿真 | 实测 | 影响 | 建议 |
|---|---|---|---|---|---|
| **P0** | PHY / 带宽 | 802.11be EHT，5 GHz，**20 MHz**，默认 1 天线 | 802.11ac VHT，5 GHz，**80 MHz，3SS**，1170 Mbps | 链路容量约高 8 倍，排队/重传/去层收益被严重稀释 | 改 **OW1 5G AP 为 ch36 / EHT20 / 20 MHz**；OW2 STA 会跟随，不需要改 OW2 固件。若 3SS 仍太快，用 `iw dev ... set antenna 0x1 0x1` 限 1SS，或用 `tc` 把有效容量压到仿真量级 |
| **P0** | 背景负载 | 9/18/36/72 个背景 STA，49.5/99/198/396 Mbps offered，实际 ~72 Mbps 饱和 | 无背景 | 没有 AC_BE 队列竞争，L2 文本/视频不会遇到仿真里的排队和丢包 | 先实现 9 类业务 1×（49.5 Mbps），再 2×/4×/8×；用现有节点/虚拟 STA/聚合流近似，记录实际吞吐与 STA 数差异 |
| **P0** | 视频数据/时序 | H.264 25 fps 6 Mbps，1280×720，2296B | JPEG 5 fps 640×480，1500B | 视频码率/帧率/分片数/空口占空比完全不同 | 用 `dataset_ref/video.mp4` 回放：25 fps、720p、目标 6 Mbps；题目按 CSV 时间点发。若不能上 H.264，先用 JPEG 6 Mbps 并注明 codec 差异 |
| **P0** | 问题数据 | sample_1 的 100 题，2.5 s 间隔，A–D 选项，`Answer: X` | 交互/固定问题，中文短答 | 无法比较正确率/完成率，prompt 不同 | 客户端加载 `questions.csv`，按 `time_stamp` 发题；网关用仿真同款 system prompt 和 `Answer: X` 解析；记录 `question_id/ground_truth/guess/correct` |
| **P1** | 文本协议 | 56B 记录，streamId/totalChunks/t0/t1/t2；本地 MAC/TC 丢包立即补发，无 NACK/RTO | 18B RTCP，qid/seq；应用 ACK/位图 + 超时重传 | 可靠性机制和头部开销不同；L2 结果不能直接对比 | 二选一：① 复现仿真 L2-native：实现 56B 记录 + `rtc_fb_agent` MAC 丢包触发即时补发；② 保留“L2 vs UDP/IP 同应用可靠性”的公平去层实验，并明确它不等于仿真的 L2-native 臂。建议两条都做，分开报告 |
| **P1** | AP 角色/拓扑 | `direct`：AP 同时是 server，AI client 是 STA；或 `obss`/`relay-obss` 单 AP | 两级 AP：OW2 2.4G AP（STA2 有线）+ OW2 5G STA → OW1 5G AP → Orin | AP 侧 TC/MAC 调度点、队列位置、转发路径与仿真不同 | 确认仿真 topology。若仿真 AP 是 5G AP（OW1），AP 侧实验只能在 OW1 做；若仿真 AP 是 OW2，OW2 官方固件不能改，AP 侧收益只能标“仿真”。报告里写清两级 AP/backhaul |
| **P1** | 指标 | TTFT/ITL/完成率/正确率/视频帧投递率；模型 prefill/decode 分离 | TTFT/ITL；无完成率/正确率/视频投递；模型只有 `model_ttft` | 无法回答“完整率/准确率/视频质量” | 客户端/网关加 `streamId/totalChunks/FIN`、正确率、视频帧重组统计；网关记录 vLLM usage/`/metrics`，把模型时间与网络时间分开 |
| **P2** | OBSS | `traffic-l2-obss.toml`：同信道 20 MHz EHT，OBSS AP 10 m，背景在第二 BSS | OW4 2.4G OBSS ch6，已不在 RTC 路径；5G ch36 无 OBSS | 若当前仿真用 `direct`，OBSS 无关；若用 `obss`，实测没有对应干扰 | 先确认当前仿真跑 `direct` 还是 `obss`。若 `obss`，需要 5G ch36 的同信道 OBSS 源（OW4 的 2.4G 不行），并按 10 m/20 MHz 布置；若 `direct`，停掉 OW4 和 OW1 的 2.4G OBSS 客户端，减少无关噪声 |
| **P2** | 数据规模/统计 | 100 samples × 4 loads，多种子，p50/p95/p99 | sample_1 单样本，3 次重复 | 统计置信度低 | 先 sample_1 × 100 题 × 3 次 × 4 档；有条件再扩到多 sample |

---

## 4. 关键确认点（按当前 scope 更新）

### 4.1 先确认是哪一个仿真链路：2.4G 单跳还是 5G relay/backhaul

- `vlm-wifi-network`（调帧率/码率 + OBSS vs baseline）：**2.4 GHz, ch11, 20 MHz, 802.11be**；AI client STA 在 5 m，OBSS AP 在 4 m，M 个 OBSS 上行 STA 默认 8×20 Mbps；server 在 AP。
- `wifi-mixed-traffic`（数据集批量/背景矩阵）：**5 GHz, ch36, 20 MHz, 802.11be**；AP=server，9 类背景业务。
- 当前实测：OW3(STA2) 有线到 OW2(AP) + OW2 5G STA 到 OW1(AP) + Orin 有线。这既不是 `vlm-wifi-network` 的 2.4G 单跳，也不是 `wifi-mixed` 的 AP=server 单跳，而是两级 AP/relay。

请确认：

- **如果目标是复现 `vlm-wifi-network` 的调帧率/码率 + OBSS**：应把 **OW3↔OW2 2.4G 链路恢复为无线**（ch6 或 ch11，20 MHz），把 **OW2↔OW1 5G backhaul 改为有线**（或把 server 放到 OW2）；OBSS 源用 OW4 2.4G AP + OW1 2.4G STA/OW3 radio，同信道。
- **如果目标是 relay/backhaul 变体**（STA2↔AP 有线无损、AP↔server STA 无线）：保持当前结构，但要说清仿真里通常只有一个 AP/两个 STA，而实测是 OW2 AP + OW1 AP 两级；AP 侧调度结论不能直接对比。
- **如果目标是 `wifi-mixed-traffic` 数据集批量**：链路是 5G ch36 20 MHz，背景 9 类；这与调帧率/码率算法不是同一个实验。

### 4.2 基线和自适应臂

- 基线：固定 **25 fps / 6 Mbps / 1280×720**（对应 `traffic-l2-native.toml` 的 `rtc-bitrate=6000`、`codec-fps=25`、`rtc-cc=none`）。
- 自适应：`GameServer::WifiAwareGcc`（§1.7 的参数）。
- 如果仿真的 baseline 是 GCC-only（不是固定码率），需要再加一个 GCC-only 臂，否则“adaptive vs baseline”会混入“有无拥塞控制”的差异。

### 4.3 `fcfs`/`quota` 只在 `wifi-mixed` 数据集实验里需要确认

`vlm-wifi-network` 的 adaptation/OBSS 实验用 `fcfs`，不做 AI-aware 调度，和当前 scope 一致。  
`traffic-l2-native.toml` / `traffic-l2-obss.toml` 也是 `fcfs` + `fq-codel`；`L2-README` v2 的 `quota` 是另一个 L2 可靠性实验的结论，不要和当前 adaptation 实验混在一起。

---

## 5. 建议的落地顺序（按当前 scope）

1. **确认链路/场景**（§4.1）。在确认前不要同时改 2.4G/5G 两边，否则结果无法归因。
2. **实现发送端自适应控制器**（`rtc_camera_client.py`）：§1.7 的 200 ms 窗口、safe goodput、FPS ladder、resolution ladder、30 KB floor、20/10 ms 阈值；基线用固定 25 fps/6 Mbps/720p。
3. **实现视频重传**：网关 20 ms 重组窗口后回 `0x88B7` 帧位图，客户端只补缺失分片（最多 3 次，过期帧丢弃）；与控制器共用帧完成/goodput 统计。
4. **数据回放**：dataset sample_1，25 fps/720p/6 Mbps，100 题按 2.5 s；prompt/`Answer: X`/正确率与仿真一致。
5. **OBSS 场景**：按 §4.1 选 2.4G ch11/6 或 5G ch36；同信道 OBSS AP + 客户端，默认 8×20 Mbps（或按实测链路缩放），跑 baseline vs adaptive。
6. **指标**：TTFT/ITL/完成率/正确率、视频帧投递率、FPS/bitrate/resolution 轨迹、`wifi_safe`/状态、重传次数；模型时间与网络时间分开。
7. **报告**：把“无法对齐项”（ns-3 PHY/Minstrel vs 实测驱动、OW2 官方 AP、模型服务、两级 AP）单独列一节。

---

## 6. 参考文件

- 仿真链路/拓扑：`contrib/genai/examples/wifi-mixed-traffic.cc:132-139`、`contrib/genai/examples/wifi-mixed-config.h:78-93`
- 背景/负载：`contrib/genai/examples/wifi-ai-experiments/README.md:64-126`
- L2 臂：`traffic-l2-native.toml`、`traffic-l2-obss.toml`
- Baseline：`traffic-baseline.toml`
- L2 协议/可靠性：`contrib/genai/L2-README.md`、`docs/L2-FRAMEWORK-OVERVIEW.zh.md`
- 数据/客户端：`contrib/genai/examples/vlm-example/vlm_client.py:116-181, 533-703`
- 数据文件：`dataset_ref/video.mp4`、`dataset_ref/questions.csv`
- 实测：`fleet/rtc_camera_client.py`、`fleet/rtc_gateway_orin.py`、`fleet/rtc_proto.py`、`fleet/rtc_state.py`
- 预检：`fleet/experiment_preflight.py`
