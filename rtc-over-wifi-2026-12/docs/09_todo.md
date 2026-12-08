# 09 待办与后续计划

**最后更新：2026-12-07**

状态：**正在进行 / 尚未开始 / 待确认**。已完成项见 [04_implementation.md](04_implementation.md)。

## P0：结果可信度与可用性

### P0-0 确认 T2 单跳拓扑并重定基线

- **状态：拓扑已确认/防环已修复；30 s/500 s 基线尚未重跑**
- 背景：原文档把 T1 两跳写成当前单跳；T2 已改为 `OW3→OW2 2.4G→OW2 lan2 有线→OW1→Orin`。详见 [11_topology_correction.md](11_topology_correction.md)。
- 2026-12-07 已完成：OW2 `brctl delif br-lan phy0.1-sta0` 消除有线+5G 环路；Orin→OW2 0% 丢包、RTT 0.057/0.565/0.760 ms；OW3 TX 154.8 Mbps（EHT-MCS6 NSS2）。
- 仍需：T2 默认配置 30 s + 500 s 基线，1 s 采样 OW3 TX MCS、CCA、端口计数、OBSS offered。
- 消融：默认 → 加 MCS9 → 加 EDCA → 加 OW1 策略路由/OBSS；每次只改一个变量。

### P0-1 T2 长跑稳定性（在 P0-0 之后）

- **状态：根因高度相关已定位；长跑待复测**
- 事实：T1 30 s 客户端 ACK 538/751（17.9 fps）；T1 500 s 网关完成 6,083/12,500（48.7%，12.19 fps）。**两者不是同一指标，且都是 T1 两跳。**
- 2026-12-07：OW3 TX 6 Mbps 与“有线+5G 双路径环路”高度相关；消除环路后立即恢复到 154.8 Mbps。仍需同指标 30 s/500 s 复测确认无二次掉档。

### P0-2 动态 FEC 修复

- **状态：尚未开始**
- 需要：
  1. 包级 loss 估计，替代应用缺片 + 10 s max；
  2. `fec_rate` 上限（如 0.2–0.3）；
  3. 独立 XOR/RS 多校验，替代同一 XOR 多副本；
  4. 2.4G/1500B/100ms 上重跑固定 30–60 s，验收 `fec_rate < 1.0`、FEC/分片 < 0.3、完成帧不低于 no-FEC。
- 依赖：P0-0/P0-1 的 T2 稳定链路；`webrtc_fec_table.py` 可保留作控制骨架。

### P0-3 视频完成率/重传策略

- **状态：P0/P1 已实现；真实客户端 E2E 待做**
- 已完成：PTO/bitmap-request、仅未 ACK 分片重传、每分片最小间隔、`ack_rounds` 修复；单测 9 项 + T2 合成快测通过。
- **2026-12-08 已完成（文本方向）**：OW2 mac80211 **500 ms TXQ 寿命** + `wifi_dscp dropped=1`
  → agent → 网关 `retry_now` 真机闭环（53 drops / 49 立即重发，见
  [experiments/EXP-2026-12-08-OW2-TXQ-500MS.md](experiments/EXP-2026-12-08-OW2-TXQ-500MS.md)）。
  同日实现**仿真口径文本可靠**（`ReliableBuffer.mac_reliable`，网关默认）：无应用 ACK / 无 RTO，
  MAC 事件唯一裁决；干净信道 10 问=10 次发送，洪泛下 drop→立即重发、预算 9 次后 expired。
  `--text-watchdog-ms` 仅作事件通道兜底（0=纯仿真）；`--text-app-reliable` 可回旧口径。
- **2026-12-08 晚已完成**：视频绝对 deadline（含 `video_late_dropped` 口径）；应用 ACK 默认移除；
  队列模型对齐（`rtc_txq_max_pkts=500` tail drop、agent `acked=0→dropped=1` 归一化）；
  A-MSDU/A-MPDU 审计（无聚合、1:1 闭合；ACK 过滤缺陷已修）；视频 deadline 改用发送端
  `t_send`（编码）基准（250/250 验证）；agent 默认 v1 无心跳、watchdog=0（仿真口径）；
  盲区统计字段（`blind_metrics.py`，正式测试观察）。见
  [experiments/EXP-2026-12-08-MSDU-AUDIT-QUEUE.md](experiments/EXP-2026-12-08-MSDU-AUDIT-QUEUE.md)。
- 待做：真实笔记本客户端 E2E（含 FEC 10+0 与 FEC 开启对照、盲区统计观察、视频 A-MSDU 复核、
  NTP 亚毫秒时钟）。
- **2026-12-08/09 5G 迁移已完成**（主链路+OBSS 均 5G ch36 EHT20；四台 fq_codel 持久化；
  文本机制 5G 回归通过）。**待做：0.03× 在 5G ch36 EHT20 上重新标定**（历史 2.4G 数据
  不可混表）；如需 4 STA 同频 OBSS，把笔记本 USB 也连 `OBSS-LOAD5`。
- 待做：真实笔记本客户端 30–60 s 正常/强制丢首图测试；文本「丢弃反馈前不重发」半边
  也需真实客户端 + 应用 ACK 的 E2E；再评估 100→150 ms 敏感性（仅研究，不混主结果）。

### P0-4 回答重复投递（9→18）

- **状态：已尝试修复，受 4addr 架构限制，暂未解决**
- 现象：网关 ledger 仅 9 次发送，OW3 收到 18 帧；OW2 AP 反馈也是 9 次发送 → 18 个 ACK。
- 已排除多网关；移除普通 AP、桥级 hairpin、OW3 关 4addr（会自动断链并回退）均无效。
- 根因指向 OW3 STA + OW2 AP/VLAN 的 **4addr/WDS 桥接**；根治需重构桥接方式，
  不是参数级修改。应用层 `(qid,seq)` 去重可吸收，但空口开销翻倍；
  报告里不要把 18 当协议重传。

## P1：对照与仿真对齐

### P1-1 TCP/WebSocket、UDP 视频完整 0.03× 对照

- **状态：尚未开始（只有历史片段）**
- 需要 **T2 单跳**、同 100 题、同 0.03×、同 500 s，至少一次；否则 L2 的 53% 正确率没有同条件对照。
- 依赖：P0-0/P0-1 的 T2 稳定点。

### P1-2 仿真 `l2-max-packet=1400` 基线

- **状态：尚未开始**
- 目的：消除 2296 vs 1400 的包数/碰撞差异；只改仿真配置，不动硬件。
- 输出：同 A/B、同题、同 seed 的 1400 基线，供硬件趋势对照。

### P1-3 OW2 AP 反馈真机验证

- **状态：已完成且真机验证（2026-12-07）**
- OW2 已刷 OW3 合并 FIT/模块（备份在 `/overlay/rtc_backup_20261207/` 与 `D:\Download`）；
  `wifi_dscp` 可用，`rtc_fb_agent --role ow2_ap` 的 ENQ/DEQ/ACK 到达网关；
- 验证：9 次回答发送 → `ap_mac_acked=18`（4addr 回声，见 P0-4），
  `queue_ms/ack_ms/retry` 正常；`fb_dropped=0`、心跳正常；
- 注意：**2026-12-08 已持久化**移除 5G STA 桥接（`uci delete wireless.rtc_sta5.network`），
  重启后理论不再回桥，但仍要 `brctl show br-lan | grep phy0.1-sta0` 确认；
  NTP 默认关闭，时钟需同步（preflight 已检查）；
- 未做 AP 调度；不能把 4addr 回声当协议重传计数。

### P1-4 指标补齐

- **状态：部分完成**
- 已有 `sim_metrics.py`；还缺严格采集到模型输入的 frame age、跨端时钟、每帧源时间戳。
- 需要：视频分片带 `t_send_ns`/采集时间，Orin 记录解码/选帧时间；确认 NTP/时钟偏差。
- 口径补丁：`video_frame` 含 `decoded=false`；`video_expired` 有重复事件和完成/超时重叠；17.9/12.19 不是同一指标；48.66% 不是可用率。

### P1-5 MAC 事件 v2 与消费端

- **状态：已完成且 OW3 真机验证；A-MSDU 审计待做**
- 已完成：agent v2（seq/agent_id/心跳）、`fb_receiver` 去重/乱序/过期/丢失统计、客户端/网关接入；OW3 实测 ENQ/DEQ/ACK/RX + 心跳。
- 待做：A-MSDU/A-MPDU 粒度审计（ENQ vs ACK 计数、`dscp=0`/orphan 比例）；必要时关 RTC TID 的 A-MSDU 或记录粒度限制。
- 注意：agent 目标必须 Orin 数据面 `192.168.240.20`，不是管理面 `192.168.3.203`。
- AQM 丢包：`mac_probe.py` 已采 per-station/TID `aqm` 聚合计数；若需要**逐包**
  AQM drop 事件，需在 mac80211 fq_codel drop 路径加 tracepoint（暂不做）。

## P2：协议/硬件边界

### P2-1 字节级仿真格式

- **状态：尚未开始**
- 需要 `NetworkPacket(4B)+VideoPacket(31B)+DataPacket(8B)`、PacketType、56 B 文本头、FEC digest；当前是自定义 RTCP 语义等价。
- 风险：发送/网关/抓包/重传账本需同步切换；不能只改一端。

### P2-2 2296 B / jumbo

- **状态：尚未开始/待确认**
- 已有 `--vid-payload 2246 --no-fec`、`l2_echo_orin.py`、`l2_mtu_test.py`；需要全链路 MTU 9000 和 OW2 桥接实测。
- 约束：任何一段 1500 就不通；即使 jumbo，2.4G/4 STA 与仿真不可直接比。

### P2-3 5G/18 STA/AP 调度

- **状态：不可复现/尚未开始**
- 5G 主链路需要改 OW2/OW1/OW4 角色/拓扑；18 STA 需要更多设备；AP 调度需要 OW2 内部改动。
- 当前约束下不做等价复现；报告只能比趋势。

## P3：工程与交付

- `ow1_obss_policy.sh`、`ow3_main_rate.sh`、`ow3_edca.sh` 的持久化（rc.local/procd）**尚未做**；
- `/tmp/rtc_demo` 部署脚本未固化；当前手工 scp；
- Git 首次归档 commit 已完成（纠错前 `3460c81`）；本次拓扑纠错另起独立 commit（见 [10_handoff.md](10_handoff.md)）；
- 远程 push **未授权、未执行**；
- 旧报告与新文档的口径统一：以本目录新文档为准，旧报告保留历史。

## 建议顺序

1. P0-0：确认 T2 单跳拓扑，跑默认 30 s/500 s 基线；
2. P0-1：在 T2 基线上查长跑稳定性（不要把 T1 的 17.9/12.19 直接相减）；
3. P0-2：修 FEC 控制/多校验；
4. P1-1：T2 同条件 TCP/UDP 完整对照；
5. P1-2：仿真 1400 基线；
6. 其余按论文/交付优先级。
