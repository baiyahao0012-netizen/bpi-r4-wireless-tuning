# EXP-2026-12-07-FEC-FIXED：固定 10+1 无 OBSS

> **拓扑标签：T1 两跳历史，不是 T2 单跳。** 本实验在 `OW3→OW2 2.4G，OW2→OW1 5G` 上完成；OW2 `lan3` 未接。626/626 是 T1 历史基线；T2 需重跑。详见 [../11_topology_correction.md](../11_topology_correction.md)。

## 1. 目的

验证固定 10+1（每组最多 10 数据 + 1 XOR）是否能替代自激的动态 FEC。

## 2. 假设

固定 10+1 开销约 12%，单缺片可恢复，不会压垮 2.4G 上行。

## 3. 拓扑/环境

同 EXP-FEC-DYNAMIC：**T1 两跳（2.4G + 5G 回传）**；未启动 9 类 OBSS 背景流；25 s。

## 4. 配置

- `--fixed-fec --fixed-fec-group 10 --fixed-fec-count 1`
- 720p25/6 Mbps，100 ms，H.264。

## 5. 结果

| 指标 | 值 |
|---|---:|
| 发送帧 | 626 |
| 视频分片 | 13,831 |
| FEC 包 | 1,662（12.0%） |
| ACK/完成帧 | 626 |
| dropped 帧 | 0 |
| 客户端分片重传 | 32 |
| TTFT p50 | 276 ms |
| 网关 FEC 恢复 | 2 |

## 6. 结论

固定 10+1 明显优于动态 FEC；**已完成（T1 两跳历史）**，作为 T1 历史基线；T2 单跳需重跑后再定基线。

## 7. 局限

仍只能每组补 1 片；OBSS/长跑下视频完成率会下降（见 EXP-OBSS003-FULL）。

## 8. 原始数据

`fec_fixed_10p1.json`、`docs/FEC_QUICK_STATUS.md`。
