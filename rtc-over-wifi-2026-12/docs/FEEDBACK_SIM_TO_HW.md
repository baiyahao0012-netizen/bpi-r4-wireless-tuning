# 逐帧 MAC 反馈：基于仓库既有内核工作的重新分析

**约束**：OW2（AP）保持不变；OW1、OW3 作为端侧网卡可以修改。
**复核日期**：2026-12-01
**依据**：`D:\Desktop\AI 辅助对话` 仓库（bpi-r4-wireless-tuning），以及 OW1/OW3 实机探测。

---

## 0. 先纠正上一版的判断

上一版我查了 `drv_tx_status` tracepoint、kprobe、BTF，结论是"当前固件拿不到逐帧反馈"。**这个结论不完整**：

- 我只查了 `tx_status` 相关的 tracepoint，漏了仓库里自己加的 **`mac80211:wifi_dscp`**；
- OW3 当前跑的 `mac80211.ko` 就是仓库 2026-11-02 的合并内核（md5 `e86e188e...`），`wifi_dscp` **已经注册并可用**（ID 1042）；
- 我在 OW3 上实测触发成功：

```text
dir=1 stage=3 dscp=0x88 len=60 skb=... acked=0 retry=0   (RX)
dir=0 stage=2 dscp=0x00 len=79 skb=... acked=0 retry=0   (ACK)
```

所以问题不是"能不能做"，而是**把已有的 tracepoint 从 IPv4 DSCP 扩展到 RTC 的 EtherType，并接到应用层状态机上**。

---

## 1. 现有 tracepoint 能提供什么

`wifi_dscp` 的字段：

| 字段 | 含义 |
|---|---|
| `dir` | 0=TX，1=RX |
| `stage` | 0=ENQ，1=DEQ，2=ACK，3=RX |
| `dscp` | IPv4 ToS（ECN 掩码）；ACK 阶段为 0（已加密） |
| `len` | 帧长 |
| `skb` | 内核 skb 指针，用于关联 ENQ→DEQ→ACK |
| `ts` | `ktime_get_ns()` |
| `acked` | ACK 成功=1；失败/丢弃=0 |
| `retry` | 该帧的 MAC 层重传次数（来自 355 补丁） |

四阶段合起来可以算出：

- **软件队列时延** = DEQ − ENQ
- **空口接入时延** = ACK − DEQ
- **端到端 MAC 时延** = ACK − ENQ
- **重传率** = retry / 帧数

这正好覆盖仿真反馈状态机需要的：
- ACK 成功 → `acked=1`；
- 重传上限失败 → ACK 阶段 `acked=0`；
- 本地丢弃 → `ieee80211_free_txskb` 走的也是 ACK 阶段（`acked=0`），但**目前没有区分字段**；
- 重传次数 → `retry`。

### 缺失的三小块

| 缺口 | 现状 | 改动 |
|---|---|---|
| 匹配 RTC EtherType | 只匹配 8 个 IPv4 DSCP | 在 `ieee80211_wifi_dscp_eth/80211` 增加 `0x88B5/0x88B6/0x88B8` 分支，返回合成 dscp（如 0x88 / 0xA0） |
| 32-bit tag | tracepoint 没有 tag 字段 | 在 `TP_STRUCT__entry` 加 `u32 tag`；ENQ/RX 从 L2 头解析（偏移 20），ACK 携带 0，用户态用 `skb` 关联 |
| 本地丢弃标志 | `acked=0` 分不清"重传上限"和"本地丢弃" | 把 `ieee80211_report_used_skb()` 的 `dropped` 参数传进 tracepoint，加 `u8 dropped` |

这三处都是小改，不需要新写模块、不需要 kprobe、不需要 BTF。

---

## 2. 为什么 OW3 一台就够（关键）

上行（笔记本 → Orin）和下行（Orin → 笔记本）在 OW3 上都能看到：

| 方向 | OW3 看到的 | 能得到的反馈 |
|---|---|---|
| 上行 | STA 接口 TX：ENQ/DEQ/ACK | 2.4G 这一跳的 ACK/重传/排队时延（**瓶颈跳**） |
| 下行 | STA 接口 RX：RX 事件 | 最后一跳的到达时间、重复帧、缺口 |
| 下行 | AP 的 2.4G TX | 看不到（AP 不改）；用 OW3 RX + 应用 ACK 推断 |

因此：

- **上行问题帧/视频帧**：OW3 的 tracepoint 直接给出逐帧 ACK/retry，应用可以事件驱动重传，替代 78 ms 超时；
- **下行回答 chunk**：OW3 的 RX 事件给出到达/缺口/重复，应用 ACK 仍是端到端确认；
- **AP 排队延迟**：OW3 的 RX 时间 − 发送端时间（需要时钟同步）或同一端的请求-响应 RTT 估算；
- **AP 重传**：OW3 收到重复 tag 的次数。

OW1 不是必需：它的 5G 下行 ACK 只覆盖 OW1→OW2 这一跳，而瓶颈在 OW2→OW3 的 2.4G。先把 OW3 做通，收益最大、风险最小。

---

## 3. 和仿真状态机的映射

| 仿真事件 | 现有 demo | 接入 tracepoint 后 |
|---|---|---|
| MAC ACK 成功 | 应用 ACK（0x88B8） | `acked=1`，立即退订（上行） |
| 重传上限失败 | ACK 超时 78 ms | `acked=0`，立即补发 |
| 本地丢弃 | 入队拒绝/发送失败事件 | `acked=0 + dropped=1`，立即补发 |
| 重传次数 | 无 | `retry` 字段 |
| 队列时延 | 无 | ENQ/DEQ 时间戳 |
| 空口时延 | 无 | DEQ/ACK 时间戳 |
| 端到端 | 应用 t0/t3 | 应用时间戳 + tracepoint |

注意：ACK 阶段 payload 已加密，**tag 只能用 skb 指针从 ENQ 事件关联**。读 trace 的 agent 要维护一个 `skb → tag` 的短表（TTL 100 ms），按事件顺序解析。

---

## 4. 落地方案

### P0：OW3 tracepoint 适配（3–5 天）

1. 在 OW3 的 SDK 树里改 `net/mac80211/ieee80211_i.h`、`trace.h`、`tx.c`、`status.c`：
   - EtherType 匹配；
   - `tag` / `dropped` 字段；
   - 保持 IPv4 DSCP 原逻辑不变。
2. 只重编 `mac80211.ko`（内核 tracing 配置不变，`struct module` 仍是 0x480，可直接热加载）；
3. 备份现有 `mac80211.ko`（md5 `e86e188e...`），`insmod` 新模块；
4. 用现有 `l2ping/l2echo` 发带 tag 的 `0x88B6` 帧，验证 ENQ/DEQ/ACK 事件、`acked`、`retry`、`tag`；
5. 用 `force_tx_status` 或低速率制造重传，验证 `retry>0`。

### P1：agent + reliable.py 接入（1 周）

1. OW3 跑一个小 agent，读 `trace_pipe`，解析 `wifi_dscp`，按 tag 发 UDP 给笔记本 `192.168.240.10:9999`；
2. `reliable.py` 增加 `mac_event` 输入：
   - `acked=1` → 提前退订；
   - `acked=0` / `dropped=1` → 立即补发；
   - `retry` 高 → 触发码率/配额调整；
3. 保留应用 ACK 作为兜底（下行、事件丢失、跨设备确认）。

### P2：三节点复现 demo（1–2 周）

1. 把 `video_tx.py`/`video_rx_web.py`/`reliable.py`/`l2_ai_sched.py` 从树莓派+单 AP 迁到笔记本+OW3+OW2+OW1+Orin；
2. 视频源换笔记本摄像头或现有 vframes；
3. VLM 从 Ollama 换到 Orin vLLM（`qwen2.5-vl-3b-instruct`）；
4. 指标：STA-TTFT、传输时延、ITL、完成率、重传/补救、AP 黑盒延迟。

### P3：可选 OW1 合并内核（1 周，非必需）

- 如果要做下行 5G 的逐帧 ACK/retry，给 OW1 刷同一套合并内核；
- 代价：`struct module` 从 0x280 变 0x480，**所有模块必须重建**（仓库 `MERGE_RESULT_20261102.md` 有完整流程）；
- 不做也能跑：下行用 OW3 RX + 应用 ACK。

### P4：消融（1 周）

- 超时驱动 vs tracepoint 事件驱动；
- ai-first / quota / fifo；
- 视频码率阶梯；
- 有/无背景流；
- 与仿真趋势对比（不比绝对值）。

---

## 5. 进度差异（重新评估）

| 能力 | 仿真 | 仓库 demo | 现在（复核后） |
|---|---|---|---|
| 去层 L2 协议 | ✅ | ✅ | ✅ 可直接复用 |
| 视频/问答 | ✅ | ✅ 单 AP | ⬜ 需迁到新拓扑 |
| 应用层可靠性 | ✅ | ✅ 100/100 | ✅ 可复用 |
| 应用层调度 | ✅ | ✅ ai-first 50.8 ms | ✅ 可复用 |
| MAC 逐帧 ACK | ✅ | ❌ 78 ms 超时 | **✅ tracepoint 已有，差 EtherType 适配** |
| 重传次数 | ✅ | ❌ | **✅ 355 已编入，差 tag 关联** |
| 本地丢弃事件 | ✅ | ⚠️ 仅入队/发送失败 | **✅ 差 dropped 字段** |
| AP 队列调度 | ✅ | ❌ 实测无效 | ❌ 不做，AP 黑盒 |
| AP 排队时延 | ✅ | ❌ | ⚠️ 用两端推断 |
| VLM 服务 | 抽象 | Ollama | ✅ vLLM 已跑通 |
| 三节点拓扑 | — | — | ✅ 已通 |

结论：**进度比上一版判断的更靠前**。协议、可靠性、调度、视频/问答 demo 都已存在；内核反馈也已有实现。剩下的主要是"适配 + 迁移 + 集成"，不是从零研发。

---

## 6. 风险

1. **重编 mac80211.ko 的版本匹配**：必须用 OW3 当前内核的 SDK 树；`vermagic`/`struct module` 不匹配会加载失败。备份原 ko，失败可回滚。
2. **tracepoint 开销**：逐帧事件在 2k pps 下可接受；10k pps 以上要测 CPU，必要时用 `trace_pipe_raw` 或内核内聚合。
3. **tag 关联**：ACK 阶段只能靠 `skb` 指针；指针复用/事件乱序要用 TTL 和顺序表处理。
4. **A-MSDU/聚合**：一次 RX 可能对应多个 tag；按 payload 解析仍可逐帧确认。
5. **AP 黑盒**：只能推断排队/丢包，不能控制；报告口径要写清楚。
6. **WDRR 不要再用**：实测 fq 层 per-AC 权重无效；应用层调度才是可控入口。
7. **OW1 全量合并内核成本高**：非必需，先做 OW3。

---

## 7. 一句话回答

**可以完整实现，而且大部分已经做完了。** OW3 现在就跑着带 `wifi_dscp` tracepoint 的合并内核；只要把匹配从 IPv4 DSCP 扩到 `0x88B5/0x88B6/0x88B8`、加一个 32-bit tag 和 `dropped` 标志，就能把逐帧 ACK/重传/本地丢弃事件接进现有的 `reliable.py`，把 78 ms 超时换成事件驱动。AP 仍然保持黑盒，OW1 可以暂不动。
