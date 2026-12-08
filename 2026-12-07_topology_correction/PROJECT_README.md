# RTC over Wi-Fi：L2 RTC vs 传统五层栈（真机 + ns-3 仿真）

**最后更新：2026-12-07**

## 给新接手的 AI

先读：

1. [docs/README.md](docs/README.md) — 文档索引
2. [docs/11_topology_correction.md](docs/11_topology_correction.md) — **拓扑唯一事实源（T2/T1/T0）**
3. [docs/00_project_overview.md](docs/00_project_overview.md) — 项目目标/进度
4. [docs/01_architecture.md](docs/01_architecture.md) — 修正后的拓扑/模块/数据流
5. [docs/10_handoff.md](docs/10_handoff.md) — 交接摘要/坑/下一步
6. [docs/09_todo.md](docs/09_todo.md) — 待办

然后按任务读 [docs/03_code_guide.md](docs/03_code_guide.md)、[docs/05_experiment_design.md](docs/05_experiment_design.md)、[docs/06_experiment_results.md](docs/06_experiment_results.md)、[docs/07_issues_and_solutions.md](docs/07_issues_and_solutions.md)。拓扑纠错交接提示词见 [docs/12_topology_correction_prompt.md](docs/12_topology_correction_prompt.md)。

## 项目一句话

在 BPI-R4 + Orin 测试床上，把 RTC 视频/文本从 IP 栈移到 802.11 L2（0x88B5/0x88B6），复现仿真 100 ms deadline / FrameAck / 组 ACK / RTX / FEC，并与 UDP/TCP 五层栈在 2.4G OBSS 下对比。

## 当前状态（2026-12-07，拓扑纠错后）

> **拓扑警告**：当前 T2 是单跳 2.4G：`笔记本—OW3—2.4G—OW2—有线 lan2—OW1—有线 lan3—Orin`。归档的 2026-12-07 30 s/500 s/100 题数据属于 **T1 两跳历史**（OW2 用 5G STA 回 OW1；审计时 OW1 lan2 还接过 OW4 lan3），不是 T2 单跳。详见 [docs/11_topology_correction.md](docs/11_topology_correction.md)。

- L2 视频/文本/ACK/FrameAck/组位图/RTX：已完成；
- 固定 10+1 FEC：已完成（T1 历史）；动态 FEC 仍自激；
- T1 0.03× 完整 100 题：**100/100 回答、53 正确、67 格式；视频重组完成率 48.7%、解码可用率 41.67%；TTFT p95 3.65 s；E2E p95 6.08 s**；
- T1 30 s 客户端 ACK 538/751（17.9 fps）；T1 500 s 网关完成 12.19 fps；两者不是同一指标，且都不是 T2 单跳；
- T2 拓扑已确认，但 **T2 基线尚未重跑**；
- 归档长跑 `video_mac_* = 0`，MAC 快路径未实际生效；OW2 AP 反馈代码完成但未真机验证；
- 真机 vs 仿真差异、失败实验、坑：见 docs。

## 目录

```text
fleet/      客户端/网关/协议/FEC/反馈/OBSS/测试脚本
probe/      原始 L2 探测
docs/       交付文档、实验记录、报告索引
backups/    FIT/模块备份（大文件，Git 忽略）
```

## 快速运行

见 [docs/02_environment.md](docs/02_environment.md) 和 [docs/10_handoff.md](docs/10_handoff.md) 的“怎么跑”。

## 约束

- **拓扑**：当前 T2 单跳；归档 2026-12-07 30 s/500 s/100 题是 T1 两跳历史，不能当 T2 单跳；详见 [docs/11_topology_correction.md](docs/11_topology_correction.md)；
- OW2 官方固件默认不修改；OW2 反馈方案是额外内核/tracepoint，不属于官方 AP 能力；
- 不把计划写成已完成；实验数据必须可追溯；
- 不 push 远程仓库，除非用户明确授权；
- 不提交 SSH 私钥、RDP/密码、`fleet/inventory.json`、`backups/` 大文件。
