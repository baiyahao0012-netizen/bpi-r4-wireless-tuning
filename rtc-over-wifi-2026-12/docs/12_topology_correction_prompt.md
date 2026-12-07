# 12 拓扑纠错交接提示词

> 下面这段提示词可以直接复制给另一个全新 AI。它是自包含的，不依赖当前对话。

---

你是接手 **RTC over Wi-Fi** 项目的新 AI Agent。你没有参与过本项目，也没有任何历史对话上下文。请先完整阅读本提示词，再按指定顺序读仓库文档；在确认拓扑、Git 状态和实验数据口径之前，不要修改代码、不要跑长实验、不要推翻现有方案。

## 一、项目路径与 Git 状态

项目归档根目录：

```text
D:\Desktop\AI 辅助对话\rtc-over-wifi-2026-12\
```

Git 仓库：

```text
本地克隆: D:\Desktop\AI 辅助对话
远程:     https://github.com/baiyahao0012-netizen/bpi-r4-wireless-tuning.git
分支:     handoff/rtc-over-wifi-2026-12-07
纠错前基线 commit: 3460c81
拓扑纠错 commit: bccf7ac（`docs: correct network topology and update AI handoff`）
当前 HEAD: 以 `git log -1 --oneline` 为准（可能包含后续文档小修）
是否已 push: 否
```

注意：

- 该仓库 `main` 还有用户原有的未提交文件，不属于本项目；不要清理、覆盖、提交它们。
- 未经用户明确授权，不得 `git push`、不得 force push、不得 reset/clean 用户工作区。
- 本项目的私有 SSH key、`fleet/inventory.json`、`fleet/captures/`、`*.rdp`、`*.cmd`、`backups/` 大文件没有纳入 Git；不要把它们提交。
- 归档子目录是 `D:\Desktop\AI 辅助对话\rtc-over-wifi-2026-12\`，不要修改原始工作区 `D:\Desktop\RTC over Wi-Fi\` 作为交付源。

## 二、第一件事：读拓扑纠错文档

**必须先读：**

1. `docs/11_topology_correction.md` —— 唯一拓扑事实源
2. `docs/01_architecture.md` —— 修正后的架构/数据流
3. `docs/10_handoff.md` —— 交接摘要/坑/下一步
4. `docs/09_todo.md` —— 待办与优先级
5. `docs/00_project_overview.md` —— 项目目标/进度
6. `docs/05_experiment_design.md` —— 实验设计与指标
7. `docs/06_experiment_results.md` —— 已有结果与口径
8. `docs/03_code_guide.md` —— 代码调用链

读完后，先向用户报告：

- 当前 Git 分支/commit 是否仍为 `handoff/rtc-over-wifi-2026-12-07` / 纠错 commit；
- 当前测试床是 T2 单跳、T1 两跳还是其他状态；
- OW3 MCS9、OW3 EDCA、OW1 策略路由是否仍生效；
- 你准备执行的只读拓扑核查命令；
- 你准备先做哪项任务。

在用户确认前，不要开始长时间实验，不要 push，不要修改核心协议。

## 三、项目是什么

研究 RTC/实时视觉问答业务在 Wi-Fi 上的传输：

- 笔记本采集 720p25 视频并提问；
- 经 Wi-Fi 到 Orin，运行 Qwen2.5-VL-3B，流式返回答案；
- 对比传统五层栈（视频 UDP/IP、文本 WebSocket/TCP）与 RTC-over-MAC（视频/文本直接走 802.11 L2 自定义 EtherType 0x88B5/0x88B6）；
- 仿真在 ns-3 `wifi-mixed-traffic`；真机是 BPI-R4 多节点 + OW4 OBSS + Orin AGX。

最终目标：

- 在 2.4G 真机复现仿真的 L2 vs 五层栈对照；
- 复现 100 ms deadline、FrameAck、组 ACK 位图、组 RTX、动态 FEC；
- 找到与仿真“20→16 fps”对应的工作点；
- 用仿真口径（视频完成率、frame age P95、E2E P95、TTFT/ITL、正确率）报告；
- 明确区分 OW2 不可改、硬件/频段/规模限制、软件未实现。

## 四、拓扑纠错的核心结论

**原有文档把 T1 两跳拓扑写成了“当前实际数据路径”。这是错误的。必须区分 T2、T1、T0。**

### 4.1 T2：当前实测拓扑（单跳 2.4G）

```text
笔记本 192.168.240.10
  --有线 1G--> OW3 lan2（br-lan 192.168.240.13）
  --2.4G ch11 EHT20--> OW2 phy0.0-ap0（br-lan 192.168.240.12）
  --有线 1G lan2--> OW1 lan2（br-lan 192.168.240.11）
  --有线 1G lan3--> Orin eno1（192.168.240.20）
```

T2 的关键事实：

- OW3 `phy0.0-sta0` 是**唯一 RTC 无线跳**，SSID `RTC-LINK-24`，2462 MHz，20 MHz。
- OW2 `lan2` 有载波（1000 Mbps），接 OW1 `lan2`；OW2 `lan3` **无载波**。
- OW2 `phy0.1-sta0` 仍关联 OW1 `RTC-LINK-5G`，但**没有桥进 `br-lan`、没有 IP、没有承载 RTC 数据**。不要把它画成数据回程。
- OW1 `lan2` 接 OW2 `lan2`，OW1 `lan3` 接 Orin；OW1 `lan1` 无载波。
- OW1 的 5G AP `phy0.1-ap0` 仍开着，但 T2 不承载 RTC 数据。
- OW1 的 `phy0.0-sta0/4/7` 是 OBSS STA（`.150/.154/.157`），关联 OW4 `OBSS-LOAD`，**不在 `br-lan`**。
- OW4 `lan3` **无载波**；OW4 只作为 2.4G OBSS AP（`OBSS-LOAD`，ch11，AP IP `192.168.2.1`，管理 `br-lan` `192.168.1.1`）。
- 笔记本 USB `WLAN 3` `192.168.2.126` 只做第 4 个 OBSS STA，不走 RTC 数据。
- Orin `eno1` 1000 Mbps full，`.20`；管理 Wi-Fi `wlP1p1s0` `.203`。

**T2 的 MAC/桥表证据（必须会看）：**

- OW2 `br-lan` 不包含 `phy0.1-sta0`。
- OW2 `br-lan` 的 `lan2` 端口学到 OW1 `22:a7:0e:68:79:40`、OW3 STA `36:19:86:e0:1e:ff`、笔记本 `40:c2:ba:52:70:95`、Orin `4c:bb:47:4c:5f:34`。
- OW3 `br-lan` 的 `phy0.0-sta0` 端口学到 OW1、OW2、Orin 的 MAC；`lan2` 端口学到笔记本 MAC。
- OW1 `br-lan` 的 `lan2` 端口学到 OW3 STA 和笔记本 MAC。
- OW4 `br-lan` 只有本地 MAC，`lan3` 无载波。

### 4.2 T1：归档实验数据所属拓扑（两跳无线）

```text
笔记本 --有线--> OW3 --2.4G--> OW2 --5G--> OW1 --有线--> Orin
```

T1 的关键事实：

- OW2 `lan3` 没有接；OW2 用 5G STA 回 OW1。
- OW2 的 5G STA 当时被桥进 `br-lan`。
- OW1 `lan2` 在审计时接 OW4 `lan3`；OW4 的 LAN 被桥进 RTC `br-lan`。这不是 RTC 视频必经路径，但会造成广播/ARP 泄漏、两个子网同 L2、OBSS 隔离性下降。
- 归档的 30 s、500 s、100 题、FEC 对照数据都属于 T1，不是 T2。
- T1 的逐次实验接线状态没有完整日志；OW4 有线桥接的精确起止时间**待核实**。但“OW2 lan3 未接、OW2 用 5G STA 回 OW1”有明确接口/MAC 证据。

### 4.3 T0：目标单跳拓扑

```text
笔记本 --有线--> OW3 --2.4G--> OW2 --有线--> OW1 --有线--> Orin
```

T0 与 T2 的数据路径相同；T2 已接近 T0，但**尚未在 T2 上重跑基线**。T2 是“拓扑已修正、数据未重定基线”的状态。

### 4.4 仿真拓扑与真机拓扑的区别

| 项 | ns-3 仿真 | T2 真机 | T1 归档数据 |
|---|---|---|---|
| 频段/带宽 | 5 GHz，20 MHz | 2.4 GHz ch11，20 MHz | 2.4 GHz + 5 GHz 两跳 |
| 无线跳数 | 1 | 1（2.4G） | 2（2.4G + 5G） |
| AI server 位置 | AP 内部 | Orin，经 OW1 有线 | Orin，经 OW1 有线 + OW2 5G |
| 背景 STA | 9/18/27/72 | 4 个 OBSS STA | 4 个 OBSS STA + 可能的 OW4 LAN 桥接 |
| L2 最大包 | 2296 B | 1500 B MTU，视频 payload 1400 B | 同 T2 |
| AP 可控性 | 完全可控 | OW2 官方固件，不改队列/EDCA | 同 T2 |
| 反馈 | MAC/TC 事件完整 | OW3 上行可观察；OW2 下行不可观察 | OW1 5G 第一跳可观察；OW2 末跳不可观察 |

T2 比 T1 更接近仿真，但仍不是仿真等价：2.4G vs 5G、4 vs 18/27 STA、1500 vs 2296 B、OW2 官方固件。T1 多了一跳 5G，且可能有 OW4 LAN 桥接，不能用于“单跳 2.4G”数值结论。

## 五、设备职责

| 设备 | 正确职责 | 不是 |
|---|---|---|
| 笔记本 | RTC 客户端；H.264 编码、分片、FEC、发送、应用 ACK/重传；有线口 `.10` 是 RTC 数据口；USB `WLAN 3` `.126` 只是 OBSS STA | 不是 Wi-Fi STA 数据端点；RTC 不直接走 USB Wi-Fi |
| OW3 | 2.4G STA + 有线桥；把笔记本有线帧桥到 2.4G；视频/问题上行的最后一跳发送端；`wifi_dscp` 反馈点 | 不是 AP；不是 RTC 网关；不终结 RTC 协议 |
| OW2 | 2.4G AP；T2 中通过 `lan2` 有线接 OW1；T1 中通过 5G STA 接 OW1；官方固件，不改队列/EDCA | 不是 RTC 网关；T2 中 5G STA 不在数据路径；OW2 AP 反馈未部署 |
| OW1 | T2 中有线转接（`lan2`↔`lan3`）+ 5G AP（空载）+ OBSS STA 宿主；T1 中是 5G AP 数据回程 + 有线转接 | 不是 RTC 网关；T2 中 5G AP 不是数据路径；`.150/.154/.157` 不是 RTC 客户端 |
| OW4 | 2.4G OBSS AP，SSID `OBSS-LOAD`，ch11；AP IP `192.168.2.1`；管理 `br-lan` `192.168.1.1` | 不是 RTC AP；T2 中不与 RTC `br-lan` 有线相连；不承载 RTC 数据 |
| Orin | RTC 网关 + vLLM；`eno1` `.20` 是数据面；`wlP1p1s0` `.203` 是管理面 | 不是 Wi-Fi STA；RTC 数据从 `eno1` 进出 |

## 六、RTC 数据流与 ACK 语义

### 6.1 T2 视频上行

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

### 6.2 T2 视频 ACK / FrameAck 下行

```text
Orin Gateway
  → Orin eno1 → OW1 lan3 → OW1 br-lan → OW1 lan2
  → OW2 lan2 → OW2 br-lan → OW2 phy0.0-ap0
  → OW3 phy0.0-sta0 → OW3 br-lan → OW3 lan2
  → 笔记本有线口
```

问题/回答/应用 ACK 走同一路径；问题 `0x88B6` 上行，回答 `0x88B6` 下行，应用 ACK `0x88B8` 上行，视频位图/FrameAck `0x88B7` 下行。

### 6.3 三种 ACK 不是一回事

| 名称 | 层 | 谁产生 | 谁消费 | 含义 |
|---|---|---|---|---|
| Wi-Fi MAC ACK | 802.11 MAC | 接收 MPDU 的 Wi-Fi 设备 | 发送端驱动/`wifi_dscp` | 单个 MPDU 在**这一跳**被 MAC 收到；不是端到端 |
| 视频位图/FrameAck `0x88B7` | RTC L2 | Orin 网关 | 笔记本客户端 | 网关收到哪些分片/整帧是否完成；用于 FEC/RTX |
| 应用 ACK `0x88B8` | RTC L2 | 笔记本客户端 | Orin 网关 | 回答 chunk 已被客户端应用层收到；用于 `ReliableBuffer` |

### 6.4 T2 的 MAC ACK 归属

| 方向 | 最后一跳 | MAC ACK 观察点 | 说明 |
|---|---|---|---|
| 视频/问题上行 | OW3 2.4G STA → OW2 2.4G AP | OW3（`wifi_dscp`，若 agent 运行） | OW3 是上行最后一跳发送端 |
| 回答/视频 ACK 下行 | OW2 2.4G AP → OW3 2.4G STA | OW2（需要 OW2 tracepoint，未部署） | OW2 是下行最后一跳发送端 |
| 5G AP | 不在 T2 数据路径 | OW1 5G AP 事件**不是** T2 的最后一跳 | 不要把 OW1 5G ACK 当作 T2 回答送达 |

### 6.5 T1 的 MAC ACK 归属

| 方向 | 跳 | MAC ACK 观察点 | 语义 |
|---|---|---|---|
| 视频/问题上行 | OW3 2.4G STA → OW2 2.4G AP | OW3 | 上行最后一跳 |
| 回答下行 | OW1 5G AP → OW2 5G STA | OW1 5G | **第一跳**，不是最后一跳 |
| 回答下行 | OW2 2.4G AP → OW3 2.4G STA | OW2 | **最后一跳**，但 OW2 未部署 tracepoint |

**关键纠正**：`ReliableBuffer.on_mac_ack(True)` 的注释说“AP ACK means the answer reached the last Wi-Fi hop”。这句话只对 **OW2 2.4G AP** 成立；对 **OW1 5G AP** 不成立。T1 中 OW1 5G ACK 只证明回答到了 OW2 5G STA，不证明到了 OW3/笔记本。

当前代码的 `mac5g` 路径在成功时只增加 `mac5g_acked` 计数，没有调用 `on_mac_ack`；失败时会 `retry_now`。不要把它误读为末跳 ACK；如果未来把 OW1 5G 成功接入 `on_mac_ack`，会错误抑制末跳重传。

### 6.6 归档长跑的反馈实况

- `obss003_full_100.json`：`video_mac_acked=0`、`video_mac_failed=0`、`video_mac_dropped=0`、`video_mac_retx_frags=0`。
- `full100_gw.jsonl`：没有 `ap_mac`、`mac5g` 事件；只有 `video_frame`、`video_expired`、`frame_ack`、`fec_recover`、`answer`。
- 结论：归档 100 题长跑**没有实际使用 MAC 快路径**；视频修复靠 `0x88B7` 位图，回答可靠发送靠应用 ACK/RTO。`test_ap_feedback.py`/`test_video_mac_feedback.py` 是离线单元测试，不等于真机链路生效。

## 七、OBSS 关系

- OW4 是 `OBSS-LOAD` AP，ch11/EHT20，AP IP `192.168.2.1`。
- OW1 的 3 个 STA vif：`phy0.0-sta0` `.150`、`phy0.0-sta4` `.154`、`phy0.0-sta7` `.157`；它们关联 OW4，不在 `br-lan`。
- 笔记本 USB `WLAN 3` `.126` 关联 OW4，是第 4 个 OBSS STA。
- 9 类 OBSS 流由 `fleet/obss_flows.py` 在 OW4（AP 侧 DL/HTTP）和 OW1（STA 侧 UL/TCP）以及笔记本 USB 上生成；总 base 49.512 Mbps，0.03× ≈ 1.485 Mbps。
- OBSS 与 RTC 共享 **ch11 空口时间**；T2 中没有 OW4 有线 LAN 桥接，因此 OBSS 不会经有线进入 RTC 二层域。
- `0.03×` 是 offered load，不是信道利用率；CCA 仍可能 70–86%。
- T1 中 OW4 `lan3` 接 OW1 `lan2`，OW4 `br-lan` 与 OW1 `br-lan` 同 L2；笔记本有线 `.10` 和 USB `.126` 因此处在同一广播域，OBSS 与 RTC 的“外部干扰”隔离性下降。T1 的 OBSS 实验不能声称“OBSS 完全外部、与 RTC 二层隔离”。

## 八、原有文档错在哪里

1. `docs/01_architecture.md` §1 把 T1 两跳写成“当前实际数据路径（2026-12-07 实测）”，没有 T2 单跳图。
2. `docs/00_project_overview.md` 第 12 行把“OW2 5G STA 回 OW1”写成当前主链路。
3. `docs/02_environment.md` 只写 OW2 5G STA 到 OW1，未写 OW2 `lan2` 有线、`lan3` 无载波、OW4 `lan3` 无载波。
4. `docs/05_experiment_design.md` 拓扑只写两跳，未区分 T1 数据与 T2 当前。
5. `docs/10_handoff.md` §4 当前环境写成两跳。
6. `README_NETWORK.md` 写 `LAN1`、ch6、WDS/4addr、OW2 5G STA 回程，与 T2 实际端口/信道/桥接不一致。
7. `docs/06_experiment_results.md` 的 30 s 17.9 fps / 500 s 12.19 fps 未标 T1，并把客户端 ACK 与网关完成混比。
8. `docs/experiments/EXP-2026-12-07-OBSS003-FULL.md` 和 `EXP-2026-12-07-OBSS003-NORMAL.md` 未标“T1、非单跳”。
9. `docs/04_implementation.md` 把 100 ms/FrameAck 写成“已完成且已验证”，但长跑 `video_mac_* = 0`；OW2 AP 反馈未真机部署。
10. `docs/03_code_guide.md` 数据流写 `OW2/OW1`，未区分 5G/有线，未说明 MAC ACK 归属。
11. `docs/09_todo.md` P0-1 直接问“17.9→12.2”，前提是 T1 且指标口径不同。
12. `docs/08_technical_decisions.md` 的 2.4G/5G、OW2 反馈、正常点条件未说明是在 T1 下调的。

## 九、对数据/结论的影响

### 9.1 仍然有效

- 协议/单元测试/FEC 编解码/单缺片恢复；
- 动态 FEC 自激的**机制**（同一 XOR 多副本、loss 估计取 max、rate=1.0 正反馈）；具体数字属于 T1，需在 T2 复测；
- 404 模型名 bug 及修复；
- OW3/OW1 `wifi_dscp` 内核扩展、OW1 合并内核移植（与拓扑无关）；
- 100/100 回答作为 T1 系统联调结果有效，但不能作为 T2 单跳性能结论；
- 固定 10+1 无 OBSS 626/626 是 T1 结果，作为“FEC 编解码/两跳历史基线”保留，不能当 T2 单跳。

### 9.2 不能作为单跳结论

- 30 s 17.9 fps、500 s 12.19 fps、48.66% 完成率；
- 0.03× 正常点、三条补偿条件；
- 与仿真“20→16 fps”的数值映射；
- 旧协议 16.95 fps 作为单跳基线（当时拓扑也无逐次证据）；
- OBSS “外部干扰、与 RTC 二层隔离”的结论；
- “MAC 快路径提升了长跑性能”的结论（长跑 MAC 事件为 0）。

### 9.3 17.9 与 12.19 不是同一指标

- 17.9 fps 来自 `smoke_obss003_edca.json` 的 `video_frames_acked=538` / 30 s；这是**客户端位图 ACK 率**。
- 12.19 fps 来自 `full100_gw.jsonl` 的 `video_frame=6083` / 499 s；这是**网关重组完成率**。
- 两者不能直接相减。应按同一指标比较：
  - 客户端 ACK：30 s 538/751 = 71.6%；500 s 5,873/12,500 = 46.98%；
  - 网关完成：30 s 的 EDCA 网关 ledger 未归档（`smoke_obss003_gw.jsonl` 对应的是 fixed 运行，240 帧/30 s，不能代表 EDCA）；500 s 6,083/12,500 = 48.66%。

### 9.4 48.66% 是“重组完成”，不是“可解码/可用”

- `full100_gw.jsonl` 的 6,083 个 `video_frame` 中，`decoded=true` 只有 5,209；`decoded=false` 有 874。
- 可用于模型的解码帧率是 5,209/12,500 = **41.67%**，不是 48.66%。
- 266 个完成帧的 `latency_ms > 100 ms`（最大 545.6 ms），说明网关的 100 ms 定时器有粒度漏洞：帧可以在两次 40 ms 检查之间完成，超过 100 ms 仍被记为完成。
- `video_expired` 6,723 是事件数，唯一 idx 是 6,001；有 722 个重复过期事件；193 个帧同时出现在 `video_frame` 和 `video_expired`。`video_expired` 不能直接当“唯一超时帧数”，`completed + expired` 也不能直接相加做 P95。

### 9.5 frame age 的口径

- 网关 `latency_ms = done - first`，`first` 是**第一个分片到达网关**的时间；它不是采集/编码时间到模型输入的时间。
- 因此 91.22 ms 是“重组窗口”，不是仿真意义的 frame age；跨端时钟/源采集时间戳尚未实现。
- 在 T1 的两跳链路上，第一个分片到达前的排队时延被排除在外，frame age 会被低估。

## 十、代码审查重点

| 文件 | 审查点 |
|---|---|
| `fleet/rtc_camera_client.py` | `--iface` 是笔记本有线口；`video_mac_*` 在归档长跑为 0；确认 OW3 agent 是否启动、UDP 9999 是否可达 |
| `fleet/rtc_gateway_orin.py` | `_on_ap_mac_event` 的“last Wi-Fi hop”假设；`mac5g` 与 `ap_mac` 双路事件聚合；T2 中 OW1 5G 不在路径 |
| `fleet/reliable.py` | `on_mac_ack` 的 hop 语义；`mac_rto=600 ms` 是否适合回答 E2E；第一跳 ACK 不应抑制末跳重传 |
| `fleet/rtc_fb_agent.c` | role/filter 与 iface；OW3 归档零事件；OW2 未部署；`skb→tag` 关联是否在目标内核生效 |
| `fleet/ow3_edca.sh` | T2 仍作用在 `lan2`；`tc -s filter` 计数为 0 的原因未查清 |
| `fleet/ow3_main_rate.sh` | T2 默认速率未固定；MCS9 是 T1 补偿，需在 T2 做消融 |
| `fleet/ow1_obss_policy.sh` | 只影响 OBSS STA；不要当 RTC 路由修复 |
| `fleet/obss_flows.py` | T2 中 OW4 `lan3` 无载波；确认 OBSS 只走空口；T1 中 OW4 LAN 桥接混杂 |
| `fleet/sim_metrics.py` | `video_frame` 含 `decoded=false`；`video_expired` 重复；`completed+expired` 重复计数；frame age 是重组时延 |

## 十一、当前最高优先级任务

### P0-0：确认 T2 拓扑并重定基线（最高优先级）

1. 只读核查当前拓扑：
   - OW2 `lan2`/`lan3` carrier、`brctl show` 是否包含 `phy0.1-sta0`；
   - OW1 `lan2`/`lan3` carrier、`brctl showmacs` 的 `lan2` 端口是否有 OW2/OW3/笔记本 MAC；
   - OW4 `lan3` carrier 是否为 0；
   - OW3 `phy0.0-sta0` 是否仍是唯一 RTC 无线跳。
2. 确认 T2 后，用**默认配置**跑 30 s 和 500 s 视频基线（不固定 MCS9、不做 EDCA 覆盖、不加载 OBSS 策略路由），1 s 采样 OW3 TX MCS、OW2/OW3 CCA、OW1/OW2 端口计数、OBSS offered。
3. 只有在 T2 基线上，才逐个加回 MCS9、EDCA、策略路由，量化每个旋钮的收益。
4. 不要先重跑 100 题；不要先改协议；不要把 T1 的 17.9/12.19 当 T2 基线。

### P0-1：T2 长跑稳定性（在 P0-0 之后）

- 如果 T2 默认基线在 500 s 内仍掉点，再查 OW3 MCS、CCA、EDCA、OBSS。
- 用同一指标比较 30 s 和 500 s：客户端 ACK 率与网关完成率分开报告；同时报告 `decoded=true` 的可用帧率。
- 记录 `video_expired` 唯一帧数，不要用事件数。

### P0-2：动态 FEC 修复

- 包级 loss 估计，替代应用缺片 + 10 s max；
- `fec_rate` 上限；
- 独立 XOR/RS 多校验，替代同一 XOR 多副本；
- 在 T2 上重跑固定 30–60 s，验收 `fec_rate < 1.0`、FEC/分片 < 0.3、完成帧不低于 no-FEC。

### P1：对照与仿真对齐

- P1-1：T2 同条件 TCP/WebSocket、UDP 视频完整 0.03× 对照；
- P1-2：仿真 `l2-max-packet=1400` 基线；
- P1-3：OW2 AP 反馈真机部署验证（需要 OW2 合并内核/模块；只反馈，不做队列/EDCA 调度）；
- P1-4：严格 frame age（源采集时间戳 + 跨端时钟）。

## 十二、工作规则（必须遵守）

1. **不要重复已完成的工作**：L2 链路、100 ms deadline、FrameAck、组 ACK/RTX、固定 10+1、kernel tracepoint、OW1 移植都已经做过。
2. **不要擅自推翻现有技术方案**：L2-over-MAC、固定 10+1 作为当前基线、OW2 只反馈不调度。
3. **修改前先理解调用链**：读 `docs/03_code_guide.md` 和对应源码；不要只看函数名。
4. **修改前检查 Git 状态**：不要覆盖/清理仓库根目录用户原有的未提交文件；不要动 `backups/`、`inventory.json`、`captures/`、私钥、RDP。
5. **修改后必须测试**：至少跑相关单元测试；真机实验必须记录配置、命令、原始数据、结论。
6. **不要把计划写成已完成**：状态必须区分“已完成且已验证 / 已完成未验证 / 正在进行 / 尚未开始 / 待确认”。
7. **所有重要工作持续更新到 `docs/` 和 Git**：新实验放 `docs/experiments/`，结果进 `docs/06_experiment_results.md`，问题进 `docs/07_issues_and_solutions.md`，待办进 `docs/09_todo.md`。
8. **不要擅自 push**：只有用户明确授权才 push；不得 force push。
9. **不要编造数据**：没有原始 JSON/JSONL/日志支撑的结论写“待确认”。
10. **不要混口径**：T1/T2/T0、旧协议/新协议、3/4 STA、200/100 ms、动态/固定 FEC 不能放在同一张对比表里。
11. **任何新实验前先记录拓扑证据**：`ip link`、`cat /sys/class/net/*/carrier`、`brctl show`、`brctl showmacs`、`iw dev`。OpenWrt BusyBox 可能不支持 `ip -br`，用保守命令。
12. **不要未经核实把 OW4 `lan3` 接回 RTC `br-lan`**；T2 的 OBSS 隔离依赖它保持断开。

## 十三、没有纳入 Git 的资料

- `backups/`：FIT/模块等大文件，未提交；位置和 md5 见 `docs/02_environment.md`：
  - `ow1_fit_20261201.bin`（md5 `3c5442cc3093fb929bf79ed6d7d13dfb`）
  - `ow3_fit_20261201.bin`（md5 `478d3eaeefbeb51387dede826ff2e93b`）
  - `ow3_modules_20261201.tar.gz`
- `fleet/inventory.json`：含测试床凭据，已排除；
- `fleet/captures/`、`fleet/keys/`、`*.pcap`、`*.rdp`、`*.cmd`：已排除；
- Orin `/tmp` 下的大日志（如 `/tmp/full100_gw.log`）未提交，记录中标注位置；
- 旧协议 0.14× 100 题的部分 Temp 原始文件已被系统清理，只有旧报告汇总。

## 十四、建议的第一个动作

先做只读审计，不要先改代码：

```sh
cd "D:\Desktop\AI 辅助对话\rtc-over-wifi-2026-12"
git status
git log -1 --oneline
```

然后按顺序读 `docs/11_topology_correction.md`、`docs/01_architecture.md`、`docs/10_handoff.md`、`docs/09_todo.md`、`docs/00_project_overview.md`、`docs/05_experiment_design.md`、`docs/06_experiment_results.md`、`docs/03_code_guide.md`。

读完后，向用户报告：

- 当前 Git 分支/commit；
- 当前是 T2 单跳、T1 两跳还是其他状态；
- OW2 `phy0.1-sta0` 是否仍不在 `br-lan`；
- OW4 `lan3` 是否仍无载波；
- OW3 `phy0.0-sta0` 是否仍是唯一 RTC 无线跳；
- 你准备执行的 P0-0 只读核查命令和预计时长。

在用户确认前，不要开始长时间实验，不要 push，不要修改核心协议。
