# 反馈机制账本独立校验（2026-11-25）

校验器：`tools/verify_ledger.py`（本次新增，只读证据，不信任 `RESULT` 摘要）
输入：`evidence/feedback_evidence_20261125/*_srv.jsonl + *_cli.jsonl + *_srv.json`
原始输出：`evidence/ledger_audit_20261125.txt`

分三级：`FAIL` 构造上不可能（状态机/记账/配对错）；`WARN` 可解释（竞态、单向丢包、循环粒度）；`NOTE` 字段语义/命名。

## 1. 逐轮结论

| run | mids / 送达 | 尝试次数分布 | 结论 |
|---|---|---|---|
| E1usb | 80 / 80 | 1:80 | 无硬失败（新链路基线） |
| E1 | 100 / 100 | 1:100 | 无硬失败 |
| E2 | 40 / 40 | 1:37, 2:3 | 无硬失败；`tx_attempts_total` 少计 1 |
| E3 | 40 / 40 | 1:35,2:3,3:1,5:1 | 无硬失败；`tx_attempts_total` 少计 4 |
| E4 | 40 / 39 | 至 8 次 | 无硬失败；1 条 client 收到但 server `final=inflight` |
| E4c | 50 / 49 | 1:46, 2:3, **9:1** | **FAIL：9 次后 `final=inflight`，应为 `abandoned`** |
| E5 | 40 / 40 | 1:37, 2:3 | 无硬失败（去重成立） |
| E6 | 40 / 40 | 至 8 次 | WARN：client 收到、server 未关终态 |
| E8b | 40 / 40 | 1:39, 2:1 | 无硬失败（请求方向修复成立） |
| E9 | 40 / — | 1:39, **2:1** | **FAIL：`E9_cli.jsonl` 与 `E9_srv.jsonl` 不是同一次运行**（client 为 `mid=100000..100059`、每条 14 次尝试、0 送达） |
| E10b | 50 / **25** | **0:24**, 1:24, 2:1, 8:1 | **FAIL：24 条 `final=rejected` 且从未发送** |
| E1buf | 5 / 60 | 1:5 | 无硬失败（淘汰只吃已完成记录） |
| E0/E1c/E1b/E0c | — | 编码跳号 `[1,3]`、`[1,2,3,5,7,8,9]` | 均为 `c0f1889` 之前的旧账本，不应留在最终证据目录 |
| E10 | 0 | — | 空文件（0 B），claim 来自 E10b |

## 2. 四个必须修的点（均已定位到行）

1. **入队拒绝是终态**：`l2_ai_server.py:99` 置 `state="rejected"`，而 `"rejected"` 在全文件只出现这一次，`retx_loop` 只捞 `inflight` → 被拒绝的记录永不重传。仿真里 `HasToDropBeforeEnqueue` 返回 `mpdu` 会触发 `DropBeforeEnqueue` trace → `OnTextQueueDiscDropped` → `ScheduleNow` 立即补发，**这条恢复路径硬件侧没有**。E10b 的 24/50 即此。
2. **终态缺 `abandoned`**：`E4c` 第 9 次尝试后仍写 `inflight`；同族问题在 E6 `mid 500000`、E4 `mid 500039` 表现为"client 已收到、server 永不关闭"。
3. **`final=done` 无 ACK 支撑**：`E10b` `mid 500007` 唯一一次尝试 `ack:timeout`，`final` 却是 `done`。终态必须只由 `ack:recv` 驱动。
4. **E9 客户端账本是另一次运行**：两份账本 mid 空间完全不相交，`join_ledger.py` 在此必然失败；"E9 送达 40/40"目前只有服务端 ACK 计数支撑，无客户端证据。

## 3. 四个度量缺陷

- `tx_attempts_total` 统计的是 `sendp()` 调用数，注入的 send 不计（E2 42 vs 43、E3 45 vs 49、E4 86 vs 94）。用它与 `sent+lost` 做恒等式会错，应改名 `sendp_calls` 或改为计入全部尝试。
- `done` 是"响应 ACK 条数"不是消息数（E4 `done=79` vs 40 条消息）。
- `unique_requests` 从缓冲区尺寸取得，淘汰后失真：E1buf 报 5，实际 60 个 mid（`constructed=60` 才对）。
- ACK 往返全部落在 ~15.6 ms 的整数倍（15/16/31/47/62/78/94）。所以 E9 的"事件档 0 ms"是**同一拍**，账本分辨率 15.6 ms，不是 µs 级；报告里不能写成"0 µs"。

## 4. 调度器方案的意见（对照 `l2_ai_sched.py` 与仿真源码逐行核过）

**定位与配额公式是对的**：`ComputeFairShareBytes` = `max(MinPerFlow×1484, 容量包数×1484/活跃流数)`；受害者取"超额最多"流的队首；到达流自身 ≥ 份额则拒绝 —— `l2_ai_sched.py:55-77`、`:_pick_victim` 与之逐条一致。

**三处判据会被击穿：**

1. `ai_overtakes` 定义（"AI 被服务时队列中 bulk 数"）会**恒真**：40M bulk 时队列里几乎总有 bulk，与"越过"无关。必须限定为 `#bulk(enq_ns < ai.enq_ns)` 仍在队列，否则 S3 的核心断言退化成"队列非空"。
2. `--capacity 500` + `rate 10 Mbps` = 500×1484 B ÷ 1.25 MB/s ≈ **593 ms** 排队深度。真机上 AQL 把 BE 在途额度限在 12 ms（≈15 个包），500 包深队列不可能存在，S3 的 8× 不可移植。必须在 `capacity≈15` 另跑一组（S3'），否则报告里的改善只能读作"深队列效应"。
3. S6 用 `--no-pacing` 当"瓶颈不在队列"的对照无效：无 pacing 时 `tokens=1e18`，队列被瞬间排空、根本不满，收益消失只证明"无队列则无排序"。正确对照是 **rate ≥ 链路容量（250 Mbps）**。

**现有实现会污染 S2/S5 的三个点：**

- `dropped` 一个 Counter 同时记 evict 与 reject（`:65`/`:70`）→ S2"受害者是超标最多流"、S5"该流 rejected>0"都无法核对。需拆 `evicted_by_flow` / `rejected_by_flow` 并记字节。
- `tx_loop` 令牌不足时 `sched._plain(item)`（`:240-242`）把 item 塞回**队尾**：同流内 FCFS 反转、下一轮立刻再被 pop（外层不 sleep）形成忙等，且绕过 `enqueue` 不计准入。应改 `appendleft` + 令牌不足时 sleep。
- bulk 生成若按 40M offered 打进 10 Mbps 队列，reject 率会很高；在 quota 模式下 reject 即消息消失（见第 2 节第 1 条），S2 的 `rejected>0` 将无法区分"准入拒绝"与"生成器过速"。

**方案漏掉的第 0 步**：先在有线（E0 拓扑）跑 S1–S4。工具底噪 p50 13 ms 与 ai-first 的收益（10 ms 量级）同阶，直接在 Wi-Fi 上跑会被淹没。

## 5. 未覆盖

- 未跑新的硬件实验（本轮只做账本重算与源码比对）；E0/E1c 等旧账本的编码跳号无法判断是运行期还是落盘期，只能确认它们早于 `c0f1889`。
- `capacity≈15` 的 S3' 尚未设计具体 bulk 速率，需要按 `15×1484 B ÷ rate` 反算。
