# OW2 AP 反馈-only 实现（2026-12-07）

## 1. 目标与边界

只让 OW2 把 **AP 下行 TX 的 MAC 事件**反馈出来，供文本回答的重传机制使用。

**不做的部分：**

- 不改 fq-codel / flow-quota / ai-first；
- 不改 AP 侧 EDCA 参数；
- 不改 AP 队列长度、AQL、airtime fairness；
- 不改 OW2 的转发/桥接行为。

OW2 仍然是官方 FIFO/默认队列，只是从“黑盒”变成“可观测”。

## 2. 事件语义

OW2 的 `wifi_dscp` tracepoint 在上行/下行两个方向都会触发。对文本回答，只关心下行 AP TX：

| stage | 含义 | 用途 |
|---|---|---|
| ENQ | mac80211 TXQ 入队 | 记录排队起点 |
| DEQ | 从 TXQ 取出，交给 mt7996 | 计算 mac80211 队列时延 |
| ACK | 发送完成/失败 | `acked=1` 成功；`acked=0` 重传超限；`dropped=1` 本地丢弃 |
| RX | AP 收到 STA 上行帧 | 不用于回答下行 |

事件里的 `tag` 是 RTC 头的 32-bit tag：

- 视频：`(frame_idx << 16) | frag_idx`
- 问题：`0x40000000 | qid`
- 回答：`0x80000000 | (qid << 12) | seq`
- ACK/控制：`0xC0000000 | ...`

ACK 阶段 payload 已加密，`tag=0`，agent 用 `skb` 指针从 ENQ 关联。

与仿真事件的对应关系：

- `acked=1` → `AckedMpdu`
- `acked=0` → `DroppedMpdu`（重传超限）
- `dropped=1` → `MacTxDrop`（本地丢弃/入队失败）

## 3. 内核/模块

`wifi_dscp` 在 OW3 的合并 `mac80211.ko` 里，OW2 要用同样的内核/模块：

- OW3 合并内核：`mac80211.ko` md5 `f452c68ca1085362cf3b8b1dacc8b9f3`
- OW2 官方：`mac80211.ko` md5 `d562be21...`（0x280）
- 两者不能混用；必须 FIT + `/lib/modules/6.6.73` 全量替换。

因此 OW2 的部署方式与 OW1 相同：

1. 备份 OW2 FIT/配置；
2. 写入 OW3 的合并 FIT；
3. 复制 OW3 的 `/lib/modules/6.6.73`；
4. 恢复 OW2 的 `wireless/network/firewall/dhcp`；
5. 重启并验证 `wifi_dscp/format` 含 `tag/dropped/ts_real`。

现有 354/RTC 扩展已经让 `ieee80211_free_txskb()` 走 `dropped=1` 的 ACK 路径；如果某些 mt7996 内部丢弃不经过该路径，才需要再补 trace。先以现有内核验证，不先改驱动。

> 注意：OW3 合并内核里也编入了 360 WDRR 补丁。它默认权重为 1，实测无效，本方案不启用任何 WDRR/EDCA 参数；如果你要求 OW2 镜像里完全不含调度代码，构建时去掉 360，只保留 354 + RTC + 355。

## 4. Agent

`fleet/rtc_fb_agent.c` 新增：

- `--role ow3|ow1_5g|ow2_ap`
- `--iface <name>`（写入 `ifindex`）
- `--filter1 all|video|q|ans|ctrl`

编译（OpenWrt SDK 交叉编译器）：

```sh
aarch64-openwrt-linux-musl-gcc -O2 -static \
  -o rtc_fb_agent fleet/rtc_fb_agent.c
```

OW2 运行：

```sh
# 假设 2.4G AP 接口是 phy0-ap0
/tmp/rtc_fb_agent \
  --role ow2_ap \
  --dest 192.168.240.20:9999 \
  --iface phy0-ap0 \
  --filter1 ans
```

`reserved` 字段写入 role，所以 Orin 能区分 OW1 5G 和 OW2 2.4G 的事件。

也可以用 `fleet/start_fb_agent.sh`：

```sh
./start_fb_agent.sh start ow2_ap 192.168.240.20:9999 phy0-ap0 ans
```

## 5. 网关

`fleet/rtc_gateway_orin.py` 新增：

- 解析 `reserved` 的 role；
- `role=ow2_ap` 时走 `_on_ap_mac_event()`；
- ENQ/DEQ 记录 `ap_enq/ap_deq`，ACK 时计算：
  - `queue_ms = DEQ - ENQ`
  - `ack_ms = ACK - DEQ`
- `ENQ` 时调用 `ReliableBuffer.on_mac_enq(key)`：AP 已入队，暂停短 RTO，避免在 AP 队列里重复发送；
- `DEQ` 时调用 `ReliableBuffer.on_mac_deq(key)`：记录 AP 出队时间，继续等 ACK/drop；
- `acked=1` 时调用 `ReliableBuffer.on_mac_ack(key, True)`：AP 已成功发到最后一跳 Wi-Fi，
  将应用层 RTO 从 300 ms 延后到 `mac_rto`（默认 600 ms），避免 app ACK 丢失造成重复回答；
- `acked=0` 或 `dropped=1` 时调用 `ReliableBuffer.retry_now(key)`；
- `role=ow1_5g` 保持原有 5G 逻辑；
- `--no-mac-feedback` 可退回纯应用 ACK/RTO。

新增统计：

```text
ap_mac_acked / ap_mac_failed / ap_mac_dropped / ap_mac_retx
```

## 6. 验证

在 OW2：

```sh
cat /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/format
echo 1 > /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable
./start_fb_agent.sh start ow2_ap 192.168.240.20:9999 phy0-ap0 ans
```

在 Orin 观察：

```sh
python3 fleet/rtc_fb_listen.py --port 9999 --role ow2_ap --timeout 20
```

期望下行回答时看到：

```text
ENQ role=ow2_ap dir=0 tag=... 
DEQ role=ow2_ap dir=0 tag=...
ACK role=ow2_ap dir=0 tag=... acked=1 retry=0 dropped=0
```

再人为制造失败（低速率/强干扰），确认：

- `acked=0` 时网关日志出现 `ap_mac` + `ap_mac_retx`；
- `dropped=1` 时同样立即重发；
- `--no-mac-feedback` 时只走 300 ms RTO。

## 7. 仍然做不到的

- mt7996 固件内部的**逐次**重传时间线：355 只给最终 retry 次数。
- AP 的聚合/BA/队列调度决策：没有改固件/调度器，仍然是官方行为。
- AP 空口/硬件队列时延的完整分解：只能测 mac80211 ENQ/DEQ，再用 ACK−DEQ 推断。
- 任何 AP 调度收益（fq-codel/quota/ai-first/EDCA）：本方案不涉及。

## 8. 本次实现清单

| 文件 | 内容 |
|---|---|
| `fleet/rtc_fb_agent.c` | `--role`、`--iface`、`--filter1/2 video/q/ans/ctrl/all`；`reserved=role`，`ifindex` 写入 |
| `fleet/rtc_fb_events.py` | 44 B 事件统一解析，role/stage 常量 |
| `fleet/rtc_gateway_orin.py` | `role=ow2_ap` 的 ENQ/DEQ/ACK 处理、`ap_mac_*` 统计、失败立即 `retry_now` |
| `fleet/reliable.py` | `retry_now()` 返回是否真正重发；`on_mac_ack()` 用 AP ACK 抑制短 RTO |
| `fleet/rtc_camera_client.py` | OW3 视频 MAC 失败/丢弃立即补发；`--[no-]mac-feedback` |
| `fleet/start_fb_agent.sh` | OW2/OW1/OW3 启停 agent |
| `fleet/test_fb_events.py` | 事件解析单元测试（2 个） |
| `fleet/test_ap_feedback.py` | AP 反馈单元测试（5 个） |
| `fleet/test_video_mac_feedback.py` | 视频 MAC 反馈单元测试（5 个） |

单元测试已通过：

```text
test_rtc_state.py            7/7
test_fb_events.py            2/2
test_ap_feedback.py          5/5
test_video_mac_feedback.py   5/5
```

未在真机运行：当前笔记本不在 192.168.240.x，OW2/OW3 不可达；内核刷机和 2296 B 测试需要回到测试床执行。

一句话：**OW2 只多了一个“MAC 事件 UDP 出口”，队列和调度仍然是官方默认。**
