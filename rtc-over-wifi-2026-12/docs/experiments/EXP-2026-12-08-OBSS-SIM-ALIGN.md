# EXP-2026-12-08 OBSS 背景流量与仿真对齐（生成器 / AC / 收端 / TC）

**日期**：2026-12-08
**目标**：把 OBSS 背景负载的四层口径与 ns-3 仿真一致：生成器模型、AC/EDCA 映射、
收端（PacketSink 口径）、TC（flow-quota 语义）。对齐后冒烟验证全部 9 类业务。

## 0. 依据（均按源码核实）

- 生成器：`ns3-agent/contrib/genai/helper/service-defined-wifi-traffic-helper.cc`
  - 视频类 = `TgaxVideoTraffic` CUSTOM：帧长 **Weibull(scale, shape=0.8099)**，
    `scale = 6950 B × rate/2Mbps`，帧间隔 = `mean(帧长)×8/rate`（helper InstallTgaxVideo）。
    注意：旧文档 SIM_DEV_L2_ALIGNMENT 写的 "Gamma" 是过时描述，现源码为 Weibull。
  - 游戏 = `RtaTigMobileGaming` CUSTOM：到达间隔与包长均为 **LEV** 分布
    （location = mean − γ·scale，scale = max(1, mean×2%)），均值间隔 15 ms、
    均值包长 = rate×15ms/8（1× 时 240 B）。
  - web = 3GPP HTTP：主页对象 10710 B + 均值 3.95 个 7758 B 内嵌对象，
    `web-rate` 按页字节折算阅读间隔（1 Mbps → 0.331 s）。
  - 其余 = OnOff：bulk UDP 1448 B；file-upload/email 为 TCP OnOff。
- AC 映射：`AccessCategoryForTos`（wifi-background-traffic-helper.cc）= `tos>>5`：
  gaming `0xc0`→UP6→**VO**；dl/ul-video `0xb8`→UP5→**VI**；video-call/bulk `0x70`→UP3→**BE**。
- 收端：仿真每条流都有真 `PacketSink`（收端计数即吞吐）。
- TC：**交付数据的 20 样本对比实验用 `tc-mode="flow-quota"`（不是 fq-codel）**，
  见 `sim_feedback_final_20251204/02_configs/CONFIGS.md` 与 `plan-l2.json`：
  - `FlowQuotaQueueDisc` 只装在 **AC_BE** 子 qdisc（Mq 根，VO/VI/BK 为 FIFO 500p）；
  - AI 类豁免（EtherType 0x88B6 / TCP 9000，AiRate 0，队列上限 5000p）；
  - bulk 类：**每流** 12 Mbps 令牌桶（burst=50 ms）、类聚合 60 Mbps、每流队列上限 500p、
    类上限 4000p、总上限 5000p；出队 AI 优先。
  - 注意：`wifi-mac-scheduler="ai-first"` 是仿真侧调度器，**按既定硬件口径不实现**
    （硬件"不调度只反馈"），本对齐不含调度器。

## 1. 实物实现

### 1.1 生成器（fleet/obss_tools.c 扩展）

`udp_rate` 新增：
- `-M cbr`（默认）：定速 UDP，`-P` 负载默认 1448 B（= 仿真 `bulk-send-size`）；
- `-M weibull`：视频类。`scale=6950×rate/2M`、shape 0.8099，帧间隔=均值×8/rate，
  帧按 ≤1472 B 分片连续发出（等效仿真 IP MTU 1500 分片）；
- `-M lev`：游戏类。`-I` 均值间隔 ms、`-Z` 均值包长（由速率与 15 ms 折算）；
  两者均为 LEV(mean, max(1,2%)) 采样；
- `-T tos`：设置 `IP_TOS=tos` 且 `SO_PRIORITY=tos>>5`——与仿真 TOS→TID 映射一致；
- 退出打印 `frames/pkts/bytes/elapsed/mbps` 统计。

`tcp_rate` 增加 `-T` 与连接重试（两阶段启动兜底）。
新增 `udp_sink -l PORT`：绑定收包计数，周期打印，**IP_RECVTOS 逐包 TOS 直方图**
（验证 AC 标记端到端）。

### 1.2 编排（fleet/obss_flows.py 重写）

- 9 类/12 条方向流全部带 TOS（0x70/0xb8/0xc0）与模型参数；UL 终点 = `192.168.2.1`（OW4）。
  **修正**：首版重写时 UL 曾把 `-c` 误设为 STA 自身 IP（走本机回环、不上空口），已修复。
- **两阶段启动**：先起两端全部收端（udp_sink/tcp_sink），再起全部发端
  （等效仿真先装 PacketSink）——修复 email_dl TCP 6203 在 OW1 收端就绪前 connect 被拒。
- ARP 预热（逐源地址 ping 192.168.2.1，等效仿真 `arpWarmup`）。
- web 循环改为 3GPP 页面：1×10710 B 主对象 + 4×7758 B 内嵌对象，
  阅读间隔 `41354×8/(1 Mbps×scale)`（0.03× 时 11.03 s）。
- `stop()` 先 SIGTERM 再 SIGKILL，收端可打印含 TOS 直方图的 final 行。
- `obss_cca_ab.py` 的 `start_obss/stop_obss` 同步改为两阶段。

### 1.3 AC/EDCA

已用 `SO_PRIORITY = tos>>5` 打标。Linux 侧 `ieee80211_select_queue` 取
`skb->priority & 0xf` 作 TID，`1d_to_ac` 映射 6→VO、5/4→VI、0/3→BE，
与仿真 `AccessCategoryForTos` 完全一致。冒烟以收端 IP_RECVTOS 直方图验证。

### 1.4 TC

- 实测（`tc qdisc show dev phy0.1-sta*/phy0.1-ap0`）：wifi netdev 全部为 `noqueue`
  （IFF_NO_QUEUE，包不经过 qdisc 层）——因此 FlowQuotaQueueDisc **无法**以 tc qdisc
  形式挂在 wifi 口上；等效队列即 mac80211 per-TID fq（TIN，packet cap 由
  `rtc_txq_max_pkts` 控制）。
- 对齐结论：交付数据的 flow-quota 参数在现有负载范围**从不发生约束**——
  每流上限 12 Mbps ≥ 单流最大 10 Mbps×scale（scale≤1）；类聚合 60 Mbps ≥
  背景 bulk 合计 ~15 Mbps；类/总队列上限 4000/5000p 只有在持续过载时才可能排队，
  而仿真内其下方的 WifiMacQueue 也是 500p/上限 500 ms。
- 因此硬件的等价映射 = **每 TID 500p + 500 ms（与仿真 MAC 队列一致）**，
  已在 OW2 上由自制 mac80211 实现；OW1/OW4 仍为 stock 队列上限（大，约 10240p）。
  BE/VO/VI 天然按 TID 分离，与仿真"仅 BE 走 quota qdisc、VO/VI 独立 FIFO"对齐。
- `fq_codel`（四台 br-lan/lanX root）保留（有线路径用，仿真无对应物，维持现状）。

## 2. 冒烟验证（0.03×，60 s，12 条流）

`obss_flows.start(0.03, 60)`，两端收端 final 行（字节 BC = 收发一致）：

| 流 | 方向/模型 | 发送 B | 接收 B | 收端 TOS |
|---|---|---:|---:|---|
| video_call 6001 | DL weibull | 460,234 | 460,234 | 0x70 |
| gaming 6002 | DL lev | 28,859 | 28,961 | 0xc0 |
| video 6005 | DL weibull | 2,282,047 | 2,294,237 | 0xb8 |
| bg_download 6004 | DL cbr | 2,250,192 | 2,250,192 | 0x70 |
| email_dl 6203 | DL TCP | 28,960 | 28,960 | （TCP） |
| video_call 6101 | UL weibull | 461,678 | 461,678 | 0x70 |
| gaming 6102 | UL lev | 28,890 | 28,890 | 0xc0 |
| video 6105 | UL weibull | 2,245,161 | 2,245,161 | 0xb8 |
| bg_upload 6104 | UL cbr | 2,250,192 | 2,250,192 | 0x70 |
| file_upload 6201 | UL TCP | 900,656 | 900,656 | （TCP） |
| email_ul 6202 | UL TCP | 28,960 | 28,960 | （TCP） |
| web | DL HTTP | 页面循环 11.03 s 间隔 | — | — |

- UDP 计数差 ≤0.5%（6002/6005 收略多于发为 4addr 回声空口现象），TCP 双向完全一致、
  `conns=1` 不再被拒。
- 全部收端 TOS 直方图**单一值 100% 命中**设计 DSCP。
- 实测聚合 ≈0.06+0.004+0.30+0.30（DL）+0.062+0.004+0.299+0.30+0.12+0.004（UL）
  ≈1.49 Mbps，与 0.03×49.512 标称一致。

## 3. 与仿真仍存的差异（口径注明）

1. `ai-first` mac 调度器：硬件按既定口径"不调度只反馈"，不实现。
2. 每类专属 STA（仿真 9 台）vs 3 个 STA vif 复合（mt7996 数据面并发=3 的硬件上限）。
3. MAC 队列寿命 500 ms 补丁仅在 OW2 部署；OW1/OW4 为 stock mac80211 队列
   （0.03× 下队列近空，寿命不触发；过载档实验前再评估是否铺开）。
4. 外层 flow-quota 缓冲（bulk 类 4000p）无法在 noqueue wifi 接口上分层实现，
   见 §1.4 的"非约束"论证。
5. web 内嵌对象数以 4 个固定近似 3.95 均值；阅读时间固定间隔近似指数分布。
6. RtaTig 的 INITIAL/ENDING 阶段（几包小包）未实现，只保留 GAMING 稳态。

## 4. 部署与回滚

- 二进制：`D:\Download\obss_tools_20261208\`（udp_rate/tcp_rate/tcp_sink/udp_sink，
  static aarch64 musl）；板上 `/tmp/`。
- md5：udp_rate `c4f8e407…`、tcp_rate `b6d6c804…`、tcp_sink `cdc4ae7b…`、udp_sink `7e618497…`。
- 构建：`fleet/build_obss_tools.sh`（GCC 默认指向 SDK toolchain，可 env 覆盖）。
- 回滚：板上工具无持久化（/tmp），重启即回旧状；旧二进制无备份需求（源码可重建）。

## 5. 传统传输（UDP+WebSocket）+ OBSS 0.3× 两组实测（同日晚）

- **链路与数据**：笔记本（`udp_camera_client.py`，UDP 视频 + WebSocket 文本）—有线—OW3
  —无线 ch36—OW2—有线—OW1—有线—Orin（`udp_gateway_orin.py` + qwen2.5-vl-3b）；
  `dataset_ref` 同款数据，60 s 视频 + 前 12 题；链路不变。
- **前置**：传统 IP 流量必须 **guard-off**（OW1/OW3 的 `rtc_guard` 桥过滤只放行
  0x88B5–B8，会把笔记本↔Orin 的 ARP/IP 全部丢弃——首轮失败根因）。
- OBSS 0.3×（12 条流，offered 14.85 Mbps），两组各约 82 s：

| 指标 | B：OBSS 关 | A：OBSS 0.3× 开 |
|---|---:|---:|
| CCA busy OW3（5180 MHz） | 24.4% | **76.8%** |
| CCA busy OW2 | 33.2% | **78.9%** |
| 背景流量 OW1↑ / OW4↓ | 0 / 0 | 8.46 / 8.72 Mbps |
| 主链路 offered→delivered（OW3→OW2） | 4.61→4.61 Mbps（100%） | 4.61→4.31 Mbps（93.4%） |
| Retry OW3↑ / OW2↓ | 11.1% / 6.4% | 11.6% / 4.7% |
| 视频帧完成（网关解码/发送） | 1501/1501（100%） | 1022/1501（**68.1%**） |
| UDP 包丢失（不完整分片） | 0 | 31252/33463（6.6%） |
| TTFT p50 | 1189 ms | 2122 ms |
| **回答正确率** | **10/12（83.3%）** | **8/12（66.7%）** |
| 格式合格 | 12/12 | 12/12 |

- 解读：0.3× 把同频信道推到饱和（CCA≈77–79%），主链路**吞吐只降 6.6%**，但视频帧
  按"分片全到才成帧"统计只剩 68%（6.6% 包丢失经 ~22 分片/帧放大），VLM 可用画面
  明显变差 → TTFT 翻倍、正确率 10/12→8/12。
- 口径注意：两臂 retry 基本不动（OW3 PHY 速率控制停在低档 ~6 Mbps，基线重传已高，
  retry 指标钝化）；如需以 retry 拉开差异，后续把 OW3 固定 EHT-MCS9 再测。
- 数据：`D:\Download\trad_{A,B}_client.json`（客户端统计/逐题），
  Orin `/tmp/trad_{a,b}_ledger.jsonl`（网关事件）。
- **当前状态**：`rtc_guard` 保持 OFF（传统链路必需）；恢复 L2 实验前先
  `obss_flows.py guard-on`。

## 6. L2（FEC 10+0）+ OBSS 0.3× 两组实测（同日深夜）

- **配置**：`rtc_camera_client.py`（L2/0x88B5，`--fixed-fec --fixed-fec-group 10
  --fixed-fec-count 0`，guard-on，OW2 反馈 agent + wifi_dscp 开）+ `rtc_gateway_orin.py`
  （mac_reliable 文本）；dataset_ref 60 s 视频 + 前 12 题；OBSS 0.3×。
- **修复（本轮发现）**：客户端 `P.video_frag()` 的 RTCP `t_send` 一直写死 0，
  网关 deadline 全部回退 arrival 基准（`encode_base=0/arrival=1501`）。已给
  `rtc_proto.video_frag` 增加 `t_send_ns` 参数，客户端以帧 encode 时刻填入
  （首传/RTX/MAC 重传一致）。修复后重跑基线（B2）；旧基线 B 仅作参考（TTFT 口径不同）。
- 结果（B2 关 / A 开，各 ~92 s）：

| 指标 | B2：OBSS 关 | A：OBSS 0.3× 开 |
|---|---:|---:|
| CCA busy OW3 / OW2 | 30.2% / 40.0% | 75.9% / 80.3% |
| 背景流量 OW1↑ / OW4↓ | 0 / 0 | 8.45 / 8.48 Mbps |
| 主链路 offered→delivered | 4.36→4.36 Mbps（100%） | 4.18→2.84 Mbps（**68.0%**） |
| Retry OW3↑ / OW2↓ | 9.2% / 8.1% | 7.7% / 7.3% |
| 视频帧帧确认（acked/发送） | 1473/1501 | **47/1501** |
| FrameAck（网关→客户端） | 1339 | **20** |
| PTO 请求 / 过期 | 58 / 10 | **2189 / 1500** |
| 网关完成帧 / 过期帧 | 1473 / 60 | **61 / 1424**（+34 解码错） |
| 完成回答 / 格式合格 | 12/12 → 12/12 | **3/12（客户端计 12/12 但仅 3 条完整、91/320 chunk）→ 3/12** |
| **回答正确率** | **11/12** | **1/12** |
| TTFT p50 | 377 ms | 1254 ms |
| 解码帧延迟 med / p95 | 14.7 / 22.4 ms | 38.1 / 147.6 ms（仅 61 帧） |

- **解读**：L2 在 0.3× 下帧级崩溃。机制：① 每帧 ~22 分片、FEC 10+0（无冗余），
  单分片丢失即毁帧；② 重传完全依赖下行 bitmap/FrameAck/PTO 控制面，饱和信道里
  控制帧大量送不回（PTO 1500 全过期、FrameAck 仅 20），重传机制失效；
  ③ 文本回答同样因 MAC 事件裁决链路吃紧只完成 3 条。对照：同一 0.3× 下
  传统 UDP+WS 12/12 完整、8/12 正确——L2 的短板是控制面带宽竞争与零冗余。
- 数据：`D:\Download\l2_{B,B2,A}_client.json`；Orin `/tmp/l2_{b,b2,a}_ledger.jsonl`。
- **后续建议**：0.1× 或 10+1 FEC 做对照；OW3 固定 EHT-MCS9 后重测以固定速率口径。

## 7. L2 FEC 10+1 对照（同晚，其他不变）

- B3（OBSS 关）：11 题（qid12 卡在 60 s 边界被裁，时隙抖动）、10/11 正确、
  帧 acked 1335/1363、FrameAck 1227、FEC 3649 包、主链路 4.37→4.37 Mbps、
  TTFT p50 375 ms。
- A3（0.3×）：**比 10+0 更差**——主链路 4.67→1.76 Mbps（37.7%）；帧
  acked 11/1501、FrameAck **0**、PTO 2180/1500 过期；FEC 仅恢复 73 个分片
  （10% 冗余 ≪ 30%+ 实测丢包）；网关只有 30 个完整帧；12 题全部回退
  "（没有可用画面）"，正确率 0/12、格式 0/12；TTFT p50 2047 ms。

四组汇总（L2，各约 92 s）：

| 指标 | 10+0 B2 关 | 10+0 A 0.3× | 10+1 B3 关 | 10+1 A3 0.3× |
|---|---:|---:|---:|---:|
| CCA OW3 / OW2 | 30.2 / 40.0% | 75.9 / 80.3% | 30.9 / 55.6% | 78.6 / 86.0% |
| 主链路 delivered/offered | 100% | 68.0% | 100% | **37.7%** |
| 帧 acked | 1473/1501 | 47/1501 | 1335/1363 | **11/1501** |
| FrameAck | 1339 | 20 | 1227 | **0** |
| PTO 请求/过期 | 58/10 | 2189/1500 | 44/13 | 2180/1500 |
| 完成回答 | 12/12 | 3/12 | 11/11 | 0/12（全空画面） |
| 正确率 | 11/12 | 1/12 | 10/11 | 0/12 |
| TTFT p50 | 377 ms | 1254 ms | 375 ms | 2047 ms |

- 结论：FEC 10+1 在 0.3× 无改善。主导因素不是冗余不足，而是（a）信道饱和下
  下行 bitmap/FrameAck/PTO 控制面被饿死（FrameAck 0、1980 次控制挽回均失败）、
  （b）10% FEC 额外空口开销进一步推高 CCA（86%）。要在 L2 上看到 FEC 增益，
  需要把 OBSS 降到能保有控制面的强度（建议 0.1×）后再扫 FEC 0/1/2。
- 数据：`D:\Download\l2_{B3,A3}_client.json`；Orin `/tmp/l2_{b3,a3}_ledger.jsonl`。

## 8. L2 FEC 10+1 @ OBSS 0.15×（单组，同晚）

其余不变（L2、guard-on、dataset_ref 12 题），scale 降到 0.15（offered 7.43 Mbps）：

| 指标 | 关（B3） | 0.15× | 0.3×（A3） |
|---|---:|---:|---:|
| CCA OW3 / OW2 | 30.9 / 55.6% | 68.2 / 74.8% | 78.6 / 86.0% |
| 背景 OW1↑/OW4↓ | 0/0 | 4.31 / 5.27 Mbps | 8.36 / 8.20 Mbps |
| 主链路 delivered/offered | 100% | **95.5%**（4.62→4.42） | 37.7% |
| 网关解码帧 / 过期帧 | 1335 / 63 | **966 / 592**（+23 解码错） | 30 / 1263 |
| FrameAck | 1227 | **827** | 0 |
| **FEC 恢复分片** | — | **210** | 73 |
| PTO 请求/过期 | 44/13 | 2152/1430 | 2180/1500 |
| 完成回答 / 格式 | 11/11 → 11/11 | 12 问，完成 10，格式 10/12 | 0/12 |
| 正确率 | 10/11 | **6/12（50%）** | 0/12 |
| TTFT p50 | 375 ms | 1612 ms | 2047 ms |
| 解码延迟 med/p95 | 14.7/22.4 ms | 26.1/49.4 ms | —（仅 30 帧） |

- 结论：0.15× 是**中间态**。控制面存活（FrameAck 827），FEC 真正起作用
  （恢复 210 分片），主链路吞吐保住 95.5%；但帧级丢包仍重（804 帧缺失、
  PTO 过期 1430），VLM 可用画面不足 → 正确率 50%、TTFT 1.6 s。
  从关→0.15→0.3 呈现"可用→半可用→崩溃"的清晰拐点，0.3 已越过控制面存活线。
- 数据：`D:\Download\l2_A015_client.json`；Orin `/tmp/l2_a015_ledger.jsonl`。

## 9. L2 FEC 10+1 @ OBSS 0.1×（单组，同晚）

| 指标 | 关（B3） | **0.1×** | 0.15× | 0.3×（A3） |
|---|---:|---:|---:|---:|
| 背景 hadoffered | 0 | 4.95 Mbps | 7.43 Mbps | 14.85 Mbps |
| CCA OW3 / OW2 | 30.9/55.6% | 65.2/70.7% | 68.2/74.8% | 78.6/86.0% |
| 主链路 delivered/offered | 100% | **100%** | 95.5% | 37.7% |
| 网关解码帧/过期 | 1335/63 | **1174/395** | 966/592 | 30/1263 |
| FrameAck | 1227 | 1074 | 827 | 0 |
| 完成回答/格式 | 11/11 | **12/12** | 10/12 | 0/12 |
| 正确率 | 10/11 | **9/12（75%）** | 6/12 | 0/12 |
| TTFT p50 | 375 ms | 1452 ms | 1612 ms | 2047 ms |
| 解码延迟 med/p95 | 14.7/22.4 | 22.8/40.9 | 26.1/49.4 | — |

- 结论：0.1× 为"接近可用"档——主链路无损、回答流全部完整（12/12 格式）、
  正确率 75%；剩余代价是帧完成率 78%（PTO 过期 992）与 TTFT 1.45 s。
  与 0.15×/0.3× 连成拐点序列：关 91% → 0.1× 75% → 0.15× 50% → 0.3× 0%。
  若要 FEC 0/1/2 对比，0.1× 是最有区分度的落点。
- 数据：`D:\Download\l2_A010_client.json`；Orin `/tmp/l2_a010_ledger.jsonl`。

## 10. 0.15× 四组矩阵：传统 / L2 × OBSS 开 / 关（各 1 分钟）

同日最终矩阵（dataset_ref 前 12 题；传统=UDP+WS+guard-off，L2=FEC 10+1+guard-on）：

| 指标 | 传统 off | 传统 0.15× | L2 off | L2 0.15× |
|---|---:|---:|---:|---:|
| CCA OW3 / OW2 | 26.6 / 38.2% | 61.9 / 66.2% | 32.4 / 42.8% | 71.4 / 76.7% |
| 背景 OW1↑/OW4↓ | 0 / 0 | 4.31 / 5.44 Mbps | 0 / 0 | 4.32 / 5.22 Mbps |
| 主链路 delivered/offered | 100% | **100%**（4.60→4.60） | 100% | **89.6%**（4.68→4.20） |
| 视频完整帧（收端） | 1501/1501 | **1502/1502** | 1428/1456 | 645/1501（过期 892，FEC 恢复 285） |
| UDP 丢包 | 0 | 0 | — | — |
| 回答流完成/格式 | 10/12 全部 12/12 | **10/12 全部 12/12** | 11/12 全部 12/12 | **4/12，格式 8/12** |
| TTFT p50 | 394 ms | 405 ms | 375 ms | 1868 ms |

- **传统链路在 0.15× 下完全无损**（帧 1502/1502、UDP 不完整 0、319 chunks、正确率与
  clean 相同 10/12、TTFT 不变）。**L2 在同样条件下已明显受损**（帧完成 43%、
  主链路 89.6%、正确率 4/12）。两协议对同一干扰的敏感度差异巨大——按"传统传输
  标定 OBSS 强度"会把强度推高到 L2 无法工作的区间，标定目标需和实验目的对齐。
- 文本通道复核：0.3× 组中 12/12 回答均送达（9 条为"没有可用画面"回退应答，非文本
  丢包）；网关侧 ap_mac 事件 119/119 全 acked、0 drop、0 次重发预算耗尽。
- 下行文本重发的三种触发（源码核实）：TXQ 寿命超时（500 ms）、TXQ 队列满
  （500 包尾丢）、MAC 发送失败（重试耗尽 acked=0 → agent 归一化 dropped=1）；
  另有两条边界：8 次重发预算上限、事件通道丢失时 watchdog=0 无兜底。
- 数据：`D:\Download\m_{t,l}_{on,off}_client.json`；Orin `/tmp/m_*_ledger.jsonl`、
  `/tmp/m_t_{on,off}_gw.log`。

## 11. 视频重传复用文本 MAC 事件机制（OW3 agent 启用 + 帧龄保护）

**背景**：L2 视频可靠性 = FEC + 网关 bitmap/PTO；0.15× 下 PTO 过期上千次，FEC 10+1
只能补 285 分片。文本的"MAC 事件驱动重传"早已支持视频分片：客户端默认
`--mac-feedback`（监听 `192.168.240.10:9999`），OW3 内核 f452 **已带 RTC 扩展
tracepoint**（tag/dropped/ts_real，只缺 ampdu/amsdu 审计字段，agent 解析兼容），
`rtc_fb_agent --role ow3 --filter1 video` 即可。此前实验从未在 OW3 起 agent，
`video_mac_*` 全为 0。

| 0.15× L2 组（FEC 10+1） | M4 无 MAC 重传 | M5 直接复用 | M6 +帧龄保护 |
|---|---:|---:|---:|
| video_mac_dropped（OW3 事件） | 0 | 14,643 | 6,615 |
| 实际即时补发 / 被抑制（过期） | — | 14,296 / 0 | **137 / 6,478** |
| 主链路 offered→delivered | 4.68→4.20（89.6%） | 5.87→4.27（72.6%） | **4.67→4.44（95.2%）** |
| 完成回答 / 格式 | 4/12，8/12 | 2/11，7/11 | **7/12，12/12** |
| TTFT p50 | 1868 ms | 1023 ms* | 1624 ms |

（*M5 TTFT 样本仅来自少量完成题，不可比。）

- **结论**：机制可以复用，但必须带约束——(1) 无约束复用会把每个 MAC drop 都即时
  补发（含已过期帧的分片），offer +33%、正确率反而降到 2/11，重传风暴加剧拥塞；
  (2) 在 `_handle_video_mac_event` 加"帧龄 > video_deadline_ms 不再补发"后，
  6,478 个过期分片被抑制、只补 137 个有效分片，**正确率 7/12、格式 12/12，
  大幅优于不启用 MAC 重传的 4/12**。与 FEC/PTO 互补：FEC 兜未知丢失、MAC 事件
  补"首跳已知失败"、bitmap/PTO 做端到端兜底。
- 备注：传统臂的"重传"实况——UDP 视频裸发无重传（0.15× 无损靠信道余量；
  0.3× 时 6.6% 丢包无一次补发）；TCP/WS 视频靠内核 TCP（ARQ+拥塞控制整体，
  不能在 L2 上直接复用）。
- 代码：`fleet/rtc_camera_client.py`（帧龄保护）；OW3 `/tmp/rtc_fb_agent`
  `--role ow3 --dest 192.168.240.10:9999 --filter1 video` + tracepoint enable。
- 数据：`D:\Download\m_l_macfb{,2}_client.json`；Orin `/tmp/m_l_macfb{,2}_ledger.jsonl`。

## 12. 传统臂与仿真 SOTA 臂对齐（RTC 栈上 UDP + EDCA VI）

- **依据**：仿真两臂 diff 仅 `ai-text-transport`（websocket）/`rtc-transport`
  （udp）两键——SOTA 臂=UDP 视频**仍带 RTC 可靠性栈**（FEC/FrameAck/PTO/RTX）+
  WebSocket 文本。硬件原传统臂是裸 UDP 无栈，本次补齐。
- **实现**：新增 `fleet/rtc_video_udp.py`（RTC 帧作为 UDP 载荷，头 14B 零 MAC，
  复用 rtc_proto 解析；发送端分片+FEC(10+1)+PTO 位图请求+位图选择性重传；
  网关端重组+XOR FEC 恢复+encode 100 ms deadline（中位数自校准）+位图服务+
  decode 通知+过期统计）。`udp_camera_client`/`udp_gateway_orin` 默认启用
  （`--plain-video` 回旧口径），文本仍走 WebSocket/TCP。
- **EDCA 对齐**：客户端视频 socket `IP_TOS=0xb8`（rtc-video-ac=vi）；OW3 lan2
  入方向 tc 过滤（u32 0x88b5 / flower ip_tos 0xb8 → `skbedit priority 5`）
  使两种管线的视频在空口进 VI 队列。
- **冒烟（静道，18 s）**：301 帧发送全部经网关解码（fec 827 包、frame_ack 301、
  PTO 0 过期、encode 基准 297/301）；修三处实现 bug（FEC 先于数据发送导致
  "提前恢复"、迟到分片重建孤儿帧、video_frames 重复计数）。
- **坑**：笔记本 Clash TUN（WFP）劫持到 192.168.240.20 的路由（.11/.12/.13 正常，
  路由表加 /32 直连无效）。临时绕行：OW3 `nft` DNAT 8765/tcp+9998/udp → .20，
  客户端 `--host 192.168.240.13`（空口路径不变）。**需在 Clash 里把
  192.168.240.20 加入直连，或测试期关 TUN**。
- **待办**：用对齐后的传统臂重跑 0.15× 正式对比；从 GitHub 拉最新
  `ns3-agent` dev_l2 与旧版 diff（仓库私有，需用户提供 token 或 zip）。

## 13. 数据路径核查（2026-12-08 深夜）——两处问题

**要求路线**：笔记本—有线—OW3—无线(ch36)—OW2—有线—OW1—有线—Orin。

### 13.1 结论修正：接线正确，是 OW1 内置交换机硬件直通（bridge offload）

初判"接线错误、OW1 被旁路"**不成立**（用户确认线路一直正常）。断口矩阵实测：
Orin eno1 down → OW1 lan3 carrier 掉；OW1 lan3 down → Orin eno1 carrier 掉
（点对点确证）；OW2 lan2 down 不影响任何对端口。OW2→Orin 打流时 OW1 lan2 rx
仅 ~60 B，端口装 tc clsact 也无效。结论：**OW2 lan2→OW1 lan2 与 OW1 lan3→Orin
的点对点接线与文档一致；数据在 OW1 的 mt7531 DSA 交换机内以硬件桥转发
（lan2↔lan3 ASIC 直通），不经过 OW1 的 Linux/CPU**，所以软件计数器近乎为 0。
- 物理路线 = 规定路线 ✓；四类指标（空口段）口径不受影响 ✓。
- 副作用：OW1 上的软件手段对直通流量无效（如 rtc_guard 拦不住 lan2↔lan3；
  L2 隔离实际由在 CPU 路径上的 OW3 guard 提供，功能正常）；如需流量经过
  OW1 软件栈（观测/整形），需拆 VLAN/改路由等 Topology 变更，暂不做。
- 排查方法记录：端口闪断+对端载波矩阵；tc clsact 不能破坏该 offload。

### 13.2 污染源（已排除）：Orin 遗留 l2echo.py 回显进程

Orin 上自 **12月3日** 起常驻 `python3 l2echo.py --iface eno1 --quiet`
（`/tmp/l2echo.py`，md5 7a3165bb…，把每个 0x88B5 帧原样回发为 0x88B6）。
L2 组每发 9 MB 上行就多出 ~8 MB 隐藏下行（OW2→OW3 空口 2×），tcpdump 证实
回发帧 source=Orin MAC、ethertype 0x88b6、1450B、与上行 1:1。传统 UDP/IP 臂
不受影响（只回显 0x88b5）。
- **已停止**。停止后干净复测：下行回向仅 31 KB（answers/ACK），网关解码正常。
- **修正此前结论**：EXP-2026-12-08-FLOOD-ECHO 及多份文档中的"4addr 回声
  （AP→STA tx≈上行帧数、空口 2×）"实为本进程所致，非 WDS 缺陷；所有 **L2 臂**
  历史数据（§6–§11、OBSS003-FULL、M-矩阵 L2 两组）都含此额外空口负载，
  L2 相关对比结论需在新环境下复测；A/B vflood（0x88b5）当时亦被回显，
  CCA 读数偏高（主链路吞吐口径不变）。
- 恢复命令（如需）：`setsid python3 /tmp/l2echo.py --iface eno1 --quiet &`

### 13.3 已验证正确

笔记本→OW3 有线、OW3→OW2 无线段双向计数一致、Orin 端到端字节对账、answers/ACK
回程；OW3 DNAT（绕 Clash）工作正常；guard 与 OBSS 隔离无异常。
