# 05 实验设计

**最后更新：2026-12-07**

## 1. 仿真实验设计（历史基线）

仿真入口是 ns-3 `wifi-mixed-traffic`，同一场景切换 `--traffic` 模板：

| 组 | 模板 | 视频 | 文本/控制 |
|---|---|---|---|
| A Baseline | `traffic-baseline.toml` | IPv4 + UDP | WebSocket over TCP |
| B L2-native | `traffic-l2-native.toml` | 0x88B5 L2 | 0x88B6 L2 |
| B0 只去层 | `traffic-l2-unprotected.toml` | L2，FCFS/no TC/no reliability | L2 |
| B1 L2 最终 | L2 + quota + MAC/TC 反馈 | 同上 | 同上 |
| OBSS | `traffic-l2-obss.toml` | L2 + 第二 BSS | L2 |

- 802.11be，5 GHz，20 MHz；AI server 在 AP，AI client STA；9 类背景业务；
- 标准负载：low/medium/saturated/overloaded = 9/18/36/72 STA，1.485/2.971/… 不是本表重点；
- A/B 设计上只差传输配置；同模型、同题库/视频、同 seed、同 25 fps/6 Mbps/100 ms；
- 正式 L2 结果：18 台/20 样本（中等）、27 台/100 样本（过载）；20/100 是视频样本，不是网络重复；
- 指标：帧投递率、TTFT、ITL、E2E、准确率、背景吞吐/公平性、MAC 丢包/重传。

详细见 [SIM_DEV_L2_ALIGNMENT.md](SIM_DEV_L2_ALIGNMENT.md)、[PROJECT_DELIVERY_2026-12-04.md](PROJECT_DELIVERY_2026-12-04.md)。

## 2. 真机实验设计

### 2.1 拓扑

**T2 当前实测（2026-12-07 纠错后，单跳 2.4G）：**

```text
笔记本 --有线--> OW3(2.4G STA) --2.4G ch11--> OW2(2.4G AP)
  --有线 lan2--> OW1(lan2→lan3) --有线--> Orin
OW4(OBSS-LOAD 2.4G ch11) + OW1 3 STA + 笔记本 USB = 4 OBSS STA
```

- OW2 5G STA 关联 OW1，但未桥接、无 IP、不承载 RTC 数据；OW4 `lan3` 无载波。
- T2 只有一段 RTC 无线跳。

**T1 归档实验数据（2026-12-07 的 30 s/500 s/100 题，两跳历史）：**

```text
笔记本 --有线--> OW3(2.4G STA) --2.4G ch11--> OW2(2.4G AP + 5G STA)
  --5G ch36--> OW1(5G AP) --有线--> Orin
OW4(OBSS-LOAD 2.4G ch11) + OW1 3 STA + 笔记本 USB = 4 OBSS STA
```

- OW2 `lan3` 未接，OW2 用 5G STA 回 OW1。
- 审计时 OW1 `lan2` 还接过 OW4 `lan3`；OW4 LAN 被桥进 RTC `br-lan`，是已知混杂因素，逐次实验状态待核实。
- **归档数据属于 T1，不是 T2 单跳；不能把 T1 的 17.9/12.19/48.66% 当 T2 基线。**

详见 [11_topology_correction.md](11_topology_correction.md)。

### 2.2 变量

| 项 | 固定/变化 |
|---|---|
| 视频 | H.264 720p25，目标 6 Mbps，GOP 25，zerolatency |
| deadline | 100 ms |
| FEC | 固定 10+1（本次完整实验）；动态 FEC 另有自激实验 |
| OBSS | 0.03×（9 类合计 1.485 Mbps，4 STA） |
| 文本 | 100 道 VLM 选择题，sample_1，2.5–497.5 s |
| 网关 | Orin `eno1`，vLLM Qwen2.5-VL-3B |
| 正常点条件 | T1 历史：OW1 策略路由、OW3 MCS9、OW3 EDCA（见 [OBSS003_NORMAL_POINT.md](OBSS003_NORMAL_POINT.md)）；T2 需重新消融，不能直接继承 |

### 2.3 对照/实验编号

- `EXP-2026-12-07-OBSS003-FULL`：0.03×、固定 10+1、100 题完整；**T1 两跳历史**；
- `EXP-2026-12-07-FEC-DYNAMIC`：动态 FEC 自激；**T1 两跳历史**；
- `EXP-2026-12-07-FEC-FIXED`：固定 10+1 无 OBSS；**T1 两跳历史**；
- `EXP-2026-12-04-L2-100Q`：旧协议 100 题标定；**拓扑待核实，非单跳**；
- `EXP-SIM-L2-AB`：仿真 A/B。

## 3. 指标定义

| 指标 | 定义 | 口径 |
|---|---|---|
| 视频完成率 | 网关 `video_frame` 完成数 / 客户端发送帧数；**含 `decoded=false`** | 重组，不等于可用 |
| 视频可用率 | 网关 `decoded=true` 帧 / 发送帧 | 可解码 |
| 视频 ACK 率 | 客户端 `video_frames_acked` / 发送帧 | L2 反馈，不是网关完成 |
| frame age P95 | 网关完成帧 `latency_ms` 的 P95；含超时则加 `video_expired.age_ms`；**注意重复事件/重叠帧** | 重组窗口，不是采集到模型 |
| TTFT p50/p95 | 提问发出到首个回答 chunk | 含 vLLM |
| ITL p50/p95 | 同一回答相邻 chunk 间隔 | 含 vLLM |
| E2E p50/p95 | 提问发出到 FINAL chunk | 含 vLLM |
| 回答完成率 | 已答/计划题 | 应用 |
| 格式合格率 | `Answer: X` 格式合格/已答 | 应用 |
| 正确率 | 答对/计划题（本次） | 应用 |
| FEC 开销 | FEC 包/视频分片 | 空口开销 |
| FEC 恢复 | 网关 `fec_recover` 次数 | 恢复事件 |

**注意**：

- 真机 frame age 是网关“首分片到达→重组完成”窗口，不是仿真“采集到模型输入”的严格帧龄；当前没有源采集时间戳/跨端时钟严格对齐。
- 17.9 fps 是客户端 `video_frames_acked`/30 s；12.19 fps 是网关 `video_frame`/499 s；不能直接相减。
- `video_frame` 含 `decoded=false`；48.66% 不是可用率，解码可用率是 41.67%。
- `video_expired` 有重复事件和完成/超时重叠；唯一超时帧数要按 idx 去重。唯一帧合并 P95 是 130.69 ms；171.30 ms 是全部事件含重复/重叠的口径。
- 归档 2026-12-07 数据属于 T1 两跳，不是 T2 单跳；T2 需重新按本设计跑基线。

## 4. 统计与局限

- 本次完整实验是 **1 个 seed、1 个 500 s 视频、100 题**，不是多种子 CI；
- 0.03× 是 offered load 1.485 Mbps，不是实测信道利用率；CCA 仍可很高；
- 100 题中部分问题在画面未就绪时提问，回答为“没有可用画面”；这是应用行为，不是伪造；
- 固定 10+1 仍只能每组补 1 个缺片；48.7% 完成率不代表 FEC 能恢复所有缺片。
