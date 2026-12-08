# EXP-SIM-L2-AB：仿真 A/B 与 OBSS 设计

## 1. 目的

在 ns-3 中比较传统五层栈与 L2-native AI 业务传输，并评估 OBSS。

## 2. 设计

| 臂 | 视频 | 文本 |
|---|---|---|
| Baseline | IPv4/UDP | WebSocket/TCP |
| L2-native | 0x88B5 L2 | 0x88B6 L2 |
| L2 只去层 | L2，FCFS/no TC/no reliability | L2 |
| L2 最终 | L2 + quota + MAC/TC 反馈 | L2 |
| OBSS | L2 + 第二 BSS | L2 |

- 802.11be 5GHz 20MHz，AP=server，AI client STA；9 类背景；
- 标准负载 low/medium/saturated/overloaded；L2 正式结果 18 台/20 样本、27 台/100 样本；
- 模板 `traffic-baseline.toml`、`traffic-l2-native.toml`、`traffic-l2-obss.toml`。

## 3. 历史结果（来自旧报告）

| 指标（18 台，20 样本） | Baseline | L2 只去层 | L2 最终 |
|---|---:|---:|---:|
| TTFT | 392 ms | 539 ms | 386 ms |
| 视频投递率 | 76.99% | 99.99% | 99.36% |
| 回复完整率 | 100% | 2.70% | 100% |
| 准确率 | 78.40% | 0% | 81.10% |

过载 27 台/100 样本：Baseline TTFT 4,197 ms/完整率 33.9%；L2 最终 586 ms/92.5%。

## 4. 结论

仿真表明“只去层”不够，必须补准入/可靠性；L2 最终在仿真中显著优于 Baseline。

## 5. 与真机关系

仿真 5G/18 STA/2296B 与真机 2.4G/4 STA/1400B 不同，不能直接数值比较。真机 0.03× 完整结果见 [EXP-2026-12-07-OBSS003-FULL.md](EXP-2026-12-07-OBSS003-FULL.md)。

## 6. 原始资料

- `docs/SIM_DEV_L2_ALIGNMENT.md`
- `docs/PROJECT_DELIVERY_2026-12-04.md`
- `docs/FINAL_REPORT_2026-12-04.md`
- 仿真仓库 `https://github.com/mchmch11/ns3-agent` 分支 `dev_l2`，commit `9deefb4f...`
