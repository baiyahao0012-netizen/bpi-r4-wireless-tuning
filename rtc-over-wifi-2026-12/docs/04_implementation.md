# 04 已实施修改

**最后更新：2026-12-07**

状态定义见 [README](README.md)。本文件只写真实改过的代码/配置；计划项不写进“已完成”。

## 1. L2 RTC 协议与视频/文本链路

**文件**：`fleet/rtc_proto.py`、`fleet/rtc_camera_client.py`、`fleet/rtc_gateway_orin.py`

**修改前问题**：旧 demo 的视频/文本走 IP，无法与仿真 L2 对照；需要自定义 EtherType、tag、ACK、FrameAck、FEC。

**实现**：

- `0x88B5` 视频、`0x88B6` 问答、`0x88B7` 控制/位图/FrameAck、`0x88B8` 应用 ACK；
- RTCP 头 `magic/ver/type/tag/t_send`；tag 在整帧 offset 20；
- 视频分片、问题、回答 chunk、ACK、组位图、FrameAck、FEC 结构；
- 客户端 H.264 编码、分片、FEC、发送、ACK/重传；网关重组、解码、vLLM、回答。

**验证**：真机视频/问答链路打通；100 题旧协议、短测新协议均有数据。**已完成且已验证**。注意：2026-12-07 的 100 题/短测属于 T1 两跳，不是 T2 单跳；协议本身与拓扑无关。

## 2. 100 ms deadline、FrameAck、组 ACK/RTX

**文件**：`rtc_camera_client.py`（`_on_video_ack`、`_handle_video_mac_event`）、`rtc_gateway_orin.py`（`_send_video_ack_locked`、`_finish_frame_locked`）

**实现**：

- 网关每 40 ms 发 `0x88B7` 帧位图；完整/超时发 FrameAck；
- 客户端按 `video_deadline_ms=100` 判定；组 RTX；`video_rto_ms`；最大轮数；
- OW3 `wifi_dscp` 事件中的 `acked=0/dropped=1` 可触发单分片立即补发（`_handle_video_mac_event`）。

**验证**：应用位图/FrameAck 路径已验证（固定 10+1 无 OBSS 626/626；T1 0.03× 30 s 客户端 ACK 538/751）。**但归档长跑 `video_mac_* = 0`，MAC 快路径没有实际生效**；538 是 T1 客户端 ACK，不是网关完成，也不是 T2 单跳。**状态：应用位图已完成且验证；MAC 快路径已完成但未在长跑验证。**

## 3. 动态 FEC 表与自激

**文件**：`fleet/webrtc_fec_table.py`、`rtc_camera_client.py`

**实现**：按仿真 `FEC_ARRAY`/`ADJUST_RTT` 计算 `fec_rate`；按组 `count=round(group*rate)` 发同一 XOR 副本。

**验证结果**：真机 0.03×/动态模式 `fec_rate` 1 秒内到 1.0，25 s 发 13,401 个 FEC、仅恢复 95 缺片；626 帧仅 84 完成。**已完成但验证失败**。详见 [FEC_SELF_EXCITATION_2026-12-07.md](FEC_SELF_EXCITATION_2026-12-07.md)。

## 4. 固定 10+1 FEC

**文件**：`rtc_camera_client.py`

**实现**：新增 `--fixed-fec --fixed-fec-group 10 --fixed-fec-count 1`；不读动态表；每组最多 10 数据 + 1 XOR。

**验证**：T1 无 OBSS 25 s：626/626 帧、0 dropped、1,662 FEC（12.0%）；T1 0.03× 30 s 客户端 ACK 538/751。**已完成（T1 两跳历史）**；T2 单跳需重跑。

## 5. OW3/OW1 `wifi_dscp` RTC 扩展与内核移植

**文件/脚本**：`fleet/apply_rtc_feedback.py`、`fleet/make_rtc_patch.py`、`docs/OW1_MERGED_KERNEL_PORT.md`

**实现**：

- mac80211 5 个文件：`ieee80211_i.h`、`trace.h`、`tx.c`、`rx.c`、`status.c`；
- 识别 `0x88B5/6/7/8`、解析 tag（payload offset 6 / 整帧 20）、trace 字段 `tag/dropped/ts_real`、ENQ/DEQ/ACK/RX；
- `mac80211.ko` md5 `f452c68ca1085362cf3b8b1dacc8b9f3`；
- OW1 用 OW3 的合并 FIT + `/lib/modules/6.6.73` 克隆，恢复 OW1 配置。

**验证**：OW3/OW1 `wifi_dscp` format 含 tag/dropped/ts_real；l2ping 事件；OW1 5G ACK 有 agent 记录。**已完成且已验证**（但 361 patch 文件缺失，当前以脚本为可复现源）。**拓扑注意**：OW1 5G ACK 在 T1 是回答下行第一跳，不是末跳；T2 中 OW1 5G 不在 RTC 数据路径。不能把它当“端到端/末跳送达”。

## 6. OW2 AP 反馈（只反馈，不调度）

**文件**：`rtc_fb_agent.c`、`rtc_fb_events.py`、`rtc_gateway_orin.py`、`reliable.py`、`start_fb_agent.sh`

**实现**：

- agent `--role ow2_ap`、`--iface`、filter ans；`reserved` 写角色；
- 网关 `_on_ap_mac_event`：ENQ→`on_mac_enq`，DEQ→`on_mac_deq`，ACK 成功→`on_mac_ack`（短 RTO 延后到 600 ms），失败/drop→`retry_now`；
- 不做 OW2 队列/EDCA/AI-first 调度。

**验证**：离线 `test_ap_feedback.py` 5/5；**2026-12-07 已在 OW2 刷合并 FIT/模块并真机验证**：`wifi_dscp` 可用，`rtc_fb_agent --role ow2_ap` 事件到达网关，`ap_mac_acked/queue_ms/ack_ms/retry` 正常。受 4addr 回声影响，9 次发送产生 18 个 AP TX ACK（见 [07](07_issues_and_solutions.md) 问题 22/25），应用层去重可吸收。OW2 重启后 5G STA 会重新进桥，需再次 `brctl delif br-lan phy0.1-sta0`。**状态：已完成且真机验证。**

## 7. OW3 主链路工作点修复

**文件**：`ow1_obss_policy.sh`、`ow3_main_rate.sh`、`ow3_edca.sh`、`obss_tools.c`

**问题**：

- OW1 策略路由丢失：`.150/.154/.157` 上行全走 `sta7`，OW2 CCA 86.3%；
- OW3 TX 掉到 6 Mbps，6 Mbps 视频自堵；
- 视频默认 BE，和 OBSS 同队。

**修复**：

- OW1 `ip rule/table 200/204/207`；
- OW3 `iw set bitrates eht-mcs-2.4 9`；
- OW3 `lan2` ingress tc/skbedit：`0x88B5`→5、`0x88B6`→4、`0x88B7/8`→6；
- 重建 `udp_rate/tcp_rate/tcp_sink`，修正 `udp_rate -n` 总速率语义。

**验证**：T1 30 s 冒烟从 111/751 提升到 **538/751（客户端 ACK，17.9 fps）**；OW2 CCA 86.3→74.9%。**已完成（T1 两跳历史）**；538 不是网关完成，T2 需重新做默认基线 + 消融。

## 8. 模型名 Bug

**文件**：`rtc_gateway_orin.py`

**问题**：默认 `qwen3-vl-2b-instruct`，Orin vLLM 实际 `qwen2.5-vl-3b-instruct`；404 被流式解析跳过，65 题全空回答。

**修复**：默认改为 `qwen2.5-vl-3b-instruct`；非 200 打印并写 ledger。**已完成且已验证**（30 s 冒烟正常回答）。

## 9. 指标统计

**文件**：`fleet/sim_metrics.py`

**实现**：从客户端 JSON + 网关 ledger 计算视频投递率、frame age P95、TTFT/ITL/E2E、格式/正确率、FEC 开销/恢复。**已完成**；完整 100 题结果见 [06_experiment_results.md](06_experiment_results.md)。**口径限制**：`video_frame` 含 `decoded=false`；`video_expired` 有重复事件和完成/超时重叠；frame age 是重组窗口，不是采集到模型输入；17.9 与 12.19 不是同一指标。详见 [11](11_topology_correction.md)。

## 10. 架构观测边界优化（2026-12-07，T2）

**文件**：`rtc_proto.py`、`rtc_camera_client.py`、`rtc_gateway_orin.py`、`rtc_fb_agent.c`、`rtc_fb_events.py`、`fb_receiver.py`、`experiment_preflight.py`

**实现**：

- `0x88B7` 子类型 8：客户端 bitmap-request；网关 `_on_video_ack_req` 立即回当前位图；
- 客户端 PTO：默认 50 ms 首探、15 ms 间隔、最多 2 次；无位图到期放弃，不盲发整组；
- 视频 RTX 与仿真对齐：**只重传未 ACK 分片**；每分片最小间隔 15 ms；`--video-group-rtx` 废弃为 no-op；
- 网关 `ack_rounds` 修复：非 final 发送自增、3 轮封顶；
- 文本口径与仿真一致：回答缓冲 `depth=64`、`max_sends=9`（首发+8 次重发）；
- agent v2：事件尾追加 `event_seq/agent_id`，独立 pthread 心跳（`'RTCH'`，500 ms，分类计数）；
- `fb_receiver.FeedbackReceiver`：256 位窗口去重、乱序容忍、过期过滤、gap/丢失统计，客户端/网关共用；
- `experiment_preflight.py`：新增 OW1 lan2/lan3、OW2 lan2、Orin eno1、Orin→OW2 ping、OW2 5G STA 防环检查；`--allow-ow2-merged`/`--allow-5g-bridge` 开关；
- 网关启动查询 `/v1/models`，模型名不匹配时告警；默认 `Qwen/Qwen3-VL-2B-Instruct`。

**验证**：单测 26 项通过；真实 T2 拓扑快测（合成客户端）视频 PTO 3 帧 `ACKREQ_OK`、网关 `served=3`/3 轮封顶/100 ms 过期；OW3 agent v2 真机收到 ENQ/DEQ/ACK/RX + 心跳。详见 [experiments/EXP-2026-12-07-P0-PTO-E2E.md](experiments/EXP-2026-12-07-P0-PTO-E2E.md)。

**限制**：真实笔记本客户端 E2E 未做；OW2 合并内核/AP 反馈已部署验证，但 4addr 回声导致每帧双发（应用层去重可吸收）；A-MSDU 粒度未完整审计；未做长跑。**状态：已完成且已验证（离线单测 + T2 真实拓扑合成快测 + OW2 AP 反馈）；真实客户端 E2E 待执行。**

## 11. OW2 mac80211 500 ms TXQ 寿命 + dropped 反馈（2026-12-08，已完成并真机验证）

按仿真 ns-3 `WifiMacQueue MaxDelay=500 ms` 的语义，在 OW2 的 mac80211 TXQ 增加队列寿命检查：

- **补丁**：`fleet/500-rtc-txq-lifetime.patch`。复用 `info->control.enqueue_time`（codel 时钟），
  在 `ieee80211_tx_dequeue()` 的 `fq_tin_dequeue()` 之后逐帧检查，超过
  `rtc_txq_lifetime_ms`（默认 500，0=关闭，模块参数）即 `ieee80211_free_txskb()`；
  丢弃走 `ieee80211_report_used_skb(dropped=true)`，`wifi_dscp` ACK 段发出
  `acked=0, dropped=1`，agent 按 skb 关联回 ENQ tag，网关 `retry_now` 立即重发。
- **模块**：backports-6.12.6 + 354 DSCP tracepoint + `apply_rtc_feedback.py` RTC 扩展
  + 360 WDRR + 500 ms 补丁；`mac80211.ko` md5 `dc8663959b172a46dd4bacdb48bdc3bd`，
  vermagic `6.6.73 SMP mod_unload aarch64`，`__this_module=0x480`，未定义符号与 f452 完全一致。
- **部署**：2026-12-08 替换 OW2 `/lib/modules/6.6.73/mac80211.ko`（f452 备份可回滚）；
  `uci delete wireless.rtc_sta5.network` 持久化移除了 5G STA 桥接。
- **验证**（`param=3 ms` 测试）：UDP 洪泛 746,941 包/8 s 下，OW2 产生 53 个 `dropped=1`，
  网关 49 次 `ap_mac_retx` 立即重发，agent 心跳 60/30 s；恢复 `param=500`。
  详见 [experiments/EXP-2026-12-08-OW2-TXQ-500MS.md](experiments/EXP-2026-12-08-OW2-TXQ-500MS.md)。
- **仿真口径文本可靠（2026-12-08 追加）**：`ReliableBuffer` 新增 `mac_reliable` 模式（网关默认）：
  无应用 ACK、无 RTO 重发；`AckedMpdu → 删缓冲`、`DroppedMpdu/MacTxDrop → 立即重发（≤8 次）`；
  `--text-watchdog-ms`（默认 2000）仅为 trace→agent→UDP 事件通道的兜底（0=纯仿真）；
  `--text-app-reliable` 可回旧口径。真机：干净信道 10 问 = 恰好 10 次发送（旧口径 90 次）；
  洪泛下 28 drops → 26 次立即重发、8 条投递（attempts 1–3）、2 条预算耗尽 expired。
  单测 `fleet/test_reliable_mac_mode.py` 6 项通过。
- **限制**：真实笔记本客户端 + 应用 ACK 的完整 E2E 仍待做（应用 ACK 仍被接受但不再是正确性依赖）。
  构建坑见 [13_ow2_mac80211_build.md](13_ow2_mac80211_build.md)。
- **视频绝对 deadline（2026-12-08 晚）**：网关改为绝对时间——帧首片到达记 `deadline_mono =
  t_first + 100 ms`，所有处理点（分片/FEC/完成）先查 `now >= deadline` 立即过期；
  另设「最早 deadline 单次定时器」兜底无事件帧；完成但超期的帧不解码、不发 FrameAck，
  计入 `video_late_dropped`（与 `video_expired` 区分）。位图仍按文档口径周期发送（40 ms），
  与过期判定解耦。
- **队列模型对齐（2026-12-08 晚）**：内核 `rtc_txq_max_pkts`（默认 500）实现 ns-3 MaxSize
  的 tail drop（`dropped=1`）；agent 把 MAC 重试失败（`acked=0`）归一化为 `dropped=1`
  （DroppedMpdu(retry-limit)）；加上 500 ms 寿命，仿真三种 drop 原因全部对齐。
  审计（`wifi_dscp` 新增 `ampdu/amsdu` 字段）：文本/洪泛流量无 A-MSDU/A-MPDU 聚合，
  事件与发送 1:1 闭合；同时修复 ACK 阶段无过滤（洪泛 58.7 万条→43 条）。
  详见 [EXP-2026-12-08-MSDU-AUDIT-QUEUE.md](experiments/EXP-2026-12-08-MSDU-AUDIT-QUEUE.md)。
- **应用 ACK 移除（2026-12-08 晚）**：客户端默认不发 `0x88B8`（`--app-ack` 可开），
  网关不解析不计数——文本可靠性完全由 AP MAC 事件裁决，与仿真一致。
- **视频 deadline 基准对齐（2026-12-08 深夜）**：改用发送端 `t_send_ns`（≈仿真 encodeTime）
  +100 ms 计算 deadline（跨机墙钟偏差 <2 s 时生效，否则回退首片到达）；短测（合成视频、
  FEC 10+0、250 帧）`encode_base=250/arrival_base=0`、零过期零重复。
- **事件通道按仿真简化**：agent 默认 v1 44 B（无 seq/agent_id、无心跳），网关 watchdog
  默认 0；两个架构盲区（下行 MAC 送达但客户端未收到、上行发出但网关未收到）只加统计：
  客户端 `stats.answers_rx/questions_sent_qids`、网关 ledger `question` 事件、
  `fleet/blind_metrics.py` 对比输出，不参与可靠性决策。
