# 10 AI 交接文档

**最后更新：2026-12-07（拓扑纠错）**

> **先读 [11_topology_correction.md](11_topology_correction.md)。** 本文件是交接摘要，不替代拓扑事实源。原有文档把 T1 两跳写成了“当前单跳”，这是本次纠错的核心；新 AI 不得再沿用旧拓扑。

## 1. 项目是什么

RTC/实时视频问答在 Wi-Fi 上的传输研究。终端（笔记本）采集 720p25 视频并提问，经 Wi-Fi 到 Orin 的 Qwen/Qwen3-VL-2B-Instruct（目标模型；2026-12-07 实测 vLLM 仍 serving `qwen2.5-vl-3b-instruct`，切换需重启）推理，答案流式返回。对比：

- 传统五层栈：视频 UDP/IP、文本 WebSocket/TCP；
- RTC-over-MAC：视频/文本直接走 802.11 L2 自定义 EtherType（0x88B5/0x88B6）。

仿真在 ns-3 `wifi-mixed-traffic`；真机是 BPI-R4 多节点 + OW4 OBSS + Orin AGX。

## 2. 最终目标

- 在 2.4G 真机上复现仿真的 L2 vs 五层栈对照；
- 复现 100 ms deadline、FrameAck、组 ACK 位图、组 RTX、动态 FEC；
- 通过 OBSS 强度扫描找到 20→16 fps 工作点；
- 明确区分：OW2 不可改、硬件/频段/规模限制、软件未实现；
- 用仿真口径（帧投递率、frame age P95、E2E P95、TTFT/ITL、正确率）报告，而不是只看 ACK fps。

## 3. 拓扑：T2 / T1 / T0

### 3.1 T2 当前实测（单跳 2.4G）

```text
笔记本 192.168.240.10
  --有线 1G--> OW3 lan2（br-lan 192.168.240.13）
  --2.4G ch11 EHT20--> OW2 phy0.0-ap0（br-lan 192.168.240.12）
  --有线 1G lan2--> OW1 lan2（br-lan 192.168.240.11）
  --有线 1G lan3--> Orin eno1（192.168.240.20）
```

- OW3 `phy0.0-sta0` 是**唯一 RTC 无线跳**。
- OW2 `lan2` 有载波，接 OW1 `lan2`；OW2 `lan3` 无载波。
- OW2 `phy0.1-sta0` 仍关联 OW1 `RTC-LINK-5G`，但**没有桥进 `br-lan`、没有 IP、不承载 RTC 数据**。
- OW4 `lan3` 无载波；OW4 只做 2.4G OBSS AP。
- OW1 的 5G AP 仍开着，但 T2 不承载 RTC 数据；`.150/.154/.157` 是 OBSS STA，不是 RTC 客户端。

### 3.2 T1 归档实验数据（两跳无线）

```text
笔记本 --有线--> OW3 --2.4G--> OW2 --5G--> OW1 --有线--> Orin
```

- OW2 `lan3` 未接；OW2 用 5G STA 回 OW1，5G STA 当时被桥进 `br-lan`。
- 审计时 OW1 `lan2` 还接过 OW4 `lan3`，OW4 LAN 被桥进 RTC `br-lan`；这是已知混杂因素，逐次实验状态待核实。
- **2026-12-07 的 30 s、500 s、100 题、FEC 对照数据都属于 T1，不是 T2 单跳。**

### 3.3 T0 目标单跳

与 T2 数据路径相同。T2 已接近 T0，但**尚未重跑基线**；T2 是“拓扑已修正、数据未重定基线”的状态。

详见 [11_topology_correction.md](11_topology_correction.md)。

## 4. 当前完成度（2026-12-07）

### 已完成且已验证（与拓扑无关或已单独验证）

- L2 视频/文本/ACK/FrameAck/组位图/组 RTX 真机链路；
- 固定 10+1 FEC 编解码/单缺片恢复（T1 无 OBSS 626/626、0 dropped）；
- 动态 FEC 自激机制（T1 复现：25 s、13,401 FEC、84/626 帧）；
- OW3/OW1 `wifi_dscp` RTC 扩展、OW1 合并内核移植；
- 模型名 404 bug 修复（历史：`qwen2.5-vl-3b-instruct`）；当前默认已改为
  `Qwen/Qwen3-VL-2B-Instruct`，启动会查询 `/v1/models` 并在不匹配时告警；
- **2026-12-07 T2 防环与速率恢复**：OW2 `brctl delif br-lan phy0.1-sta0`，
  Orin→OW2 0% 丢包/无重复、RTT 0.057/0.565/0.760 ms；OW3 TX 154.8 Mbps；
- **视频 P0/P1**：`0x88B7` bitmap-request、客户端 PTO、仅未 ACK 分片重传、
  每分片 15 ms 间隔、网关 `ack_rounds` 3 轮封顶；
- **MAC 事件 v2**：agent `event_seq/agent_id` + 500 ms 心跳 + `fb_receiver`
  去重/乱序/过期/丢失统计；OW3 真机验证 ENQ/DEQ/ACK/RX + 心跳；
- **预检**：`experiment_preflight.py` 增加 OW1 lan2/lan3、OW2 lan2、Orin eno1、
  Orin→OW2 ping、OW2 5G STA 防环检查、OW2 时钟检查。
- **OW2 合并内核/AP 反馈（2026-12-07）**：OW2 刷入 OW3 合并 FIT/模块
  （备份已留存），`wifi_dscp` 可用；`rtc_fb_agent --role ow2_ap` 事件到达网关，
  `ap_mac_acked/queue_ms/ack_ms/retry` 正常。注意 4addr 回声使 9 次发送产生
  18 个 AP TX ACK（见问题 22/25）。
- **OW2 500 ms TXQ 寿命（2026-12-08）**：自制 `mac80211.ko`（md5 `dc8663…`，
  backports-6.12.6 + 354 + RTC 扩展 + 360 + 500 ms 补丁，vermagic 与 f452 一致）。
  真机验证：拥塞下 53 个 `dropped=1`、网关 49 次 `retry_now` 立即重发；
  `rtc_txq_lifetime_ms` 默认 500（0=关闭）。构建见
  [13_ow2_mac80211_build.md](13_ow2_mac80211_build.md)，实验见
  [EXP-2026-12-08-OW2-TXQ-500MS.md](experiments/EXP-2026-12-08-OW2-TXQ-500MS.md)。
- **文本可靠改为仿真口径（2026-12-08）**：`ReliableBuffer.mac_reliable` 模式（网关默认，
  `--text-app-reliable` 回旧口径）：无应用 ACK / 无 RTO，AP MAC 事件唯一裁决
  （ACK→删缓冲，drop→立即重发 ≤8 次）；`--text-watchdog-ms` 仅事件通道兜底（0=纯仿真）。
  真机：干净信道 10 问=10 次发送；洪泛 28 drops→26 立即重发、2 条预算耗尽 expired。
  真实客户端 E2E 仍待做。
- **视频绝对 deadline + 队列模型 + 审计（2026-12-08 晚）**：帧 deadline=t_first+100 ms 事件驱动、
  最早 deadline 单次定时器兜底、超期完成帧 `video_late_dropped`；`rtc_txq_max_pkts=500`
  tail drop + agent `acked=0→dropped=1` 归一化（仿真三种 drop 原因齐）；`ampdu/amsdu` 审计
  结论：当前配置无聚合、事件 1:1；修复 ACK 阶段无过滤（58.7 万→43 行）。
  应用 ACK 默认移除（`--app-ack` 可开）。OW2 模块 md5 `7db32f95…`。
- 100/100 回答作为 T1 系统联调结果（53 正确、67 格式）。

### 已完成但尚未验证 / 口径受限

- **T2 单跳基线**：拓扑已确认，但 30 s/500 s 未重跑；
- **真实笔记本客户端 E2E**：P0/P1 目前只在 OW3 合成客户端上验证；Windows/Npcap
  真实客户端 + 真实计时尚未跑；
- **A-MSDU/A-MPDU 粒度审计**：未做；ENQ 数 vs ACK 数、`dscp=0`/orphan 比例待统计；
- **回答重复投递**：网关 ledger 9 次发送，OW3 收到 18 帧；疑似 OW2 AP/VLAN 4addr
  回声；应用层去重可吸收，但浪费空口，待改 AP 配置后复测；
- **T2 长跑**：30 s/500 s 稳定性未复测；
- **MAC 快路径**：归档长跑 `video_mac_* = 0`，`full100_gw.jsonl` 无 `ap_mac`/`mac5g` 事件；长跑实际只用了 `0x88B7` 位图 + 应用 ACK/RTO；
- **OW2 AP 反馈**（`--role ow2_ap`、`_on_ap_mac_event`、`ReliableBuffer.on_mac_*`）：
  **2026-12-07 已部署到 OW2 并验证**（合并内核/模块 + agent）；
  受 4addr 回声影响，AP TX ACK 计数为实际发送的 2 倍，但事件语义/时延正确；
- **T1 的 17.9/12.19**：17.9 是客户端 ACK，12.19 是网关完成，不是同一指标；且都是 T1 两跳；
- **48.66%**：网关重组完成率，含 874 个 `decoded=false`；可用解码率 41.67%；
- **frame age**：网关“首分片到达→重组完成”窗口，不是采集到模型输入；
- **100 ms deadline**：网关 40 ms 定时器有粒度漏洞，266 个完成帧 `latency_ms > 100`；
- 全链路 2296 B/jumbo：工具已写，未实测。

### 尚未开始

- T2 同条件 TCP/WebSocket、UDP 视频完整 0.03× 对照；
- T2 的 30 s/500 s 默认基线 + MCS9/EDCA/策略路由消融；
- 独立 XOR/RS 多校验 FEC；
- 仿真 `l2-max-packet=1400` 基线；
- 字节级 `NetworkPacket/VideoPacket/DataPacket` + 56 B 文本头；
- 5G/18 STA/AP 调度复现；
- 严格源采集时间戳 + 跨端时钟 frame age。

## 5. 当前实验环境

```text
T2 当前：
笔记本 192.168.240.10 --有线--> OW3 2.4G STA 192.168.240.13
  --2.4G ch11--> OW2 2.4G AP 192.168.240.12
  --有线 lan2--> OW1 192.168.240.11 --有线 lan3--> Orin 192.168.240.20
OW4 OBSS-LOAD 192.168.2.1；笔记本 USB 192.168.2.126
```

- OW3/OW1 合并内核；OW2 为合并内核 + 2026-12-08 自制 `mac80211.ko`（500 ms TXQ 寿命）；OW4 OBSS AP。
- Orin 有线 `.20` 的 SSH 在 2026-12-07 异常；从笔记本走 `ssh root@192.168.3.203`，网关用 `--iface eno1`。
- vLLM：目标 `Qwen/Qwen3-VL-2B-Instruct`，`127.0.0.1:8000`；当前实测仍
  `qwen2.5-vl-3b-instruct`，切换前网关会告警。
- **分析假设**：AP↔算力平台（OW2↔OW1↔Orin）按**有线无损、零延时**处理；
  实测 1GbE、0% 丢包、RTT 0.565–0.9 ms。MAC 队列丢包可观测为
  `wifi_dscp` 逐帧 `acked/dropped/retry` + per-station/TID `aqm` 聚合计数；
  **没有逐包 AQM drop 事件**，也没有逐次重传时间线。
- 详细见 [02_environment.md](02_environment.md)。

## 6. 最重要的代码

| 文件 | 作用 |
|---|---|
| `fleet/rtc_camera_client.py` | 客户端视频/问题/FEC/ACK/重传；`--iface` 是笔记本有线口 |
| `fleet/rtc_gateway_orin.py` | Orin 网关重组/FEC/vLLM/回答/AP 反馈 |
| `fleet/rtc_proto.py` | 协议/头/tag |
| `fleet/reliable.py` | 回答可靠缓冲 + AP MAC 反馈 |
| `fleet/rtc_state.py` | 问题两级 ACK 状态机 |
| `fleet/webrtc_fec_table.py` | 动态 FEC 表 |
| `fleet/rtc_fb_agent.c` | OW3/OW1/OW2 trace_pipe agent |
| `fleet/obss_flows.py` | 9 类 OBSS + 策略路由 |
| `fleet/ow3_edca.sh` | OW3 `lan2` EDCA 映射 |
| `fleet/sim_metrics.py` | 仿真口径统计 |

调用链见 [03_code_guide.md](03_code_guide.md)。

## 7. 最近一次有效实验（T1，不是 T2）

**EXP-2026-12-07-OBSS003-FULL**

- T1 两跳、0.03×（1.485 Mbps，4 OBSS STA）、固定 10+1、100 ms、100 题、500 s；
- 100/100 回答、67 格式、53 正确；
- TTFT p50/p95 2,116/3,645 ms；ITL 71.3/263 ms；E2E 4,106/6,085 ms；
- 视频重组完成 6,083/12,500=48.7%；解码可用 5,209/12,500=41.67%；
- 网关超时事件 6,723、唯一帧 6,001；193 帧完成/超时重叠；266 个完成帧 >100 ms；
- FEC 33,017（12.2%），恢复 4,303；客户端分片重传 1,189；
- 原始：`obss003_full_100.json`、`full100_gw.jsonl`、`obss003_full_100_metrics.json`。

**注意**：

- 30 s 冒烟 538/751（71.6%）是**客户端 ACK**；500 s 12.19 fps 是**网关完成**；不能直接相减。
- 这是 T1 两跳历史数据；T2 单跳未重跑。
- 归档长跑 `video_mac_* = 0`，没有实际使用 MAC 快路径。

## 8. 已知坑（务必先看）

1. **拓扑**：当前是 T2 单跳；不要把 OW2 5G STA 当数据回程；T1 数据不能当 T2 单跳。
2. **MAC ACK 语义**：OW3 是视频上行末跳；T2 回答下行末跳是 OW2 2.4G（未部署 tracepoint）；OW1 5G 不是 T2 末跳，T1 中也只是第一跳。
3. **动态 FEC 自激**：不要直接开动态 FEC 跑长测；用 `--fixed-fec --fixed-fec-group 10 --fixed-fec-count 1`。
4. **OW3 TX 可能掉到 6 Mbps**：跑前用 `fleet/ow3_main_rate.sh`，并确认 `iw dev phy0.0-sta0 link` TX 在 100+ Mbps；但 T2 默认基线应先不固定 MCS9。
5. **OW1 策略路由会丢**：跑 OBSS 前用 `fleet/ow1_obss_policy.sh`；`.150/.154/.157` 不能全走 sta7。它只影响 OBSS STA，不是 RTC 路由修复。
6. **EDCA 是否真生效需确认**：`tc -s filter show dev lan2 parent ffff:` 的 `Sent` 可能为 0；30 s 结果不能证明所有帧都分类。
7. **模型名必须与 vLLM `/v1/models` 一致**；目标 `Qwen/Qwen3-VL-2B-Instruct`，当前服务器仍是 `qwen2.5-vl-3b-instruct`。错误名会 404；网关已加启动自检告警。
8. **Orin 走 `.203` 管理**；`.20` SSH 可能异常。
9. **0.03× 不是信道利用率**；CCA 仍可能 70–86%。
10. **旧协议/新协议、T1/T2、3/4 STA、200/100 ms、动态/固定 FEC 不能混表**。
11. **FEC 同 XOR 多副本只补 1 片**；增加 count 不等于增加恢复能力。
12. **`udp_rate -n` 是每周期包数，不是倍率**；重建工具时不要写错。
13. **OBSS 工具在重启后丢失**：源码 `obss_tools.c` + `build_obss_tools.sh`，二进制在 `backups/`（Git 忽略）。
14. **OW2 station dump/7 vif**：只有 3 个 OW1 vif 稳定可用，不要按 7 个算。
15. **48.66% ≠ 可用率**：含 874 个 `decoded=false`；可用解码率 41.67%。
16. **`video_expired` 6,723 是事件数**：唯一帧 6,001；193 帧完成/超时重叠；不要直接相加做 P95。

## 9. 怎么跑（T2 默认基线优先）

```sh
# 0) 只读拓扑核查（OpenWrt BusyBox 可能不支持 ip -br）
ssh root@192.168.240.12 'ip link show; brctl show; brctl showmacs br-lan'
ssh root@192.168.240.11 'ip link show; brctl show; brctl showmacs br-lan'
ssh root@192.168.240.13 'ip link show; brctl show; iw dev phy0.0-sta0 link'
# 确认 OW2 br-lan 不含 phy0.1-sta0；OW2 lan2 carrier=1；OW2 lan3=0；OW4 lan3=0

# 1) T2 默认基线：先不要 MCS9/EDCA/策略路由
# 2) Orin 网关（从 .203 进）
ssh root@192.168.3.203
cd /tmp/rtc_demo
PYTHONPATH=/tmp/rtc_demo/pyav_pkgs:/tmp/rtc_demo python3 rtc_gateway_orin.py \
  --iface eno1 --laptop-mac 40:c2:ba:52:70:95 \
  --model qwen2.5-vl-3b-instruct \
  --ledger /tmp/run_gw.jsonl

# 3) 客户端
python fleet/rtc_camera_client.py \
  --video D:\Download\dataset_ref\video.mp4 \
  --questions D:\Download\dataset_ref\questions.csv \
  --sample 1 --max-questions 0 --duration 0 --no-preview \
  --fixed-fec --fixed-fec-group 10 --fixed-fec-count 1 \
  --label t2_default --output t2_default.json

# 4) 指标
python fleet/sim_metrics.py --client t2_default.json --gateway run_gw.jsonl
```

**消融顺序（T2）：**

1. 默认配置 30 s + 500 s；
2. 加 OW3 MCS9，重跑；
3. 加 OW3 EDCA，重跑；
4. 加 OW1 策略路由 + OBSS 0.03×，重跑；
5. 每次只改一个变量，记录 `iw link`、CCA、`tc` 计数、`brctl showmacs`。

## 10. 下一步最应该做什么

**P0-0：确认 T2 拓扑并重定基线。** 不要先跑 100 题，不要先改协议。

1. 只读核查 OW2 `lan2`/`lan3`、`brctl show`、OW1 `lan2`/`lan3`、OW4 `lan3`、OW3 `phy0.0-sta0`；
2. T2 默认配置跑 30 s 和 500 s，1 s 采样 OW3 TX MCS、CCA、端口计数、OBSS offered；
3. 再逐个加 MCS9/EDCA/策略路由，量化每个旋钮；
4. 然后才谈 P0-1 长跑稳定性、P0-2 FEC、P1-1 TCP/UDP。

**P0-1：T2 长跑稳定性**（在 P0-0 之后）：

- 同一指标比较 30 s/500 s：客户端 ACK 率、网关完成率、`decoded=true` 可用率、唯一超时帧数分开报告；
- 不要用 T1 的 17.9/12.19 当 T2 基线。

## 11. 限制/规则（新 AI 必须遵守）

- 不要重复已完成的 L2 链路、deadline、FrameAck、固定 10+1、kernel tracepoint、OW1 移植；
- 不要擅自推翻 L2-over-MAC 方案或改成“纯 UDP”；
- 不要修改 OW2 队列/EDCA/AI-first 后还声称“AP 未改”；
- 修改代码前先读 [03_code_guide.md](03_code_guide.md) 的调用链；
- 修改后必须跑对应单元测试；真机实验必须记录到 `docs/experiments/`；
- 不确定的写“待确认”，不要把计划写成完成；
- 不 push 远程仓库，除非用户明确授权；
- 不提交 SSH 私钥、RDP/密码、`fleet/inventory.json`、`fleet/captures/`、`backups/` 大文件；
- 重要结论必须能追溯到 JSON/JSONL/日志/代码；
- 任何新实验前先记录 `ip link`、`carrier`、`brctl show`、`brctl showmacs`、`iw dev`。

## 12. Git 状态

当前工作目录 `D:\Desktop\RTC over Wi-Fi` 本身**不是 Git 仓库**；交付归档进入已有仓库：

```text
本地克隆: D:\Desktop\AI 辅助对话
远程:     https://github.com/baiyahao0012-netizen/bpi-r4-wireless-tuning.git
分支:     handoff/rtc-over-wifi-2026-12-07（从 main 创建）
子目录:   rtc-over-wifi-2026-12/
纠错前基线: 3460c81
拓扑纠错 commit: bccf7ac（docs: correct network topology and update AI handoff）
当前 HEAD: 以 `git log -1 --oneline` 为准（可能包含后续文档小修）
```

- 该仓库 `main` 已有内核/驱动/RTC over MAC 历史；本次只新增/修改子目录，不覆盖已有提交/未提交工作；
- 本地 commit 完成后以 `git log` 为准；远程 push **未执行**（需用户明确授权）；
- 旧仓库的 `main` 和未提交文件属于用户工作，未被清理。
