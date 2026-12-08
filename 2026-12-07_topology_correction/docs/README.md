# RTC over Wi-Fi 交付文档索引

**最后更新：2026-12-07（拓扑纠错）**

> **先读 [11_topology_correction.md](11_topology_correction.md)。** 原有文档把 T1 两跳写成“当前单跳”；T2 当前是单跳 2.4G，归档的 2026-12-07 30 s/500 s/100 题数据属于 T1 两跳历史。拓扑纠错提示词见 [12_topology_correction_prompt.md](12_topology_correction_prompt.md)。

这个目录是项目的统一交付入口。新接手的 AI/人请先按下面的顺序读，不要先改代码。

## 1. 新 AI 必读顺序

1. [11_topology_correction.md](11_topology_correction.md) — **唯一拓扑事实源（T2/T1/T0）**
2. [00_project_overview.md](00_project_overview.md) — 项目是什么、目标、当前进度
3. [01_architecture.md](01_architecture.md) — 修正后的拓扑、硬件、软件模块、数据流
4. [10_handoff.md](10_handoff.md) — 交接摘要、坑、限制、下一步
5. [09_todo.md](09_todo.md) — 未完成事项和优先级
6. 按任务再读 [03_code_guide.md](03_code_guide.md)、[05_experiment_design.md](05_experiment_design.md)、[06_experiment_results.md](06_experiment_results.md)、[07_issues_and_solutions.md](07_issues_and_solutions.md)

## 2. 文档地图

| 文档 | 用途 |
|---|---|
| [00_project_overview.md](00_project_overview.md) | 背景、目标、技术路线、总体状态 |
| [01_architecture.md](01_architecture.md) | 测试床、仿真、模块、数据流、协议 |
| [02_environment.md](02_environment.md) | 系统/工具链/设备/IP/构建/回滚 |
| [03_code_guide.md](03_code_guide.md) | 真实文件、类、函数、调用链、参数 |
| [04_implementation.md](04_implementation.md) | 已实施的代码修改、目的、验证状态 |
| [05_experiment_design.md](05_experiment_design.md) | 仿真 A/B、硬件对照、指标定义 |
| [06_experiment_results.md](06_experiment_results.md) | 真实结果、原始数据位置、局限 |
| [07_issues_and_solutions.md](07_issues_and_solutions.md) | Bug、根因、修复、失败排查 |
| [08_technical_decisions.md](08_technical_decisions.md) | 关键决策、备选方案、限制 |
| [09_todo.md](09_todo.md) | 待办、风险、依赖 |
| [10_handoff.md](10_handoff.md) | 新 AI 快速接手入口 |
| [11_topology_correction.md](11_topology_correction.md) | **拓扑纠错唯一事实源：T2/T1/T0、端口、数据流、ACK 语义、影响清单** |
| [12_topology_correction_prompt.md](12_topology_correction_prompt.md) | 可直接复制给新 AI 的拓扑纠错交接提示词 |

实验单记录在 [experiments/README.md](experiments/README.md)，阶段报告索引在 [reports/README.md](reports/README.md)。

## 3. 状态标记

本文档统一使用：

- **已完成且已验证**：有代码、有实际运行/测试数据。
- **已完成但尚未验证**：代码已写，缺真机或端到端验证。
- **正在进行**：实验/开发正在跑，结果未收口。
- **尚未开始**：只有计划，没有实现。
- **待确认**：现有材料不足，不能下结论。

## 4. 重要说明

- 2026-12-07 的完整 0.03× 100 题实验属于 **T1 两跳历史**：100/100 回答、53 正确；视频重组完成率 48.7%、解码可用率 41.67%；结果见 [06_experiment_results.md](06_experiment_results.md)。它不是 T2 单跳结论。
- 现有 `docs/` 下 2026-12-04 的报告是历史基线，不删除；其拓扑可能早于 T1/T2，引用前先看 [11](11_topology_correction.md)。
- 任何结论必须能追溯到代码、原始 JSON/JSONL、日志或对应实验记录；没有证据的写“待确认”。
- 不把计划写成已完成；不把旧协议/新协议的数据混在一张表里。
