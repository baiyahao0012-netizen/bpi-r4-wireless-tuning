# 03 代码指南

**最后更新：2026-12-07**

所有路径相对于归档根目录 `D:\Desktop\AI 辅助对话\rtc-over-wifi-2026-12`；原始工作区 `D:\Desktop\RTC over Wi-Fi` 不是 Git 交付源。

## 1. 文件总表

| 文件 | 作用 |
|---|---|
| `fleet/rtc_proto.py` | RTC-over-MAC 协议、EtherType、tag、视频/问题/回答/ACK/FEC/组位图/FrameAck |
| `fleet/rtc_camera_client.py` | 笔记本客户端：编码、分片、FEC、发送、ACK、重传、动态/固定 FEC |
| `fleet/rtc_gateway_orin.py` | Orin 网关：重组、FEC 恢复、H.264 解码、vLLM、回答可靠发送 |
| `fleet/reliable.py` | 回答 chunk 的 `ReliableBuffer`：应用 ACK/RTO、MAC ENQ/DEQ/ACK 抑制/触发 |
| `fleet/rtc_state.py` | 问题/文本的 `ReliableSender` 两级 ACK 状态机、`DedupWindow` |
| `fleet/webrtc_fec_table.py` | 仿真 `FEC_ARRAY`/`ADJUST_RTT` 与 `fec_rate()` |
| `fleet/rtc_fb_agent.c` | OW1/OW3/OW2 的 `wifi_dscp` trace_pipe → UDP agent（v2：seq/agent_id/心跳） |
| `fleet/rtc_fb_events.py` | 事件统一解析（v1 44 B / v2 52 B / 心跳） |
| `fleet/fb_receiver.py` | 事件去重/乱序/过期/丢失统计（客户端与网关共用） |
| `fleet/rtc_fb_listen.py` | 事件监听/打印，支持 `--role`、心跳显示 |
| `fleet/apply_rtc_feedback.py` | mac80211 `wifi_dscp` 的 RTC EtherType/tag/dropped/ts_real 补丁脚本 |
| `fleet/make_rtc_patch.py` | 从 `.rtc_bak` 生成 mac80211 patch（构建清理后缺 patch 时用） |
| `fleet/tcp_camera_client.py` / `tcp_gateway_orin.py` | TCP/WebSocket 对照 |
| `fleet/udp_camera_client.py` / `udp_gateway_orin.py` | UDP 视频 + TCP/WS 文本对照（纯 UDP best-effort） |
| `fleet/obss_flows.py` | 9 类 OBSS 背景、4 STA、启动/停止/状态/CCA、OW1 策略路由 |
| `fleet/obss_tools.c` | `udp_rate`/`tcp_rate`/`tcp_sink` 的 C 源码（aarch64 静态编译） |
| `fleet/laptop_obss_sta.py` | 笔记本 USB 第 4 个 OBSS STA 的 DL/UL |
| `fleet/ow1_obss_policy.sh` | OW1 `.150/.154/.157` 源地址策略路由 |
| `fleet/ow3_edca.sh` | OW3 `lan2` 入口 tc/skbedit EDCA 映射 |
| `fleet/ow3_main_rate.sh` | OW3 主链路固定 EHT MCS9 |
| `fleet/sim_metrics.py` | 从客户端 JSON + 网关 ledger 计算仿真口径指标 |
| `fleet/mac_probe.py` | OW2/OW3/OW4 MAC retry/CCA + **per-station/TID AQM 丢包**采样 |
| `fleet/run_matrix.py`, `analyze_*`, `report_matrix.py` | 矩阵运行/分析 |
| `fleet/test_*.py` | 离线单元测试 |
| `probe/l2echo.py`, `probe/l2ping_win.py` | 原始 L2 探测 |
| `docs/` | 交付文档与实验记录 |

## 2. 客户端 `CameraClient`

`fleet/rtc_camera_client.py`：

- `CameraClient.__init__(args)`：选择网卡、打开视频、初始化编码器、FEC 参数、UDP 事件 socket、`AsyncSniffer`、`L2socket`。
- `_send_frame(bgr)`：H.264 编码 → AU → `P.VID_PAYLOAD` 分片 → `P.video_frag()` → `self.tx.send()`；然后按组生成 FEC：
  - 动态：`group_size=min(total,28)`，`WF.fec_rate()`；
  - 固定：`--fixed-fec`，`group_size=min(total,10)`，`count=1`；
  - 同一 XOR 的 `count` 个副本。
- `_on_answer(pkt)`：Scapy 回调，解析 `0x88B6`/`0x88B7`；`video_ack` → `_on_video_ack`；`frame_ack` → 标记完成；`answer` → 去重、ACK、TTFT/ITL、最终答案。
- `_on_video_ack(p)`：应用位图缺失分片；**只重传未 ACK 分片**（与仿真一致），
  每分片最小重发间隔 `video_retx_min_interval_ms`（默认 15 ms）；
  `video_rto_ms`/`video_max_rounds`/`video_deadline_ms`；`--video-group-rtx` 已废弃为 no-op。
- `_arm_video_pto` / `_video_pto_tick`：首张位图丢失兜底——按帧 PTO（默认 50 ms 首探、
  15 ms 间隔、最多 2 次），发 `0x88B7` 子类型 8 bitmap-request；始终无位图则到期放弃，
  不盲发整组。
- `_handle_video_mac_event(evt)`：OW3 `stage=2`、`acked=0/dropped=1` 时立即补发该分片；`acked=1` 记录 MAC ACK；每片最多 `video_max_rounds`。
- `_drain_events()`：视频事件（tag class 0）→ `_handle_video_mac_event`；问题事件（0x40000000）→ `qsender.on_event`。
- `_ask(text, meta)`：问题分片/tag，`qsender.send`，保存 `qframes`；`_run_dataset` 按 `time_stamp` 提问。
- `_ack(qid)`：累计 ACK + 32-bit bitmap `0x88B8`。
- `_run_dataset`：按源 FPS 播放视频，`--duration`、`--max-questions`；`self.fps=source_fps`。
- `_shutdown`：输出 JSON：`frames/frags/video_retx_frags/video_frames_acked/dropped/video_fec_pkts/ttft/itl/answers_final/timeline`。

关键参数：

- `--video`, `--questions`, `--sample`, `--max-questions`, `--duration`, `--no-preview`
- `--target-bitrate 6000`, `--gop`, `--video-deadline-ms 100`
- `--video-rto-ms 0`, `--video-max-rounds 3`
- `--video-pto-ms 50`, `--video-pto-interval-ms 15`, `--video-pto-max-rounds 2`
- `--video-retx-min-interval-ms 15`；`--video-group-rtx`（已废弃/无效果）
- `--fec`/`--no-fec`, `--fixed-fec --fixed-fec-group 10 --fixed-fec-count 1`
- `--mac-feedback`/`--no-mac-feedback`, `--vid-payload 1400`
- `--iface` 是**笔记本有线口**（RTC 帧先到 OW3），不是笔记本 Wi-Fi 网卡；T2 中 OW3 的 2.4G STA 才是唯一无线发送端。

## 3. 网关 `Gateway`

`fleet/rtc_gateway_orin.py`：

- `Gateway.__init__`：AF_PACKET `eno1`、`ReliableBuffer`、UDP 9999、vLLM 参数。
- `_on_video(p)`：按 `frame_idx` 重组，`parts`/`fec`；`_try_fec_locked`；完整后 `_finish_frame_locked`。
- `_on_fec(p)`：按 `(frame_idx,group_idx)` 存 FEC；`_try_fec_locked`。
- `_try_fec_locked(idx)`：只处理组内**恰好 1 个缺失**：parity XOR 已收分片，恢复。
- `_finish_frame_locked(idx)`：拼接 AU、`_decode_au`、`FrameAck`、记录 `latency_ms`/`fec_recovered`。
- `_send_video_ack_locked` / `_send_frame_ack`：0x88B7 组位图/帧确认；40 ms 定时器；
  `ack_rounds` 已修复为每次非 final 发送自增，3 轮封顶；`final=True` 发全 1 位图。
- `_on_video_ack_req(p)`：收到客户端 bitmap-request 时立即回当前位图；
  未知/过期/`total<=0` 记 `video_ack_req_missed`。
- `--video-ack-drop-first K`：测试专用，丢弃每帧前 K 张计划位图以验证 PTO。
- `_on_question(p)`：取 `answer_frames` 或最新解码帧；`_stream_vllm`。
- `_stream_vllm(qid,...)`: HTTP stream `data:` chunk，`P.answer`，`self.buf.add(qid,seq,frame)`；非 200 时打印 `vLLM HTTP ...` 并返回。
- `_on_ack(p)`：`self.buf.on_ack(qid,cum,bitmap)`。
- `_on_ap_mac_event(evt)`：仅 answer tag 0x80000000；ENQ→`on_mac_enq`，DEQ→`on_mac_deq`，ACK 成功→`on_mac_ack(True)`，失败/drop→`retry_now`；记录 `queue_ms`/`ack_ms`。**注意**：注释里的“AP ACK = last Wi-Fi hop”只对 OW2 2.4G AP 成立；OW1 5G AP 在 T1 只是第一跳，在 T2 不在数据路径。
- `_udp_loop`：解析事件；role=OW2_AP 走 AP 处理；role=OW1_5G/0 保持 5G 逻辑；RX answer 事件记录。归档长跑没有 `ap_mac`/`mac5g` 事件，说明该路径未实际生效。
- `run`：主循环 `sock.recv` + `buf.tick()`。

## 4. `ReliableBuffer`

`fleet/reliable.py`：

- `add(qid,seq,frame)`：先存后发，depth 淘汰。
- `_send(key)`：发送，重置 MAC 状态。
- `on_ack(qid,cum,bitmap)`：应用 ACK 删除。
- `on_mac_enq(key)`：AP 已入队，`mac_pending=True`，短 RTO 暂停。
- `on_mac_deq(key)`：记录 `mac_deq_t`，仍等 ACK。
- `on_mac_ack(key,acked)`：成功设 `mac_acked`/`mac_ack_t`，清 pending；失败 `retry_now`。**注意**：它不区分 hop；OW1 5G ACK 在 T1 只是第一跳，不能当末跳成功；T2 中 OW1 5G 不在数据路径。当前 `mac5g` 成功只计数、不调用它；未来接入时必须按 role/hop 区分。
- `tick()`：应用 RTO；MAC pending 时等 `mac_rto`；MAC ACK 后等 `mac_rto` 再兜底；`max_sends` 过期。
- `mac_rto` 默认 `2×rto`（300 ms → 600 ms）。

## 5. 事件协议

`fleet/rtc_fb_agent.c` v1 写 44 B，v2 写 52 B（尾部追加 `seq u32 | agent_id u32`）：

```text
magic 'RTCF' | ver=2 | len | t_mono | t_real | tag | ifindex |
frame_len | dir | stage | acked | dropped | retry | tid | rate | role |
seq | agent_id
```

- `dir=0` TX，`dir=1` RX；`stage=0/1/2/3` = ENQ/DEQ/ACK/RX；
- `role=1 ow3`、`2 ow1_5g`、`3 ow2_ap`；`agent_id = role<<16 | ifindex`（可用 `--id` 覆盖）；
- 心跳（`--heartbeat-ms`，默认 500 ms，独立 pthread）使用独立 magic `'RTCH'`，
  携带 `agent_id/seq/enq/deq/ack_ok/ack_fail/dropped/orphan/t_mono`；
- `rtc_fb_events.parse()` 兼容 v1/v2；`parse_heartbeat()` 解析心跳；
- `fb_receiver.FeedbackReceiver` 按 `(role, agent_id)` 做 256 位窗口去重/乱序/过期/丢失统计，
  客户端与网关共用；重复事件不再触发二次重传。
- **实况**：2026-12-07 起 agent v2 已在 OW3 真机验证（ENQ/DEQ/ACK/RX + 心跳）；
  OW2 仍需合并内核后才有 `wifi_dscp`。归档 100 题长跑发生在 v1/未启动状态，
  `video_mac_*` 全为 0，不代表当前实现。

## 6. FEC 公式

`fleet/webrtc_fec_table.py`：

```python
loss_index = int(loss/0.01 + 0.5)
g = round((group_size-5)/5)*5 + 5
index = loss_index*319 + group_index*29 + bitrate_index
rate = FEC_ARRAY[index] / g
rate *= ADJUST_RTT[rtt_ms]/100
return min(max(rate,0),1)
```

当前客户端动态模式 `count = round(group*rate)`；固定模式 `count=1, group=10`。接收端每组只能补 1 个缺片。

## 7. 关键调用链

### 视频

`_run_dataset` → `_send_frame` → `P.video_frag` / `P.fec_packet` → `self.tx.send`
→ OW3 `lan2` tc → 2.4G → OW2
→ **T2：OW2 `lan2` 有线 → OW1 `lan2`→`lan3` → Orin**
→ **T1：OW2 5G STA → OW1 5G AP → 有线 → Orin**
→ `Gateway.run` → `_on_video` → `_try_fec_locked` → `_finish_frame_locked`
→ `_send_video_ack_locked` / `_send_frame_ack` → 客户端 `_on_answer` → `_on_video_ack`.

### 文本

`_ask` → `P.question` → `qsender.send` → 发送
→ `Gateway._on_question` → `_stream_vllm` → `buf.add` → `P.answer` → 客户端 `_on_answer` → `_ack`
→ `Gateway._on_ack` → `buf.on_ack`；AP 反馈进 `_on_ap_mac_event`.

### 反馈

OW3/OW2 trace_pipe → `rtc_fb_agent` → UDP → `rtc_camera_client._udp_loop` 或 `Gateway._udp_loop` → 状态机.

## 8. 测试

```sh
python fleet/test_rtc_state.py
python fleet/test_fec.py
python fleet/test_ap_feedback.py
python fleet/test_video_mac_feedback.py
python fleet/test_fb_events.py
python fleet/test_fb_receiver.py
python fleet/test_video_pto.py
python fleet/test_video_ack_req.py
python fleet/test_reliable_counts.py
```

状态（2026-12-07）：新增测试全部通过（PTO 4、位图请求 5、事件 v2 6、
文本计数 2、rtc_state 7、fb_events 2）。`test_fec` 需要 PyAV。测试是离线单测；
P0/P1 已做真实 T2 拓扑快测（见 `experiments/EXP-2026-12-07-P0-PTO-E2E.md`），
真实笔记本客户端 E2E 仍待执行。
