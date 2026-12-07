# EXP-2026-12-07-OBSS003-NORMAL：0.03× 正常点恢复

## 1. 目的

把 0.03× OBSS 的视频完成率从 6.8–14.8% 拉回旧 0.03× 的约 17.9 fps。

## 2. 假设

根因不是 OBSS 强度本身，而是 OW1 上行只走一个 STA、OW3 TX 掉到 6 Mbps、视频默认 BE。

## 3. 拓扑/环境

笔记本—OW3 2.4G—OW2 AP—5G—OW1—Orin；OW4 OBSS 0.03×；4 OBSS STA。

## 4. 配置/执行

1. `fleet/ow1_obss_policy.sh`：`.150/.154/.157` table 200/204/207；
2. `fleet/ow3_main_rate.sh`：`iw dev phy0.0-sta0 set bitrates eht-mcs-2.4 9`；
3. `fleet/ow3_edca.sh apply lan2`：0x88B5→TID5、0x88B6→4、0x88B7/8→6；
4. 30 s 固定 10+1 冒烟。

## 5. 结果

| 配置 | ACK/完成帧 | 完成率 |
|---|---:|---:|
| 仅策略路由 + MCS9 | 111/751 | 14.8% |
| 再加 OW3 EDCA | **538/751** | **71.6%（17.9 fps）** |

- OW2 CCA 从 86.3% 降到 74.9%；
- OW1 `sta0/sta4` TX 开始分摊；
- 30 s TTFT 正常、回答非空。

## 6. 结论

30 s 正常点恢复；但 `tc -s filter` 的 `Sent` 仍为 0，EDCA 真实覆盖需进一步确认。

## 7. 原始数据

`smoke_obss003_edca.json`、`OBSS003_NORMAL_POINT.md`、`ow3_edca.sh` 输出。
