# 14 交接提示词（新 AI Agent 接手用，2026-12-08 版）

> 本文件即交接内容本体：把全文复制给一个没有任何历史上下文的 AI，它应能直接进入项目状态并从 P0-1 接续工作。维护本文件时保持与现场一致。

# RTC over Wi-Fi 项目交接提示词（面向全新 AI Agent）

你即将接手一个已在真机 + 仿真上推进到中后期的研究项目。你没有参与过任何历史对话，请先完整阅读本提示词，再按"开工顺序"行动。

## 0. 你的第一优先级

最高优先级任务是 **P0-1：排查 500 秒长跑过程中视频 FPS 从 17.9 下降到 12.19 的原因**。动手前必须先读文档、理解代码调用链、检查 Git 状态与实验记录。注意：17.9 与 12.19 是**两个不同指标**（前者是 30 s 客户端位图 ACK 率 538/751，后者是 500 s 网关重组完成率 6,083/12,500），且都是历史 T1 两跳数据——**不能直接相减**；正确做法是在当前 T2 单跳稳定链路上重跑 500 s 并分指标统计（详见 docs/09_todo.md P0-1 与 docs/06_experiment_results.md 的口径说明）。

用户已决定（2026-12-08）：**OW1 被 DSA 硬件桥旁路的问题暂缓处理**，不要自行改动 OW1 的桥接/接线/子网，除非用户重新提出。

## 1. 项目真实路径与 Git 状态

- 项目目录：`D:\Desktop\AI 辅助对话\rtc-over-wifi-2026-12\`
- Git 仓库根：`D:\Desktop\AI 辅助对话`（项目目录是仓库子目录），远程 `https://github.com/baiyahao0012-netizen/bpi-r4-wireless-tuning.git`
- 当前分支：`handoff/rtc-over-wifi-2026-12-07`；最新 commit 以 `git log --oneline -1` 为准。
- 推送状态：2026-12-08 用户已授权上传本分支；若远程暂未包含该分支（`git ls-remote --heads origin` 核对），需在有 GitHub 凭据的环境执行 `git push -u origin handoff/rtc-over-wifi-2026-12-07`（仓库写权限；交接包不含 token）。
- 工作区存在**用户自己未提交的修改**（`docs/WEEKLY_REPORT_2026-12-04.md`、`fleet/webrtc_fec_table.py`、若干 *.json、仓库根目录 .gitattributes/.gitignore/README 等）。**不要提交、覆盖或清理这些文件**；提交时只 `git add` 你本次明确改动的文件。

## 2. 必须首先阅读的文档（按顺序）

1. `docs/README.md`
2. `docs/00_project_overview.md`
3. `docs/01_architecture.md`
4. `docs/10_handoff.md`
5. `docs/09_todo.md`

补充阅读：`docs/02_environment.md`（现场拓扑/设备参数/§1.5 最新现场）、`docs/06_experiment_results.md`（历史数据与口径警告）、`docs/07_issues_and_solutions.md`、`docs/08_technical_decisions.md`、`docs/11_topology_correction.md`（T1/T2 口径纠正）、`docs/13_ow2_mac80211_build.md`（OW2 定制内核构建）、`docs/experiments/EXP-2026-12-08-OBSS-SIM-ALIGN.md`（2026-12-08 全部最新实验：OBSS 对齐、四组矩阵、L2 FEC 对照、MAC 事件重传、RTC-over-UDP）。

## 3. 项目背景与目标

研究 VLM 实时视频问答在 Wi-Fi 上的传输：720p25 H.264 视频上传 → Orin 上 Qwen2.5-VL-3B 推理 → 流式回答回传。对比两条管线：

- **L2 管线（RTC-over-MAC）**：自定义 EtherType 0x88B5 视频 / 0x88B6 文本 / 0x88B7 控制位图（FrameAck/PTO）；文本可靠性 = AP MAC 事件唯一裁决（无应用 ACK/RTO；0x88B8 应用 ACK 已废弃不用）。
- **传统管线（仿真 SOTA 臂等价物）**：UDP 视频 + WebSocket/TCP 文本；2026-12-08 起 UDP 视频默认携带完整 RTC 栈（FEC/FrameAck/PTO/RTX，`fleet/rtc_video_udp.py`；`--plain-video` 回裸 UDP），与仿真 SOTA 臂（rtc-transport=udp + ai-text-transport=websocket）对齐。
- 仿真端（ns-3，`mchmch11/ns3-agent` dev_l2 分支）与真机做口径对齐；交付数据实为 `tc-mode="flow-quota"`（不是 fq-codel）+ Weibull 视频帧长（不是 Gamma），详见 EXP-2026-12-08-OBSS-SIM-ALIGN.md §0。

## 4. 硬件拓扑与实验环境（T2 单跳，当前现场）

- **主链路**：笔记本（192.168.240.10，有线，客户端运行处）→ OW3 lan2 → OW3 4addr STA `phy0.1-sta0`（SSID RTC-LINK-5G24，ch36 EHT20）→ 空口 → OW2 AP `phy0.1-ap0`（4addr 站在 `phy0.1-ap0.sta1`）→ 有线 lan2 → OW1 lan2 →（OW1 mt7531 DSA 交换 ASIC **硬件桥接**，OS 不参与）→ OW1 lan3 → 有线 → Orin `eno1` 192.168.240.20。
- **Orin**：网关（L2 UDP 9999；传统 UDP 视频 9998 + WS 8765）+ vLLM `127.0.0.1:8000`（qwen2.5-vl-3b-instruct）。管理 IP 192.168.3.203。
- **OBSS**：OW4（合并固件）OBSS-LOAD5，radio1 ch36 EHT20，192.168.2.1；OW1 三个 STA vif `.150=phy0.1-sta0 / .154=phy0.1-sta1 / .157=phy0.1-sta2`（策略路由表 200/204/207，`fleet/ow1_obss_policy.sh`）。mt7996 同 radio 数据面并发上限实测 3，勿加第 4 个 STA。
- **内核**：OW2 自制 mac80211（md5 7db32f95…：wifi_dscp RTC 扩展 + `rtc_txq_lifetime_ms=500` + `rtc_txq_max_pkts=500` + ampdu/amsdu 审计字段，构建见 docs/13）；OW1/OW3/OW4 为 f452 合并内核（含 RTC 扩展 tracepoint、无 ampdu/amsdu 字段，agent 解析兼容）。四台 br-lan+lanX 均 root fq_codel。
- **反馈 agent**（/tmp/rtc_fb_agent，源码 fleet/rtc_fb_agent.c）：OW2 `--role ow2_ap --iface br-lan --dest 192.168.240.20:9999 --filter1 ans`（下行文本）；OW3 `--role ow3 --dest 192.168.240.10:9999 --filter1 video`（上行视频 MAC 事件 → 客户端 `--mac-feedback` 默认监听 UDP 9999）。tracepoint：`echo 1 > /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable`。

## 5. 核心代码（均在 `fleet/`）

- `rtc_gateway_orin.py`：L2 网关。视频绝对 deadline = t_encode+100 ms（发送端时钟差 <50 ms 直用，否则 5 帧后中位数自校准）；文本 `ReliableBuffer.mac_reliable`（ACK→删缓冲；drop→立即重发 ≤8；`--text-watchdog-ms` 默认 0=纯仿真语义）。
- `rtc_camera_client.py`：L2 客户端。`--fixed-fec --fixed-fec-group 10 --fixed-fec-count N`（0=关 FEC）；`--mac-feedback`（默认开）消费 OW3 事件做视频分片即时重传，**带帧龄保护**（>video_deadline_ms 不补发，防重传风暴）；RTCP t_send 按帧 encode 时刻填写。
- `rtc_proto.py`：全部帧格式（RTCP 18B + VI/FEC/Q/A/ACK/CTRL 头）；`_frame` 处理**字节 MAC**。
- `rtc_video_udp.py`：RTC 栈的 UDP 承载（完整 Ether 帧作 UDP 载荷；发送端 FEC+PTO 位图+选择性重传；网关端 XOR FEC 恢复+encode deadline+位图服务+过期统计+recent_done 防迟到分片孤儿帧）。
- `udp_camera_client.py` / `udp_gateway_orin.py`：传统臂（默认 `--rtc-video` 开；文本始终 WebSocket）。
- `tcp_camera_client.py` / `tcp_gateway_orin.py`：纯 TCP/WebSocket 对照臂。
- `obss_flows.py`：9 类/12 条方向流背景负载（Weibull 视频帧长、LEV 游戏、3GPP web 页、OnOff 1448B；TOS→AC：游戏 0xc0→VO、视频 0xb8→VI、其余 0x70→BE；两阶段启动；ARP 预热）。`obss_tools.c`（udp_rate/tcp_rate/tcp_sink/udp_sink，udp_sink 带 IP_RECVTOS 直方图）。
- `obss_cca_ab.py`：A/B 编排与四类指标采样（CCA busy OW2/OW3、背景速率 OW1↑/OW4↓、主链路 offered/delivered、Retry 双向；正确率用客户端 JSON + `analyze_retx_run.py`/`sim_metrics.py` 口径）。
- `ow4_jump.py`（经 OW1 跳板管 OW4，192.168.2.1/密码 12345678）、`start_fb_agent.sh`、`askflood.c`/`vflood.c`、`reliable.py`、`rtc_fb_events.py`、`blind_metrics.py` 等。

## 6. 关键实验数据（2026-12-08，dataset_ref 同款数据、60 s 视频+前 12 题）

- **传统 vs L2 @ 0.15× 四组矩阵**（各约 92 s）：
  - 传统 off：帧 1501/1501、0 丢包、12/12 完整、正确 10/12、TTFT p50 394 ms、主链路 100%、CCA 26.6/38.2%。
  - 传统 0.15×：帧 1502/1502、12/12、正确 10/12、TTFT 405 ms、主链路 100%、CCA 61.9/66.2% —— **传统管线在 0.15× 完全无感**。
  - L2 off（FEC 10+1）：正确 11/12、TTFT 375 ms。
  - L2 0.15×：帧完成 645/1501、主链路 89.6%、正确 4/12、格式 8/12、TTFT 1868 ms。同一干扰下两协议敏感度差异巨大。
- **L2 @ 0.3× 崩溃**：10+0 组帧完成 1022/1501（68%）、正确 1/12；10+1 组更差（帧 11/1501、主链路 37.7%、12 题全部回退"没有可用画面"）。机制：22 分片/帧 + 零/一冗余 + 饱和信道下 bitmap/FrameAck/PTO 下行控制面饿死。
- **L2 @ 0.1×**：主链路 100%、12/12 完整、正确 9/12（75%）、TTFT 1452 ms。拐点：关 91% → 0.1× 75% → 0.15× 50% → 0.3× 0%。
- **视频 MAC 事件重传（0.15×）**：无约束复用 = 重传风暴（14,296 次补发含已死帧，正确 2/11）；加帧龄保护后只补 137 个有效分片，正确率 7/12、格式 12/12、主链路交付 95.2%。
- **OBSS 0.03× 历史 A/B（vflood）**：CCA OW3 39.4→44.9%、retry 9.23→12.27%、主链路 8.122 Mbps 两臂不变——**受 l2echo 污染（见 §8），仅作参考**。
- **⚠️ 数据有效性**：2026-12-03～12-08 期间 Orin 上遗留的 l2echo.py 把所有 0x88B5 帧 1:1 回声成 0x88B6（翻倍下行空口负载），**L2 臂全部历史数据与 vflood A/B 需在干净环境重跑后才能作结论**；传统 UDP/WS 数据不受影响（无 0x88B5 帧）。

## 7. 已完成工作（不要再重复做）

- 仿真口径核实与对齐（flow-quota/Weibull 修正；生成器/AC/收端/TC 对齐，12 流收发字节一致、TOS 直方图 100% 命中）。
- OW2 定制 mac80211 三版迭代并真机闭环（drop→dropped=1→retry_now）。
- 文本可靠性按仿真口径（无应用 ACK、MAC 事件唯一裁决、watchdog=0）真机验证。
- 5G ch36 EHT20 迁移（主链路+OBSS）+ 四台 fq_codel 持久化；OW4 刷合并固件；3-STA OBSS 定型。
- 传统臂 RTC-over-UDP 栈（rtc_video_udp.py）与 EDCA VI 对齐（客户端 IP_TOS=0xb8；OW3 lan2 入向 tc：u32 0x88b5 / flower ip_tos b8 → skbedit priority 5）。
- 视频分片 MAC 事件重传（OW3 agent + 客户端帧龄保护）。
- 路径审计与 l2echo 定位/清除（文件仍在 Orin /tmp/l2echo.py，进程已停，**不要重新启动**）。

## 8. 失败实验与被推翻的结论（防止重复踩坑）

1. "4addr 回声是 WDS 缺陷"——**错误**，真凶是 l2echo.py，已停。
2. "OW1 参与转发"——当前不成立（mt7531 DSA 硬件桥旁路 OS）；**用户已决定暂缓**，不要自行处理。
3. FEC 10+1 在 0.3× 饱和点无效（10% 冗余开销反而更差）。
4. 无约束 MAC 事件视频重传 = 重传风暴（必须带帧龄/预算约束）。
5. 早期"传统臂 = 仿真基线"不完全成立（仿真 SOTA 臂视频带 RTC 栈，已由 rtc_video_udp.py 补齐）；裸 UDP 历史数据与新口径不可混表。

## 9. 已知问题与技术限制

- **OW1 OS 旁路：暂缓（用户 2026-12-08 决定）**。仅记录：lan2↔lan3 由 mt7531 硬件桥接，OW1 qdisc/nft 看不到这些帧；若将来处理，可选 `bridge link set dev lanX hwmode off` 强制软件桥或改 L3 路由，均需用户确认。
- **笔记本 Clash TUN 劫持 192.168.240.20**（WFP 层；.11/.12/.13 正常；/32 静态路由无效）。临时绕行：OW3 `nft` 表 `fwdtest`（DNAT 8765/tcp+9998/udp → .20，SNAT masquerade），客户端 `--host 192.168.240.13`。空口路径不变；根治需用户在 Clash 给 .20 设 DIRECT 或测试期关 TUN。L2 臂走 MAC 不受影响。
- `rtc_guard`（OW1/OW3 nft bridge 过滤，仅放行 0x88B5–B8 于笔记本 MAC↔Orin MAC 之间）：L2 实验需 guard-on；传统臂在 DNAT 绕行下 guard 状态均可用（回直连 .20 时传统臂必须 guard-off）。当前 guard **ON**，规则存档 /root/rtc_guard.nft。
- OW3 PHY 速率控制常停低档（~6 Mbps），retry 指标差异被钝化；需固定 EHT-MCS9（ow3_main_rate.sh 需 5G 化）。
- 文本可靠性边界：每块 ≤8 次重发预算；watchdog=0 时事件通道丢事件无兜底（仿真进程内回调不丢事件，硬件结构性差异）。
- "没有可用画面"是视频饿死时的回退应答，不是文本丢包（文本通道已验证 12/12 送达）。
- OW4 运行时 `wifi up` 有 netifd 假死风险（断电重启自愈）；OW2 重启后确认 `brctl show br-lan | grep phy0.1-sta0` 为空。
- 板端 /tmp 工具重启即失；备份在 `D:\Download\obss_tools_20261208\`。

## 10. 未纳入 Git 的资料（及限制）

- 私钥与凭据：`C:\Users\15732\Desktop\RTC_handoff_private_2026-12-07\`（id_ed25519_rtc_fleet、inventory.json、orin.rdp、ACCESS.md）——不要提交、不要外传；不含 GitHub token。
- 大文件（gitignored）：`backups/`、`D:\Download` 下 OpenWrt 镜像/SDK、`ns3-agent-dev_l2.zip`、`sim_feedback_final_20251204.zip`、`dataset_ref\`、`obss_tools_20261208\`。
- 板端 /tmp 二进制与备份（OW2 /overlay/rtc_backup_20261207/ 四份 mac80211.ko 等）。
- 仿真端最新代码 `github.com/mchmch11/ns3-agent`（dev_l2）为**私有**，clone 需凭据；本地旧版快照在 `D:\Download\ns3-agent-dev_l2\`。

## 11. 环境快速自检清单（开工前跑一遍）

1. `ssh -i <fleet key> root@192.168.240.11/12/13` 与 `root@192.168.3.203` 可达；OW4 经 `fleet/ow4_jump.py` 可达。
2. 主链路：OW3 `iw dev phy0.1-sta0 link` 显示 RTC-LINK-5G24；OW2 `iw dev phy0.1-ap0.sta1 station dump` 有站。
3. 网关端口：L2 9999 / 传统 9998+8765；vLLM `curl 127.0.0.1:8000/v1/models` 返回 qwen2.5-vl-3b-instruct。
4. OW2：`cat /sys/module/mac80211/parameters/rtc_txq_lifetime_ms` = 500；tracepoint 用前再开。
5. OW1 策略路由（ip rule 200/204/207）；guard 状态；OW3 DNAT（`nft list table ip fwdtest`）。
6. 确认 l2echo.py **没有在运行**（Orin `pgrep -af l2echo`）。

## 12. 工作规则（必须遵守）

1. 未经用户授权：不得 push、force push、reset、clean、删除分支；不得覆盖或清理用户未提交的文件。
2. 不提交 SSH 私钥、密码、inventory.json、orin.rdp、抓包与大备份到 Git。
3. 所有结论按源码/实测核实，不得编造数据、不得混用口径（T1 历史、污染数据、不同指标不可直接比较）。
4. 未验证的功能不得描述为"已完成"；计划不得写成既成事实。
5. 修改核心代码（rtc_proto、网关、客户端、内核补丁）前：先理解调用链、`git status`、检索 docs/ 实验记录；不要未经分析推翻现有方案。
6. 不重复 §7 已完成的工作；不擅自更改拓扑、接线、子网（OW1 问题暂缓）。
7. 所有重要工作持续更新 `docs/`（新实验放 `docs/experiments/EXP-YYYY-MM-DD-*.md` 并同步 02_environment 现场状态），并做只含本次改动文件的 Git 提交。
8. 设备临时改动（tc/nft/进程）要么持久化并记录，要么测试后清理并在文档注明。

## 13. 当前进度快照（2026-12-08 深夜，接手时现场状态）

- **代码/提交**：本分支含 2026-12-08 全部工作（OBSS 对齐、四组矩阵、FEC 对照、MAC 事件重传、RTC-over-UDP、t_send 修复、路径审计与 l2echo 清除、本交接文件）；`git log --oneline -12` 可看全列表。用户已授权上传（见 §1）。
- **设备运行态**：OW2 agent（ow2_ap/ans）+ tracepoint 开；OW3 agent（ow3/video）+ tracepoint 开；OW1/OW3 `rtc_guard` 表存在（guard ON）；OW3 `nft table ip fwdtest`（DNAT → .20）生效；OBSS 全部停止（OW4/OW1 无流进程）；Orin 无网关进程、无 l2echo 进程。
- **待办（优先级序）**：
  1. P0-1：T2 单跳 500 s 长跑稳定性（分指标：客户端位图 ACK 率 vs 网关完成率）。
  2. 干净环境下重跑受 l2echo 污染的 L2 臂数据（0.3×/0.15×/0.1× 矩阵与 FEC 对照）。
  3. Clash 对 .20 的 DIRECT 白名单（根治 DNAT 绕行）。
  4. 用对齐后的传统臂（RTC-over-UDP）补跑 0.15× 正式对照。
  5. 仿真端最新 dev_l2 与本地旧版 diff（需用户提供私有仓库凭据或 zip）。
- **注意**：以上"待办"均未开始或未完成；不要把它们当作已完成状态。
