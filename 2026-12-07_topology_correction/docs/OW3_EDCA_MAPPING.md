# OW3 出口 EDCA 映射（2026-12-07）

## 1. 目标

只改 OW3 的 STA egress，把 RTC 的原始 EtherType 映射到 802.11 AC：

| EtherType | 业务 | 默认 TID | AC |
|---|---|---:|---|
| `0x88B5` | 视频分片 | 5 | VI |
| `0x88B6` | 问题 | 4 | VI |
| `0x88B7` | 视频 ACK/控制 | 6 | VO |
| `0x88B8` | 文本 ACK | 6 | VO |

不改 OW2，不改 AP 的 EDCA 参数，不改队列。

## 2. 原理

OW3 的 STA 发送路径是：

```text
laptop -> 有线 -> OW3 bridge -> 2.4G STA -> OW2 AP
```

在 OW3 有线入口用 `tc` 给 skb 写 `priority`，mac80211 在选择 TID/AC 时会读取该值。用 `skbedit priority`：

```sh
tc qdisc add dev <wired> handle ffff: ingress
tc filter add dev <wired> parent ffff: protocol all u32 \
  match u16 0x88b5 0xffff at 12 action skbedit priority 5
```

EtherType 在 Ethernet 头偏移 12；`priority` 是 0–7 的 TID-like 值。

## 3. 使用

```sh
# OW3
./fleet/ow3_edca.sh apply eth1        # eth1 是面向笔记本的有线口
./fleet/ow3_edca.sh show eth1
./fleet/ow3_edca.sh clear eth1
```

如果 OW3 的接口名不是 `eth1`，先 `ip link` / `bridge link` 确认。`tc` 需要 `u32`/`skbedit` 支持（OpenWrt 通常由 `tc` + `kmod-sched-core` 提供）。脚本默认：

```text
video=5  question=4  control/ACK=6
```

## 4. 验证

```sh
tc -s filter show dev eth1 parent ffff:
tc -s qdisc show dev eth1
```

再看 OW3 的 `wifi_dscp` 事件：

```sh
cat /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/format
echo 1 > /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable
```

视频 TX 的 ENQ/ACK 应出现 `tid=5`（如果 tracepoint 解析了 tid；当前 agent 里 tid 字段还是 0，需要补 `tid=` 解析才能直接看到）。没有 tid 字段时，用 `tc -s` 的包计数和 `iw dev <sta> station dump` 的 AC 队列统计间接确认。

## 5. 限制

- 只影响 OW3 上行；下行回答的 EDCA 映射仍在 OW2，不在本脚本范围。
- OW2 官方固件如果关闭/忽略 WMM，OW3 的 TID 映射不会产生预期的 AC 差异；需要实测 `iw phy`/`station dump`。
- `tc` 的 ingress `skbedit` 必须在内核模块可用时才能加载；如果 `tc` 报 `Operation not supported`，先确认 `sch_skbedit`/`act_skbedit`。
- 这是“优先级映射”，不是 AP 侧队列调度；不要把它等同于仿真里的 AP fq-codel/quota/ai-first。
