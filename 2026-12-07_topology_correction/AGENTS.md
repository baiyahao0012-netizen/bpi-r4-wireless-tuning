# AGENTS.md — 项目级拓扑与交接约束

本文件对 `D:\Desktop\AI 辅助对话\rtc-over-wifi-2026-12\` 下的所有 AI/自动化生效。开始任何拓扑描述、代码修改、实验设计或结果分析前，先读：

1. `docs/11_topology_correction.md`（唯一拓扑事实源）
2. `docs/01_architecture.md`
3. `docs/10_handoff.md`
4. `docs/09_todo.md`

## 1. 拓扑状态必须区分

- **T2 当前实测**：笔记本—有线—OW3—2.4G—OW2—有线 lan2—OW1—有线 lan3—Orin。OW2 5G STA 关联但未桥接；OW4 lan3 无载波。
- **T1 归档实验数据**：笔记本—有线—OW3—2.4G—OW2—5G—OW1—有线—Orin；审计时 OW1 lan2 还接过 OW4 lan3。2026-12-07 的 30 s/500 s/100 题数据属于 T1。
- **T0 目标单跳**：与 T2 数据路径相同；T2 尚未重跑基线。

禁止把 T1 写成“当前单跳”，禁止把 T2 写成“OW2 5G 回程”，禁止把 T1 数据与 ns-3 单跳仿真做数值等价。

## 2. 拓扑证据优先

任何“当前拓扑”结论必须有下列证据之一，并写入实验记录：

- `ip link` / `cat /sys/class/net/<if>/carrier` / `speed`
- `brctl show` / `brctl showmacs br-lan`
- `iw dev` / `iw dev <sta> link`
- `ip rule` / `ip route show table ...`

OpenWrt BusyBox 可能不支持 `ip -br`；不要因命令报错就猜拓扑。

## 3. MAC ACK 语义

- 视频/问题上行最后一跳：OW3 2.4G STA → OW2 2.4G AP；MAC ACK 在 OW3。
- T2 回答下行最后一跳：OW2 2.4G AP → OW3 2.4G STA；MAC ACK 在 OW2（未部署 tracepoint）。
- T1 回答下行第一跳：OW1 5G AP → OW2 5G STA；OW1 5G ACK 不是最后一跳，不能当作端到端/末跳成功。
- `0x88B7` 是网关视频位图/FrameAck；`0x88B8` 是客户端应用 ACK；Wi-Fi MAC ACK 是单跳 MPDU ACK。三者不能混写。
- 归档长跑 `video_mac_* = 0`，`full100_gw.jsonl` 无 `ap_mac`/`mac5g` 事件；不要声称长跑使用了 MAC 快路径。

## 4. 数据口径

- 17.9 fps 是客户端 `video_frames_acked`/30 s；12.19 fps 是网关 `video_frame`/499 s；不是同一指标。
- 48.66% 是网关重组完成率，包含 874 个 `decoded=false`；可用解码帧率是 5,209/12,500 = 41.67%。
- `video_expired` 6,723 是事件数，唯一帧 6,001；193 帧同时完成和过期；不要直接相加做 P95。
- frame age 是网关“首分片到达→重组完成”的窗口，不是采集到模型输入；跨端时钟/源时间戳尚未实现。
- 任何新结果必须同时报告：客户端 ACK 率、网关完成率、`decoded=true` 可用率、唯一超时帧数。

## 5. Git 与文件安全

- 只本地 commit；未经用户明确授权不得 push、force push、reset/clean。
- 仓库根目录有用户原有未提交文件；不要清理、覆盖、提交它们。
- 不提交 SSH 私钥、RDP/密码、`fleet/inventory.json`、`fleet/captures/`、`backups/` 大文件。
- 历史错误记录保留，用纠错说明标注；不要删除或改写原始 JSON/JSONL。

## 6. 实验规则

- 先 T2 默认配置基线，再逐项加 MCS9/EDCA/策略路由；不要把 T1 的补偿配置直接当 T2 基线。
- 不要先重跑 100 题；先做 30 s + 500 s 基线。
- OW4 `lan3` 保持断开；不要为了“管理方便”把它接回 RTC `br-lan`。
- OW2 只反馈、不调度；OW2 队列/EDCA/AI-first 不得修改。
- 新实验必须写 `docs/experiments/`，结果更新 `docs/06`，问题更新 `docs/07`，待办更新 `docs/09`。
- 不确定的写“待确认”，不要把计划写成完成。

## 7. 交接

新 AI 的第一份报告必须包含：

- Git 分支/commit；
- 当前 T2/T1 判定及证据；
- OW2 `phy0.1-sta0` 是否在 `br-lan`；
- OW4 `lan3` 是否有载波；
- OW3 `phy0.0-sta0` 是否唯一 RTC 无线跳；
- 准备执行的只读核查命令和预计时长。

完整交接提示词见 `docs/12_topology_correction_prompt.md`。
