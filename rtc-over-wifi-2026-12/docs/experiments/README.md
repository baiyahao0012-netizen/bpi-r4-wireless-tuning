# 实验记录索引

**最后更新：2026-12-07**

每次重要实验一个文件。原始数据在仓库根目录（已纳入 Git）或文档中标注的本地路径；未纳入 Git 的大文件在对应记录里说明。

> **拓扑标签**：2026-12-07 的 30 s/500 s/100 题/FEC 数据属于 **T1 两跳历史**，不是 T2 单跳；旧 2026-12-04 数据拓扑待核实。详见 [../11_topology_correction.md](../11_topology_correction.md)。

| 编号 | 名称 | 状态 | 文件 |
|---|---|---|---|
| EXP-2026-12-01-KERNEL | OW3/OW1 wifi_dscp RTC 扩展与移植 | 已完成且已验证 | [EXP-2026-12-01-KERNEL.md](EXP-2026-12-01-KERNEL.md) |
| EXP-2026-12-04-L2-100Q | 旧协议 100 题 OBSS 标定 | 已完成（拓扑待核实；非单跳） | [EXP-2026-12-04-L2-100Q.md](EXP-2026-12-04-L2-100Q.md) |
| EXP-2026-12-07-FEC-DYNAMIC | 动态 FEC 自激复测 | 已完成（T1 两跳历史） | [EXP-2026-12-07-FEC-DYNAMIC.md](EXP-2026-12-07-FEC-DYNAMIC.md) |
| EXP-2026-12-07-FEC-FIXED | 固定 10+1 无 OBSS | 已完成（T1 两跳历史） | [EXP-2026-12-07-FEC-FIXED.md](EXP-2026-12-07-FEC-FIXED.md) |
| EXP-2026-12-07-OBSS003-NORMAL | 0.03× 正常点恢复（策略/MCS/EDCA） | 已完成（T1 30 s，客户端 ACK） | [EXP-2026-12-07-OBSS003-NORMAL.md](EXP-2026-12-07-OBSS003-NORMAL.md) |
| EXP-2026-12-07-OBSS003-FULL | 0.03× 完整 100 题（固定 10+1） | 已完成（T1 两跳历史，单 seed） | [EXP-2026-12-07-OBSS003-FULL.md](EXP-2026-12-07-OBSS003-FULL.md) |
| EXP-2026-12-07-MODEL-404 | 模型名错误导致空回答 | 已完成且已验证 | [EXP-2026-12-07-MODEL-404.md](EXP-2026-12-07-MODEL-404.md) |
| T2 单跳基线 | 当前拓扑、默认配置 | 尚未开始 | 见 [../09_todo.md](../09_todo.md) |
| EXP-SIM-L2-AB | 仿真 A/B 与 OBSS 设计 | 已有历史结果 | [EXP-SIM-L2-AB.md](EXP-SIM-L2-AB.md) |

## 通用说明

- 原始 JSON/JSONL 在仓库根目录：`fec_*.json`、`smoke_*.json`、`obss003_full_100.json`、`full100_gw.jsonl`、`obss003_full_100_metrics.json`。
- 真机大日志在 Orin `/tmp`（未纳入 Git），记录中标注。
- 不要混用旧协议/新协议、3/4 STA、200/100 ms、动态/固定 FEC。
