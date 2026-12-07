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

**验证**：真机视频/问答链路打通；100 题旧协议、短测新协议均有数据。**已完成且已验证**。

## 2. 100 ms deadline、FrameAck、组 ACK/RTX

**文件**：`rtc_camera_client.py`（`_on_video_ack`、`_handle_video_mac_event`）、`rtc_gateway_orin.py`（`_send_video_ack_locked`、`_finish_frame_locked`）

**实现**：

- 网关每 40 ms 发 `0x88B7` 帧位图；完整/超时发 FrameAck；
- 客户端按 `video_deadline_ms=100` 判定；组 RTX；`video_rto_ms`；最大轮数；
- OW3 `wifi_dscp` 事件中的 `acked=0/dropped=1` 可触发单分片立即补发（`_handle_video_mac_event`）。

**验证**：固定 10+1 无 OBSS 626/626；0.03× 正常点 538/751（30 s）。**已完成且已验证**。

## 3. 动态 FEC 表与自激

**文件**：`fleet/webrtc_fec_table.py`、`rtc_camera_client.py`

**实现**：按仿真 `FEC_ARRAY`/`ADJUST_RTT` 计算 `fec_rate`；按组 `count=round(group*rate)` 发同一 XOR 副本。

**验证结果**：真机 0.03×/动态模式 `fec_rate` 1 秒内到 1.0，25 s 发 13,401 个 FEC、仅恢复 95 缺片；626 帧仅 84 完成。**已完成但验证失败**。详见 [FEC_SELF_EXCITATION_2026-12-07.md](FEC_SELF_EXCITATION_2026-12-07.md)。

## 4. 固定 10+1 FEC

**文件**：`rtc_camera_client.py`

**实现**：新增 `--fixed-fec --fixed-fec-group 10 --fixed-fec-count 1`；不读动态表；每组最多 10 数据 + 1 XOR。

**验证**：无 OBSS 25 s：626/626 帧、0 dropped、1,662 FEC（12.0%）；0.03× 30 s 正常点 538/751。**已完成且已验证**。

## 5. OW3/OW1 `wifi_dscp` RTC 扩展与内核移植

**文件/脚本**：`fleet/apply_rtc_feedback.py`、`fleet/make_rtc_patch.py`、`docs/OW1_MERGED_KERNEL_PORT.md`

**实现**：

- mac80211 5 个文件：`ieee80211_i.h`、`trace.h`、`tx.c`、`rx.c`、`status.c`；
- 识别 `0x88B5/6/7/8`、解析 tag（payload offset 6 / 整帧 20）、trace 字段 `tag/dropped/ts_real`、ENQ/DEQ/ACK/RX；
- `mac80211.ko` md5 `f452c68ca1085362cf3b8b1dacc8b9f3`；
- OW1 用 OW3 的合并 FIT + `/lib/modules/6.6.73` 克隆，恢复 OW1 配置。

**验证**：OW3/OW1 `wifi_dscp` format 含 tag/dropped/ts_real；l2ping 事件；OW1 5G ACK 有 agent 记录。**已完成且已验证**（但 361 patch 文件缺失，当前以脚本为可复现源）。

## 6. OW2 AP 反馈（只反馈，不调度）

**文件**：`rtc_fb_agent.c`、`rtc_fb_events.py`、`rtc_gateway_orin.py`、`reliable.py`、`start_fb_agent.sh`

**实现**：

- agent `--role ow2_ap`、`--iface`、filter ans；`reserved` 写角色；
- 网关 `_on_ap_mac_event`：ENQ→`on_mac_enq`，DEQ→`on_mac_deq`，ACK 成功→`on_mac_ack`（短 RTO 延后到 600 ms），失败/drop→`retry_now`；
- 不做 OW2 队列/EDCA/AI-first 调度。

**验证**：离线 `test_ap_feedback.py` 5/5；**尚未在 OW2 真机部署验证**。OW2 仍需合并内核/模块，且现有 360 WDRR 未启用。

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

**验证**：30 s 冒烟从 111/751 提升到 **538/751（17.9 fps）**；OW2 CCA 86.3→74.9%。**已完成且已验证**。

## 8. 模型名 Bug

**文件**：`rtc_gateway_orin.py`

**问题**：默认 `qwen3-vl-2b-instruct`，Orin vLLM 实际 `qwen2.5-vl-3b-instruct`；404 被流式解析跳过，65 题全空回答。

**修复**：默认改为 `qwen2.5-vl-3b-instruct`；非 200 打印并写 ledger。**已完成且已验证**（30 s 冒烟正常回答）。

## 9. 指标统计

**文件**：`fleet/sim_metrics.py`

**实现**：从客户端 JSON + 网关 ledger 计算视频投递率、frame age P95、TTFT/ITL/E2E、格式/正确率、FEC 开销/恢复。**已完成且验证**；完整 100 题结果见 [06_experiment_results.md](06_experiment_results.md)。
