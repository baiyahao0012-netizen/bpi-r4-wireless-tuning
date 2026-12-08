# 0.03× OBSS 正常工作点恢复（2026-12-07）

## 1. 现象

修正模型名和 `udp_rate -n` 后，0.03× 仍然只有约 **6.8 fps**，远低于旧 0.03× 的 **17.88 fps**。

## 2. 三个根因

### 2.1 OW1 源地址策略路由丢失

OW1 的 `.150/.154/.157` 三个 STA 没有 `ip rule`，所有上行都走 `phy0.0-sta7`，1.2 Mbps 背景上行压在一个 6 Mbps STA 上。

恢复：

```sh
./fleet/ow1_obss_policy.sh
```

恢复后 OW1 `sta0/sta4` 的 TX 开始分摊，OW2 CCA 从 **86.3%** 降到 **74.9%**。

### 2.2 OW3 主链路 TX 速率掉到 6 Mbps

`iw dev phy0.0-sta0 link` 显示：

```text
rx bitrate: 114.7 MBit/s
tx bitrate: 6.0 MBit/s
```

RTC 视频是上行，6 Mbps 直接成为瓶颈。

修复：

```sh
./fleet/ow3_main_rate.sh
```

强制 EHT MCS9 后 TX 回到 **114.7 Mbps**。

### 2.3 视频默认进 BE 队列

OW3 的原始 0x88B5/0x88B6 没有优先级，默认 BE，和 OBSS 背景同队。应用：

```sh
./fleet/ow3_edca.sh apply lan2
```

映射：

```text
0x88B5 video -> TID5 / VI
0x88B6 question -> TID4 / VI
0x88B7/0x88B8 control/ACK -> TID6 / VO
```

## 3. 30 s 验证

| 配置 | ACK/完成帧 | 完成率 |
|---|---:|---:|
| 仅策略路由 + MCS9 | 111/751 | 14.8% |
| 再加 OW3 EDCA | **538/751** | **71.6%（17.9 fps）** |

结论：0.03× 正常工作点已恢复到旧 0.03× 的 **约 17.9 fps**。
