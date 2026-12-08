# 00 项目总览

**最后更新：2026-12-07**

## 1. 项目背景

本项目研究 **RTC/实时视觉问答业务在 Wi-Fi 上的传输**：终端采集视频并提问，算力侧（Orin）运行 VLM（Qwen2.5-VL-3B）并流式返回答案。核心问题是：传统五层栈（视频 UDP/IP、文本 WebSocket/TCP）和 **RTC-over-MAC（L2-native）** 在 Wi-Fi 竞争、OBSS 干扰和重传/FEC 下有什么差异。

项目分两条线：

1. **ns-3 仿真**：`wifi-mixed-traffic`，A 臂 Baseline（UDP 视频 + WebSocket/TCP 文本），B 臂 L2-native（0x88B5/0x88B6 直接进 802.11 MAC）。
2. **BPI-R4 + Orin 真机**：**T2 当前实测**是笔记本有线 → OW3（2.4G STA）→ OW2（2.4G AP）→ **OW2 `lan2` 有线** → OW1 `lan2` → OW1 `lan3` 有线 → Orin；只有一段 2.4G 无线。OW2 的 5G STA 仍关联 OW1，但**未桥接、无 IP、不承载 RTC 数据**；OW4 `lan3` 无载波，只做同信道 OBSS AP。**归档的 2026-12-07 30 s/500 s/100 题数据属于 T1 两跳历史**（OW3→OW2 2.4G，OW2→OW1 5G，且审计时 OW1 `lan2` 接过 OW4 `lan3`），不是 T2 单跳结果。详见 [11_topology_correction.md](11_topology_correction.md)。

## 2. 目标

- 在 2.4G 测试床上复现 L2 RTC 视频 + 文本问答；
- 与 TCP/WebSocket、UDP 视频对照；
- 复现仿真的 100 ms deadline、FrameAck、组 ACK 位图、组 RTX、动态 FEC；
- 用 OBSS 强度扫描找到与仿真“20→16 fps”对应的工作点；
- 明确哪些差异来自 OW2 不可改、哪些来自硬件/频段/规模、哪些是尚未实现的软件。

## 3. 当前技术路线

### 3.1 数据面

- 视频：H.264 720p25，目标 6 Mbps，`0x88B5`，分片 payload 1400 B；
- 文本/问答：`0x88B6`，问题/回答 chunk，`0x88B8` ACK；
- 视频反馈：`0x88B7` 组位图 / FrameAck；
- FEC：每组 ≤28（动态）或固定 10+1；同一 XOR 的多个副本；
- 自定义 RTCP 头，32-bit tag 在帧偏移 20，供 `mac80211:wifi_dscp` 解析。

### 3.2 反馈/重传

- 上行视频/问题：OW3 的 `wifi_dscp` → `rtc_fb_agent` → 客户端；MAC 失败立即补发，应用位图最终确认；**归档 2026-12-07 长跑 `video_mac_*=0`，该快路径未实际生效**；
- 下行回答：OW2 AP 的 `wifi_dscp`（仅反馈，不做队列/EDCA 调度）→ Orin 网关；AP 入队/出队/ACK/drop 用于推迟或触发重传；**该方案代码完成但尚未在 OW2 真机部署**；
- 文本：`ReliableBuffer`（应用 ACK/RTO）+ AP MAC 反馈（**OW2 反馈尚未真机部署**）；问题侧 `ReliableSender`（两级 ACK，归档长跑 `video_mac_*=0`，MAC 快路径未实际生效）。

### 3.3 T1 历史工作点（2026-12-07 校准；不是 T2 单跳）

**T1 两跳历史**：0.03× OBSS、固定 10+1、100 ms deadline 的 30 s 冒烟达到 **538/751 ≈ 71.6%（客户端 ACK，约 17.9 fps）**。这是 T1 数据，不是 T2 单跳；且 17.9 是客户端 `video_frames_acked`，不是网关 `video_frame` 完成率。见 [OBSS003_NORMAL_POINT.md](OBSS003_NORMAL_POINT.md) 和 [11](11_topology_correction.md)。

T1 正常点依赖三个条件（T2 需重新做消融，不能直接继承）：

1. OW1 `.150/.154/.157` 源地址策略路由（否则上行全压 `sta7`）；
2. OW3 主链路 TX 固定 EHT MCS9（否则速率控制可能掉到 6 Mbps）；
3. OW3 `lan2` 入口 EDCA 映射（视频 VI、问题 VI、控制/ACK VO）。

## 4. 当前完成度

| 模块 | 状态 | 证据 |
|---|---|---|
| ns-3 A/B 配置、仿真结果分析 | 已完成且已验证（以仿真交付包为准） | `docs/SIM_DEV_L2_ALIGNMENT.md`、`docs/PROJECT_DELIVERY_2026-12-04.md` |
| L2 视频/文本/ACK 协议 | 已完成且已验证 | `fleet/rtc_proto.py`、真机 100 题/短测 |
| 100 ms deadline、FrameAck、组 ACK/RTX | 已完成（应用位图验证；MAC 快路径未在长跑生效） | `rtc_camera_client.py`、`rtc_gateway_orin.py`；长跑 `video_mac_*=0` |
| 动态 FEC 查表 | 已完成但验证失败 | `webrtc_fec_table.py`；真机自激，见 `FEC_SELF_EXCITATION_2026-12-07.md` |
| 固定 10+1 FEC | 已完成（T1 无 OBSS 历史） | 626/626 帧、0 dropped；`fec_fixed_10p1.json`；不是 T2 单跳结论 |
| OW3 `wifi_dscp` RTC 扩展 | 已完成且已验证 | `apply_rtc_feedback.py`、OW3/OW1 模块 |
| OW1 合并内核移植 | 已完成且已验证 | `OW1_MERGED_KERNEL_PORT.md` |
| OW2 AP 反馈（只反馈、不调度） | 代码已完成但尚未真机验证 | `rtc_fb_agent.c --role ow2_ap`、`_on_ap_mac_event` |
| OW3 EDCA / OW1 策略路由 / 主链路 MCS9 | T1 30 s 冒烟有效；T2 需重验 | `OBSS003_NORMAL_POINT.md`；T1 补偿配置 |
| 0.03× 100 题完整测试 | 已完成（T1 两跳历史，单 seed） | 100/100 回答、53 正确；视频重组完成率 48.7%、解码可用率 41.67%；不是 T2 单跳结论；见 `06` |
| T2 拓扑纠错 / 单跳基线 | 拓扑已确认；基线未重跑 | [11_topology_correction.md](11_topology_correction.md) |
| TCP/UDP 完整 0.03× 对照 | 尚未开始（只有历史片段） | 计划 |
| 2296 B / 字节级协议 | 尚未开始/待确认 | `JUMBO_2296_TEST.md`、`PROJECT_DELIVERY_2026-12-04.md` |

## 5. 关键限制

- OW2 官方固件不改：AP 侧队列/EDCA/AI-first 不可控，下行 MAC 事件不可见（若不改 OW2）；本项目的“OW2 反馈”是额外内核/tracepoint 方案，尚未真机部署。
- 2.4G + 4 个 OBSS STA + 1500 B MTU 与仿真 5G + 18 STA + 2296 B 不可直接数值比较；归档 2026-12-07 数据还是 T1 两跳（2.4G+5G），比 T2 单跳更远。
- 仿真动态 FEC 的同一 XOR 多副本只能补 1 个缺片；真机已复现自激。
- 原始工作区此前不是 Git 仓库；归档已进入 `D:\Desktop\AI 辅助对话` 的 Git 仓库（首个归档 commit `3460c81`），本次拓扑纠错另起独立 commit；更早历史提交无法恢复。

## 6. 相关文档

- 仿真与测试床差异：[GAP_SIM_VS_TESTBED.md](GAP_SIM_VS_TESTBED.md)
- 旧版完整交付：[PROJECT_DELIVERY_2026-12-04.md](PROJECT_DELIVERY_2026-12-04.md)
- 旧版最终报告：[FINAL_REPORT_2026-12-04.md](FINAL_REPORT_2026-12-04.md)
- 新 AI 交接：[10_handoff.md](10_handoff.md)
