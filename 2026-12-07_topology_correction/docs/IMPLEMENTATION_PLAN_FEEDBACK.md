# 反馈机制落地方案（可实现部分）

**范围**：只实现三部分中可行的部分：

1. 终端侧（请求方向）逐帧 MAC 反馈 —— 完整实现；
2. 仿真三态状态机 + 事件驱动重传 + 有界缓冲/去重 —— 完整实现；
3. 回答方向发送端反馈 —— 部分实现（OW1 5G ACK 可见，AP 2.4G ACK 不可见，用 OW3 RX + E2E ACK 替代）。

AP（OW2）保持不动；OW1/OW3 可改；实验流量只走
`Orin—OW1—5G—OW2—2.4G—OW3—笔记本`。

---

## 1. 总体架构

```
笔记本 app/状态机
   │  ▲ UDP 事件（本端）
   ▼  │
  OW3 agent ── tracepoint: 2.4G TX(ENQ/DEQ/ACK) + RX
   │
   │ 0x88B5/0x88B6 数据
   ▼
  OW2（不动，黑盒）
   ▲
   │ 0x88B5/0x88B6 数据
  OW1 agent ── tracepoint: 5G TX(ENQ/DEQ/ACK) + RX
   │  ▲ UDP 事件（本端）
   ▼  │
Orin app/状态机（vLLM 网关，127.0.0.1）
```

- **agent 只做观测和转发**，不做协议决策；
- 状态机在端点（笔记本/Orin），与仿真语义一致；
- 跨端信息（OW1 的 RX 报告给笔记本、OW3 的 RX 报告给 Orin）用 `0x88B7` 小帧走 RTC 链路，不走 192.168.3.x。

---

## 2. 协议头与 tag

统一 RTCP 头（所有 0x88B5/0x88B6/0x88B8 帧）：

```
偏移  字段
0     Ethernet dst(6) src(6) ethertype(2)
14    magic "RTCP"(4)
18    ver(1)
19    type(1)       0x01 video, 0x02 question, 0x03 answer, 0x04 ack, 0x05 ctrl
20    tag(4)        ← 内核 tracepoint 解析这个 32-bit tag
24    t_send_ns(8)
32    flow(1)       0=video, 1=QA, 2=background
33    flags(1)
34    body...
```

- `tag` 每帧/每分片唯一：
  - 视频：`(frame_idx << 16) | frag_idx`（frame_idx、frag_idx < 65536）；
  - 问答：全局递增计数器；
  - ACK：自己的 tag。
- 内核只需要读偏移 20 的 4 字节，不需要理解 body。

---

## 3. 内核侧

### 3.1 OW3（已有合并内核，只重编 mac80211.ko）

在现有 354 `wifi_dscp` 基础上改：

| 文件 | 改动 |
|---|---|
| `net/mac80211/ieee80211_i.h` | `ieee80211_wifi_dscp_match/eth/80211` 增加 `0x88B5/0x88B6/0x88B7/0x88B8`；解析偏移 20 的 tag |
| `net/mac80211/trace.h` | `wifi_dscp` 增加 `u32 tag`、`u8 dropped`、`u64 ts_real` |
| `net/mac80211/tx.c` | ENQ/DEQ 带 tag；保持 `IEEE80211_TX_CTL_REQ_TX_STATUS` |
| `net/mac80211/status.c` | ACK 阶段传 `dropped`、`retry`、`tag=0`（加密后无法解析） |
| `net/mac80211/rx.c` | RX 阶段解析 tag |

说明：

- ACK 阶段 payload 已加密，tag 只能由用户态用 `skb` 指针和 ENQ 事件关联；
- `ts_real` 用 `ktime_get_real_ns()`，用于跨节点 AP 排队时延；`ts` 保留单调时钟算本地队列/空口时延；
- A-MPDU 逐 MPDU 有事件；A-MSDU 可能合并，需要单独验证/关闭。

构建：

```bash
# SDK 内，参考 _work_merge/rebuild_mac80211.sh
make package/kernel/mac80211/clean
make package/kernel/mac80211/compile V=s -j24
# 产物：.../mac80211-regular/backports-6.12.6/.pkgdir/kmod-mac80211/.../mac80211.ko
```

部署：

1. 备份现有 `mac80211.ko`（md5 `e86e188e...`）；
2. 替换 `/lib/modules/6.6.73/mac80211.ko`；
3. 重启 OW3（或按仓库脚本 down 接口、rmmod/insmod）；
4. 验证 `events/mac80211/wifi_dscp/format` 出现 `tag`/`dropped`/`ts_real`。

### 3.2 OW1（官方内核，需要移植合并内核）

- OW1/OW3 同型号（`bananapi,bpi-r4-poe`）、同版本（24.10.0 r28427 / 6.6.73），可移植；
- 两种方式：
  - **A. 克隆 OW3**：备份 OW1 的 kernel/overlay/config，克隆 OW3 的合并内核 + `/lib/modules/6.6.73`，再恢复 OW1 的角色配置（br-lan `.11`、5G AP、lan3 接 Orin）；
  - **B. 重新构建**：按 `MERGE_RESULT_20261102.md` 的配置构建 sysupgrade 镜像，刷 OW1，再应用角色配置。
- 风险：`struct module` 0x280→0x480，**所有模块必须匹配**；FIT/overlay 布局要对；先备份，保留回滚。
- 如果暂时不移植 OW1：请求方向仍完整（OW3 足够）；回答方向退化为 E2E ACK，5G ACK 缺失。

---

## 4. Agent 设计

### 4.1 输入

`/sys/kernel/debug/tracing/trace_pipe`，事件格式：

```text
wifi_dscp: dir=0 stage=0 dscp=0x88 len=1232 skb=... ts=... acked=0 retry=0 tag=12345 dropped=0 ts_real=...
wifi_dscp: dir=0 stage=2 dscp=0x00 len=1232 skb=... ts=... acked=1 retry=2 tag=0 dropped=0 ts_real=...
```

### 4.2 处理

- 过滤 `dscp` 对应的 RTC 类（0x88/0xA0/0xB8）；
- ENQ：记录 `skb → {tag, flow, t_enq}`（TTL 200 ms）；
- ACK：按 `skb` 查 tag；查不到则丢弃并计数（`orphan_ack`）；
- RX：直接带 tag；
- 输出事件（UDP，二进制）：

```c
struct rtc_fb_evt {
    uint32 magic;      // 'RTCF'
    uint16 ver;
    uint16 len;
    uint64 t_mono_ns;
    uint64 t_real_ns;
    uint32 tag;
    uint32 ifindex;
    uint16 frame_len;
    uint8  dir;        // 0 TX, 1 RX
    uint8  stage;      // 0 ENQ, 1 DEQ, 2 ACK, 3 RX
    uint8  acked;
    uint8  dropped;
    uint8  retry;
    uint8  tid;
    uint16 rate;
};
```

- 本端 UDP：OW3 → `192.168.240.10:9999`，OW1 → `192.168.240.20:9999`；
- 跨端报告：`0x88B7` 帧，`base_tag + 64-bit bitmap`，每 5–10 ms 或缺口触发；
- 事件丢失兜底：端点仍保留应用 ACK 和超时。

### 4.3 部署

- 静态 C agent（OpenWrt 无 python3），交叉编译；
- procd 服务或 `/etc/rc.local` 启动；
- 配置文件：接口、端点 IP/MAC、报告间隔、过滤类型。

---

## 5. 状态机

在现有 `reliable.py` 上扩展，保持有界缓冲/位图/去重：

```
queued → inflight → mac_acked → e2e_done
              │          │
              │          └─ (e2e 超时) → 重传
              ├─ acked=0 / dropped=1 → 立即重传
              └─ 超时 → 重传
超过上限 → abandoned
```

- 记录：`tag, flow, data, attempts, state, mac_acked, e2e_acked, deadline`；
- `mac_acked`：发送端 NIC 的 MAC ACK（OW3 上行 / OW1 下行 5G）；
- `e2e_acked`：远端 RX 报告或应用 ACK；
- 只有 `e2e_done` 才从缓冲删除；`mac_acked` 只停止快速重传；
- 重传上限沿用 8/9；缓冲深度 64；
- 去重：请求 ID 只推理一次；重复请求未完成时重发响应；
- 视频分片按 `frame_idx/frag_idx` 聚合，整帧完成才算完成；过期帧丢弃。

---

## 6. 请求方向（笔记本 → Orin）

```
笔记本发送 0x88B5/0x88B6（带 tag）
  → OW3 tracepoint: ENQ/DEQ/ACK
  → agent UDP → 笔记本状态机
  → acked=1：mac_acked；acked=0/dropped=1：立即重传
OW1 tracepoint: RX
  → agent 0x88B7 RX 报告 → 笔记本
  → 确认到达 Orin 侧；缺口触发重传
Orin 收到请求；去重；VLM；回答
```

- 78 ms 超时只在事件丢失时兜底；
- 目标：问题/视频分片的丢包恢复 ≤1 个 RTT，而不是 78 ms。

---

## 7. 回答方向（Orin → 笔记本，部分实现）

```
Orin 发送回答 chunk（带 tag）
  → OW1 tracepoint: ENQ/DEQ/ACK（5G）
  → agent UDP → Orin 状态机
  → acked=0/dropped=1：立即重传（5G 段）
OW3 tracepoint: RX（2.4G）
  → agent 0x88B7 RX 报告 → Orin
  → 确认最后一跳到达；缺口触发重传
笔记本发送 0x88B8 E2E ACK
  → Orin 状态机 e2e_done
```

- AP 的 2.4G TX ACK 不可见：用 OW3 RX 报告代替；
- AP 重传：OW3 看到重复 tag，计数；
- AP 丢包：OW1 ACK 成功 + OW3 RX 缺失 → 重传；
- 恢复延迟约 1 个 RTT，不是 AP 内部立即补发；
- 这是"部分实现"的边界，报告里要写清楚。

---

## 8. AP 黑盒指标

| 指标 | 计算 |
|---|---|
| 上行 AP 转发时延 | OW1 RX `ts_real` − OW3 ACK `ts_real` |
| 下行 AP 转发时延 | OW3 RX `ts_real` − OW1 ACK `ts_real` |
| AP 重传次数 | 接收端重复 tag 计数 |
| AP 丢包 | 发送端 ACK 成功 + 接收端无 RX |
| 队列趋势 | 时延随时间/负载 |
| 逐帧证据 | tag + 四端时间戳 |

---

## 9. 部署顺序与回滚

1. 备份 OW3 `mac80211.ko`、OW1 内核/overlay/config；
2. OW3 打补丁、重编、替换、重启，验证 tracepoint 字段；
3. OW3 agent 上线，笔记本状态机接事件，先跑请求方向；
4. OW1 移植合并内核（或先跳过），验证 5G tracepoint；
5. OW1 agent 上线，回答方向接事件；
6. 全链路跑视频/问答，做消融。

回滚：

- OW3：恢复 `mac80211.ko.bak`，重启；
- OW1：恢复备份内核/overlay/config；
- agent：停服务、删 `/etc/rc.local` 行；
- guard/NTP 不受影响。

---

## 10. 测试与验收

| 测试 | 通过标准 |
|---|---|
| agent 解析 | 合成 trace 行，tag/acked/dropped/retry 正确 |
| 事件完整性 | 1k/2k pps 下丢失 <0.1% |
| ACK 正确性 | 与 `iw station dump`、`tx_stats` 一致 |
| 重传计数 | 制造丢包，`retry>0`，事件与 pcap 一致 |
| 本地丢弃 | 打满队列，`dropped=1`，状态机立即补发 |
| A-MPDU | 突发 64 帧，逐 MPDU 事件与 BlockAck 一致 |
| A-MSDU | 确认是否合并；合并则关闭或按组 ACK |
| 请求方向 | 40% 丢包下 100/100 送达；恢复 ≤1 RTT |
| 回答方向 | 同样 100/100；AP 丢包可定位；TTFT/ITL 优于 78 ms 超时基线 |
| 路径合规 | 四端 pcap tag 一致；IP 仍被 guard 丢弃 |

---

## 11. 阶段计划

| 阶段 | 内容 | 工期 |
|---|---|---|
| P0 | 备份、构建环境确认、tracepoint 字段设计 | 2–3 天 |
| P1 | OW3 补丁 + 重编 + agent + 事件验证 | 4–5 天 |
| P2 | 请求方向状态机 + 笔记本接入 + 丢包测试 | 5–7 天 |
| P3 | OW1 合并内核 + 回答方向 + OW3 RX 报告 | 5–7 天 |
| P4 | 视频/问答/VLM 集成 + 消融 | 1–2 周 |

---

## 12. 风险与对策

| 风险 | 对策 |
|---|---|
| OW1 内核移植失败 | 先做 OW3 请求方向；OW1 失败则回答方向退化为 E2E |
| A-MSDU 合并帧 | 先验证；能关则关，不能关按组 ACK 并在报告注明 |
| skb→tag 关联丢失 | TTL + orphan 计数；ACK 无 tag 时用应用 ACK 兜底 |
| tracepoint 开销 | 2k pps 以内预期 <5% CPU；更高用 trace_pipe_raw/内核聚合 |
| 时钟漂移 | 已有 NTP；用 `ts_real` 算 AP 时延，定期 preflight |
| guard 影响 agent | agent 只发本端 UDP/0x88B7；preflight 验证 |
| 管理面干扰 | Wi-Fi 保留；记录 idle/active；尽量迁信道 |

---

## 13. 交付物

- `patches/354-rtc-feedback.patch`（EtherType/tag/dropped/ts_real）
- `fleet/rtc_fb_agent.c` + init 脚本
- `tools/rtc_proto.py`（统一头/tag）
- `tools/reliable.py` 扩展（MAC 事件、两级 ACK）
- `tools/l2_feedback_test.py`（注入丢包、验证事件）
- `docs/FEEDBACK_EVENT_SCHEMA.md`
- 四端 pcap/tag 证据脚本

---

## 14. 已落地（2026-12-01）

### 14.1 内核（OW3）

- 在 354 `wifi_dscp` 上扩展：EtherType `0x88B5/0x88B6/0x88B7/0x88B8`、32-bit tag（偏移 20）、`dropped`、`ts_real`。
- 重编 `mac80211.ko` 并部署 OW3：md5 `f452c68ca1085362cf3b8b1dacc8b9f3`（备份 `mac80211.ko.bak.20261201` = `e86e188e...`）。
- tracepoint 格式已含 `tag` / `dropped` / `ts_real`；实测 l2ping：
  `ENQ tag=0 dscp=0x88` → `ACK acked=1 retry=0`（skb 关联）→ `RX tag=0 dscp=0xa0`。
- 复现方式：`make package/kernel/mac80211/prepare` 后运行 `fleet/apply_rtc_feedback.py <backports-root>`，再 `make package/kernel/mac80211/compile`。

### 14.2 Agent

- `fleet/rtc_fb_agent.c`：读 `trace_pipe`，`skb→tag` 关联，UDP 二进制事件（44 B）。
- 已交叉编译为 aarch64 静态二进制，部署 OW3 `/tmp/rtc_fb_agent`。
- 实测：l2ping 5 帧 → 20 条事件（4 阶段×5），tag 0–4，ACK 不 orphan；UDP 到笔记本/Orin 均验证。
- 修复：无法关联的 ACK（SSH/IP 噪声）直接丢弃，不再以 tag=0 注入状态机。

### 14.3 状态机

- `fleet/rtc_state.py`：三态 + 两级 ACK（`mac_acked` / `e2e_done`）、有界缓冲 64、重传上限 8、去重窗口 64。
- 单元测试 `fleet/test_rtc_state.py`：7/7 通过。
- 请求方向实测 `fleet/rtc_live_test.py`：20 帧，**20/20 done，20 mac_acked，20 e2e_done，2 次超时重传（故意跳过 tag 0/10）**。
- 回答方向实测 `fleet/rtc_orin_send.py`：20 帧，**20/20 e2e_done，2 次重传，0 abandoned**；`mac_acked=0`（OW1 5G ACK 未接），靠 OW3 RX 事件确认最后一跳。

### 14.4 尚未完成

- OW1 合并内核（5G 入口 ACK/retry）——回答方向目前是"部分实现"：OW3 RX + 超时/应用 ACK，不是 OW1 5G MAC 反馈。
- `reliable.py` / `video_tx.py` / `video_rx_web.py` 的正式迁移与视频/问答联调。
- A-MSDU 子帧粒度验证。
- 内核补丁文件 361 未生成（构建清理删除了 `.rtc_bak`）；当前以 `apply_rtc_feedback.py` 为可复现脚本。

---

## 15. 应用联调 / A-MSDU / OW1（2026-12-01 晚）

### 15.1 视频 + VLM 端到端

新增文件：

- `fleet/rtc_proto.py`：RTCP 头 + 32-bit tag + 旧 VI/QH/AH/ACKH。
- `fleet/rtc_client_win.py`：笔记本发送视频/提问、接收回答、ACK、OW3 事件驱动提问重传。
- `fleet/rtc_gateway_orin.py`：Orin 重组视频、调 vLLM、流式回答、ReliableBuffer。
- `fleet/rtc_fb_agent.c`：支持 `--dest/--dest2` 和 `--filter1 q|ans`。

实测（4 个问题，720p 素材）：

| qid | TTFT | 回答 |
|---|---|---|
| 1 | 36 ms（首帧未完整，合成兜底） | 没有可用画面 |
| 2 | 871 ms | 兔子 |
| 3 | 365 ms | 白色 |
| 4 | 352 ms | 右边 |

视频 396 个分片、4 帧；vLLM 本地 127.0.0.1；无 IP 旁路。

### 15.2 A-MSDU 验证

`fleet/test_amsdu.py`，200 个 60 B 控制帧：

| 发送方式 | ENQ | DEQ | ACK 状态 | 结论 |
|---|---:|---:|---:|---|
| 背靠背 burst | 200 | 200 | 193 | ~3.5% 帧的逐帧 ACK 被合并 |
| 间隔 1 ms | 200 | 200 | 200 | 逐帧 ENQ/ACK 完整 |

结论：A-MSDU 在突发小包时会合并少量帧；把视频分片间隔调到 1 ms 即可获得完整逐帧反馈。
问题帧的单帧 ACK 不受影响。

### 15.3 OW1 合并内核 + 5G ACK

OW1 已刷合并内核并补齐合并模块，`mac80211.ko` = `f452...`，5G AP 恢复，
OW2 重新连上 `RTC-LINK-5G`（-41 dBm）。

OW1 agent（`--filter1 ans`）的 5G TX ACK 已到达 Orin：

```json
{"event": "mac5g", "qid": 5, "seq": 0, "acked": 1, "retry": 0}
```

回答方向现在是 **OW1 5G ACK + OW3 2.4G RX + 应用 ACK** 三层反馈。
详见 `docs/OW1_MERGED_KERNEL_PORT.md`。

### 15.4 已修复的问题

- **dispatch 误派发**：A-MSDU/类型混合会把视频分片的 EtherType 写成 0x88B6；
  现在 `rtc_proto.parse` 用 **tag 高位**做类型判据：
  视频 `0x00000000`、提问 `0x40000000`、回答 `0x80000000`、ACK `0xC0000000`。
  同时要求 question 的 `qid` 在 1..1024、`tlen <= 512`。
- **首帧不完整**：客户端对当前帧每 2 s 重发一次（preload + refresh），
  视频分片间隔 1 ms，避免 A-MSDU 与提问/ACK 混合。
- **提问重复重传**：`send_timeout` 调到 300 ms；首个回答到达即 `mark_e2e`；
  `rtc_state` 忽略 DONE 记录的迟到 MAC 事件（修复“已完成又被 ACK 复活”）。
- **重复回答累积**：客户端按 `(qid, seq)` 去重，重复 chunk 只补 ACK，不再追加文本。
- Windows 控制台中文乱码仅影响显示；文件/协议是 UTF-8。

### 15.5 8 问验收

8 个问题、8/8 回答，TTFT 全部稳定：

| qid | frame | TTFT | 回答 |
|---|---|---:|---|
| 1 | 5 | 351.8 ms | 蓝色 |
| 2 | 10 | 352.3 ms | 兔子 |
| 3 | 15 | 350.3 ms | 白色 |
| 4 | 20 | 344.8 ms | 右边 |
| 5 | 25 | 344.7 ms | 能看见 |
| 6 | 30 | 360.0 ms | 白色 |
| 7 | 35 | 348.4 ms | 三只 |
| 8 | 40 | 339.2 ms | 草 |

`TTFT p50 = 350.3 ms, max = 360.0 ms`；ITL 约 78–94 ms；
无合成兜底、无重复 FINAL、无 qid=5/10/15/20 幻影。

### 15.6 下一步

1. 进入实验矩阵：视频码率阶梯、背景流、TCP/UDP/L2 baseline、ai-first/quota；
2. 采集 TTFT/ITL/完成率/AP 延迟，写入报告；
3. 需要更细粒度时再做 A-MSDU 关闭/逐帧 pacing 对照。

---

## 16. 摄像头实时场景（2026-12-01）

已实现笔记本摄像头实时采集 + 提问 + 回显：

```text
笔记本摄像头 → 笔记本有线 → OW3 → 2.4G → OW2 → 5G → OW1 → 有线 → Orin
Orin vLLM → 有线 → OW1 → 5G → OW2 → 2.4G → OW3 → 有线 → 笔记本
```

新增 `fleet/rtc_camera_client.py`：

- 内置/外接摄像头，`--camera/--fps/--width/--height`；
- 交互模式：预览窗口 + 控制台输入问题；
- 单次模式：`--question ... --warmup 3`；
- 提问/回答走 `0x88B6`，视频走 `0x88B5`，ACK 走 `0x88B8`；
- 首帧/当前帧每 2 s 重发，分片间隔 1 ms。

单次实测：8 帧、152 分片、TTFT **906.9 ms**，回答“办公室”。

运行步骤见 `docs/CAMERA_DEMO.md`。
