# EXP-2026-12-08 A-MSDU/A-MPDU 粒度审计 + 队列模型对齐（真机，两轮内核）

**结论**：当前配置下文本/洪泛流量**未发生 A-MSDU/A-MPDU 聚合**（全部事件 `ampdu=0 amsdu=0`，
长度均为单帧）；文本事件与发送 **1:1 闭合**（171 发送 = 122 acked + 49 dropped）；
三种丢弃原因（500 ms 寿命 / 队列满 / 重试上限）与仿真一致；审计还发现并修复了
**ACK 阶段无过滤**（洪泛帧产生 58.7 万条无效事件/6 s）的问题。

## 1. 内核改动（backports-6.12.6 第三次迭代）

- `wifi_dscp` trace 增加 `ampdu`（`IEEE80211_TX_CTL_AMPDU`）与 `amsdu`
  （`IEEE80211_TX_CTRL_AMSDU`）字段，四个阶段都带（RX 置 0）。
- `600-rtc-txq-queue-model.patch`（在 500 ms 寿命基础上扩展）：
  `rtc_txq_max_pkts`（默认 500，0=关）：`ieee80211_txq_enqueue()` 在入队前检查
  `tin->backlog_packets`，满则 `ieee80211_free_txskb()`（tail drop，`dropped=1`），
  对齐 ns-3 `WifiMacQueue MaxSize=500`。
- ACK 阶段过滤修复：条件加 `IEEE80211_TX_CTL_REQ_TX_STATUS`（ENQ 只为被跟踪的帧设置），
  修复前所有数据帧（含洪泛）都产生 ACK 事件。
- agent：ACK 且 `acked=0` → 归一化 `dropped=1`（ns-3 `DroppedMpdu(retry-limit)` 语义）。
- 模块：md5 `7db32f9527dc15805f67a4e06faf5efe`（8,267,936 B），vermagic/`__this_module`
  与 f452 一致，未定义符号与 rtc500 零差异；备份：OW2 `/overlay/rtc_backup_20261207/`
  （`mac80211_audit2_20261208.ko`、`mac80211_audit_qcap_20261208.ko`、`mac80211_rtc500_…`、`mac80211_f452_…`）。

## 2. 第一轮：纯 trace 审计（无 agent）

场景：20 题合成回答（qid 900–919），10 题干净 + 10 题 UDP 洪泛（6 s、58.7 万包）。

| 指标 | 数值 |
|---|---:|
| answer ENQ | 171（19 题 × 9 次发送） |
| ENQ → DEQ → ACK 闭合 | `deq_ack=106`，`deq_drop=17`（500 ms 寿命），`enq_drop_no_deq=48`（队列满 tail drop） |
| ACK 终态 | 171 = 122 acked + 49 dropped（一一对应） |
| `ampdu=1` / `amsdu=1` | **0 / 0**（含洪泛 1242 B 帧） |
| trace 行数 | 588,234（其中 587,698 为洪泛帧 ACK 事件——过滤缺陷） |

## 3. 第二轮：修复 ACK 过滤 + agent 归一化验证

- 同样 39 万包洪泛：trace **43 行**（仅被监控 DSCP 的 SSH 流量），洪泛不再产生事件。
- 网关（mac 模式）+ agent v2（归一化）+ 20 题 + 6 s 洪泛：

```
questions=20, answers=97 (= 20 首发 + 77 retx)
ap_mac_acked=13, ap_mac_dropped=84, ap_mac_failed=0, ap_mac_retx=77
fb_heartbeats=51
```

- 账目：97 次发送 = 13 acked + 84 dropped（1:1）；`ap_mac_failed=0` 证明重试失败已归一化为
  `dropped=1`；84 个 drop 中 77 个触发立即重发（其余 7 个达到 9 次预算后终止）。

## 4. 结论与剩余

- 事件粒度：以 skb（=单 MPDU，当 A-MSDU 关闭）为单位，与仿真逐 MPDU 语义一致；
  当前 4addr 下行未观察到聚合，文本「事件唯一裁决」成立。
- 视频域 A-MSDU 聚合待真实笔记本客户端 E2E 时用同一探针复核（无需再改内核）。
- 探针（ampdu/amsdu 字段）常驻 trace，开销静态分支；`rtc_txq_max_pkts` 可 0 关闭。
