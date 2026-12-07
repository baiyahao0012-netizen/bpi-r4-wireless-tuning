# 仓库既有资产清单（2026-12-01 复核）

来源：`D:\Desktop\AI 辅助对话`（GitHub: `baiyahao0012-netizen/bpi-r4-wireless-tuning`）

这份清单只记录**已经做过、可复用**的东西，避免在新拓扑上重复造轮子。

---

## 1. 内核补丁（已编译、已在 BPI-R4 上验证）

| 补丁 | 作用 | 状态 | 文件 |
|---|---|---|---|
| `354-wifi-mac80211-add-dscp-latency-tracepoint.patch` | 新增 `mac80211:wifi_dscp` tracepoint：ENQ / DEQ / ACK / RX 四阶段，带 `acked`、`retry`、队列/空口/e2e 时延 | **已合并进内核并实机验证**（OW3 当前就在跑） | `_work_merge/other_src/354-...patch` |
| `355-wifi-mt76-mt7996-report-tx-retries.patch` | mt7996 用 `MT_TXS5_F0_TX_COUNT` 上报真实发送次数，mac80211 才能算出逐帧重传数 | **已编入**（`mt7996/mac.c`） | `_work_merge/other_src/355-...patch` |
| `360-wdrr-private-scheduler.patch` | mac80211 fq 层 per-AC 加权（`fq_weight`） | **已编入，但实测无效**：fq 是 per-txq，AC 是 txq 属性，跨 AC 权重不生效 | `_work_merge/360-...patch` |
| `apply_mcs_patch.py` / `force_mcs` | debugfs 强制锁定 MCS，绕过 mt7996 固件 RC | 已实现；**station 模式有 MCU timeout 已知问题** | `_work_timeline/`、`_work_final/modules/` |
| `edca_set` | 运行时调 EDCA 参数（AC0–AC3） | 已在板端 | `/root/edca_set`（OW3 有） |
| A+ `sta_weight` | per-STA 空口权重 | 已编入 | `_work_final/modules/aplus/` |

### 当前三台路由器的内核状态

| 节点 | mac80211.ko md5 | `wifi_dscp` | WDRR | 说明 |
|---|---|---|---|---|
| OW3 | `e86e188e429e4facf0fc6ca53bd2ac41` | ✅ 有（ID 1042） | ✅ 1,1,1,1 | 就是合并内核，**可直接用** |
| OW1 | `d562be21358f4332600cae4164ee1bdd` | ❌ 无 | ❌ 无 | 官方 24.10.0 原版 |
| OW2 | 官方原版 | ❌ 无 | ❌ 无 | AP，保持不动 |

> 实测：在 OW3 打开 `events/mac80211/wifi_dscp/enable`，从 Orin 发 DSCP=0x88 的 UDP，抓到了：
> `dir=1 stage=3 dscp=0x88 len=60 ... acked=0 retry=0`（RX）
> `dir=0 stage=2 dscp=0x00 len=79 ... acked=0 retry=0`（ACK）
> tracepoint 真实可用，不是纸面方案。

---

## 2. 应用层 RTC over MAC demo（单 AP 已跑通）

目录：`_work_final/rtc_over_mac/tools/`

| 文件 | 作用 | 已验证结果 |
|---|---|---|
| `video_proto.py` | 帧格式：视频 `0x88B5`、问答 `0x88B6`、背景 `0x88B7`、ACK `0x88B8` | 1500 B 分片可用（2296 B 报 EMSGSIZE） |
| `reliable.py` | 存后发、累积 ACK + 32 位位图、深度 64、最多 9 次 | 40% ACK 丢 + 40% 响应丢下 **100/100 送达** |
| `l2_ai_sched.py` | 应用层调度：fifo / quota / ai-first / both + 令牌桶 | ai-first p50 **50.8 ms** vs fifo **1051.6 ms**（cap500，20×） |
| `video_tx.py` / `video_rx_web.py` | 视频发送/接收、重组、网页、Ollama、指标 | 2880 帧、132,999 分片、丢 2 帧；上行 13.3 Mbps |
| `fast_tx.py` | Npcap 快速发包（~300k pps） | 解决 scapy `sendp` ~10 Mbps 上限 |

关键结论（`FEEDBACK_IMPL_20261125.md`）：

- 应用层可靠性已经完整，**唯一缺口是空口丢包只能靠 ACK 超时（≈78 ms）发现**；
- 这个缺口的根因是 mac80211 不向用户态暴露逐 MPDU ACK；
- 354 tracepoint 正好补上这个缺口，但当时没有接到 RTC demo 上。

---

## 3. 调度/AP 侧实验结论（避免重复踩坑）

`AP_TC_FINDINGS_20261124.md`、`SCHEDULER_IMPL_20261125.md`：

| 尝试 | 结果 |
|---|---|
| AP 上 TC/HTB 按 EtherType 分类 | `u32` 匹配不命中；改用 `meta(priority)` 可分类，但 HTB 自身排队使 TTFT 从 6.7 ms 恶化到 11–24 ms |
| 同 AC 内 TID 隔离（prio 0 vs 3） | **无效果**：7.24 vs 7.85 ms；同 AC 共享 AQL/聚合 |
| per-STA AQL 压低 bulk | 仅 ~8% p50 改善，p95 变差；AQL 记账不可靠（Q depth=0） |
| per-STA airtime weight | 无效果 |
| mac80211 WDRR fq 层 per-AC 权重 | 4:1 权重无任何比例变化；fq 层无法跨 AC |
| 应用层 ai-first | **有效**：p50 50.8 ms vs fifo 1051.6 ms；无积压对照下收益消失（10.6 vs 12.0 ms） |

结论：**AP/驱动队列没有可控入口；应用层是唯一稳定、可复现的控制点**。新拓扑继续沿用这个结论。

---

## 4. 视频 + VLM demo（旧拓扑，Ollama）

`VIDEO_VLM_20261125.md`：

- 720p24、1500 B 分片、13.3 Mbps；2 分钟 2880 帧，丢 2 帧（0.07%）；
- 23 问 0 空答；模型 TTFT p50 750 ms，端到端 p50 1.4 s；
- 首问冷启动 ~5.4 s，必须与后续问分开统计；
- 这些问题在新拓扑上会换成 Orin + vLLM，但视频/问答协议、账本、网页可以直接复用。

---

## 5. 可复用性判断（针对新拓扑）

| 资产 | 能否直接用于 OW1/OW3 | 需要的改动 |
|---|---|---|
| `wifi_dscp` tracepoint | OW3 直接可用；OW1 需合并内核 | OW1 要刷合并内核（struct module 0x280→0x480，全部模块重建） |
| 354/355 补丁 | 可复用 | 需把匹配从 IPv4 DSCP 扩展到 `0x88B5/0x88B6/0x88B8`，并带 32-bit tag / drop 标志 |
| `reliable.py` | 可复用 | 增加 MAC 事件输入，替代 78 ms 超时 |
| `l2_ai_sched.py` | 可复用 | 端口/参数适配；结论仍限应用层 |
| `video_proto.py` / `video_tx.py` | 可复用 | 端点从树莓派换到笔记本/Orin |
| WDRR | **不要用** | 架构上无效 |
| AP TC/HTID | **不要用** | 实测恶化，且 AP 不允许改 |
| `force_mcs` | 谨慎 | station 模式 MCU timeout 未解决 |
| `edca_set` | OW3 可用 | 只能调端侧 EDCA，AP 仍固定 |

---

## 6. 一句话

仓库里已经有**逐帧 MAC 反馈的现成内核实现**（`wifi_dscp` + mt7996 retry 上报）和**完整的应用层可靠传输/调度 demo**；缺的不是研究，而是把 tracepoint 的匹配从 IPv4 DSCP 扩到 RTC EtherType，并接到 `reliable.py` 上。AP 侧调度已经被证伪，不需要再碰。
