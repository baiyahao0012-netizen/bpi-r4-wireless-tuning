# RTC over Wi-Fi：L2 RTC vs 传统五层栈（真机 + ns-3 仿真）

**最后更新：2026-12-07**

## 给新接手的 AI

先读：

1. [docs/README.md](docs/README.md) — 文档索引
2. [docs/00_project_overview.md](docs/00_project_overview.md) — 项目目标/进度
3. [docs/01_architecture.md](docs/01_architecture.md) — 拓扑/模块/数据流
4. [docs/10_handoff.md](docs/10_handoff.md) — 交接摘要/坑/下一步
5. [docs/09_todo.md](docs/09_todo.md) — 待办

然后按任务读 [docs/03_code_guide.md](docs/03_code_guide.md)、[docs/05_experiment_design.md](docs/05_experiment_design.md)、[docs/06_experiment_results.md](docs/06_experiment_results.md)、[docs/07_issues_and_solutions.md](docs/07_issues_and_solutions.md)。

## 项目一句话

在 BPI-R4 + Orin 测试床上，把 RTC 视频/文本从 IP 栈移到 802.11 L2（0x88B5/0x88B6），复现仿真 100 ms deadline / FrameAck / 组 ACK / RTX / FEC，并与 UDP/TCP 五层栈在 2.4G OBSS 下对比。

## 当前状态（2026-12-07）

- L2 视频/文本/ACK/FrameAck/组位图/RTX：已完成；
- 固定 10+1 FEC：已完成；动态 FEC 仍自激；
- 0.03× 完整 100 题：**100/100 回答、53 正确、67 格式；视频完成率 48.7%；TTFT p95 3.65 s；E2E p95 6.08 s**；
- 30 s 正常点：538/751（17.9 fps）；500 s 平均 12.2 fps，长跑稳定性待查；
- OW2 AP 反馈代码完成但未真机验证；OW2 队列/EDCA 未做调度；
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

- OW2 官方固件默认不修改；OW2 反馈方案是额外内核/tracepoint，不属于官方 AP 能力；
- 不把计划写成已完成；实验数据必须可追溯；
- 不 push 远程仓库，除非用户明确授权；
- 不提交 SSH 私钥、RDP/密码、`fleet/inventory.json`、`backups/` 大文件。
