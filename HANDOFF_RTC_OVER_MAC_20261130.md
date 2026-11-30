# RTC over MAC 项目交接文档

> 版本：2026-11-30 · 交接对象：下一个接手的 Agent / 工程师
> 仓库：https://github.com/baiyahao0012-netizen/bpi-r4-wireless-tuning
> 本文件目标：读完之后能独立理解项目、跑起现有 demo、并继续推进"新场景 RTC 链路打通"。

---

# 第一部分 · 项目全貌

## 1.1 这个项目是什么

把 **RTC over MAC**（AI 文本 / 视频直接跑在二层，不用 IP/UDP/TCP）从 **ns-3 仿真** 做到 **真实硬件原型**：

- 视频用自定义 EtherType `0x88B5` 分片传输；
- AI 问答文本用 `0x88B6`，ACK 用 `0x88B8`；
- 可靠性、调度都在**发送端应用层**实现（因为 AP 的 MAC 队列不可编程）；
- 服务端跑 VLM（Ollama `qwen3-vl:2b`，空答兜底 `4b`），流式回传答案；
- 网页端做实时演示与指标观测（视频、FPS、STA-TTFT、问答流、调度对比）。

**当前目标（2026-11-30 起）**：打通**新场景的 RTC 链路**——
三台 OpenWrt 链式组网（OW1 算力侧 ↔ OW2 透明桥 ↔ OW3 终端侧），
Jetson Orin 接 OW1，笔记本接 OW3，两端 STA 无线、中间 AP 不改。

## 1.2 当前工作（已完成 / 进行中）

### 已完成的实物 demo（单 AP 验证环境）

拓扑：树莓派（STA，`wlan0`）→ BPI-R4（OpenWrt，二层桥）→ 有线 → 笔记本（服务端）。

- **视频**：2880 帧 720p24，切成 1500 B 分片，`0x88B5` 发送；笔记本重组显示；实测丢 2 帧。
- **问答**：23 个问题（t=5…115 s），问题绑定 `frame_idx`，在该帧前后发出；23 问 0 空答。
- **模型**：Ollama 流式，首 token 立即回传；2b 空答时自动换 4b。
- **可靠性**：`ReliableBuffer`（存后发、累积 ACK + 32 位位图、最多 9 次、深度 64、逐块账本）；30% 丢包下首答 6/6，补救率 98.2%。
- **调度**：`l2_ai_sched.Scheduler`，四种模式（fifo / quota / ai-first / both）+ 合成背景流（`0x88B7`）+ 排水令牌桶。
  - 实测（背景 40 Mbps、排水 10 Mbps、容量 500、45 s/模式）：
    **fifo 558.5 ms / quota 552.6 / ai-first 10.8 / both 19.8 ms**（传输时延 p50）。
- **指标**：STA-TTFT（Pi 侧 `t3−t0`）、传输时延（`STA-TTFT − model TTFT`）、FPS、确认/重传/补救、`ai_jump`/`evicted`。
- **网页**：`http://127.0.0.1:8080/`，视频 + 曲线 + 问答流 + 调度控件 + 4×45s 对比矩阵。

### 进行中

- 三台 OpenWrt（1 WAN + 3 LAN）新拓扑的接线、角色分配、SSH 自动化；
- 目标：在新拓扑上复现同一套 demo（Orin 算力侧、笔记本终端侧）。

## 1.3 历史工作（时间线）

| 阶段 | 内容 | 结论/产物 |
|---|---|---|
| 早期 | GStreamer/RTP/UDP 视频链路 + ns-3 仿真 | 发现 TCP/IP 栈与 MAC 队列耦合，仿真里做了 Quota/AiFirst 两个 MAC 队列调度器 |
| 中期 | 放弃 RTP，改自定义二层 EtherType 直发 | `video_proto.py`、`video_tx.py`、`video_rx_web.py` |
| 反馈 | 仿真用 PHY trace（`AckedMpdu` 等）；实物改为显式 ACK | `reliable.py`、`0x88B8` 累积 ACK |
| 调度 | 仿真在 MAC 队列；实物搬到发送端应用层 | `l2_ai_sched.py`，四种模式 |
| AP 尝试 | AP 上 TC/HTB 分类与配额 | **失败**：`u32` 按 EtherType 不生效；HTB 使 TTFT 6.7→11–24 ms（恶化） |
| 现在 | 单 AP demo 验证完成；规划三台 OpenWrt 新拓扑 | 本文件 |

> 仿真报告（3.2）与实现报告（3.3）提纲见 `_work_final/rtc_over_mac/` 下文档；3.2 是"设计+仿真证据"，3.3 是"实现+现场验证+缺陷台账+运维手册"。

## 1.4 仓库结构（重点目录）

```
bpi-r4-wireless-tuning/
├─ HANDOFF_RTC_OVER_MAC_20261130.md   ← 本文件
├─ _work_final/rtc_over_mac/          ← 主项目目录
│  ├─ tools/                          ← 全部可运行代码
│  │  ├─ video_rx_web.py              ← 笔记本：接收/重组/网页/Ollama/重传/调度（核心）
│  │  ├─ video_tx.py                  ← 树莓派：视频分片发送 + 问题 + ACK
│  │  ├─ video_proto.py               ← 帧格式：video/question/answer/ack/metric
│  │  ├─ reliable.py                  ← 可靠传输：存后发/ACK/重传/账本
│  │  ├─ l2_ai_sched.py               ← 调度器：quota/ai-first/both
│  │  ├─ fast_tx.py / pcap_rx.py      ← Npcap 发包/收包（Windows）
│  │  └─ 其它实验/诊断脚本
│  ├─ VIDEO_VLM_20261125.md           ← 视频+VLM 实现细节
│  ├─ FEEDBACK_IMPL_20261125.md       ← 反馈机制实现
│  ├─ SCHEDULER_IMPL_20261125.md      ← 调度器实现
│  ├─ AP_TC_FINDINGS_20261124.md      ← AP 上 TC 失败记录（重要）
│  ├─ LEDGER_AUDIT_20261125.md        ← 账本核对
│  ├─ ALIGNED_RUN_20261125.md         ← 对齐实验
│  ├─ evidence/                       ← 证据（pcap、账本、审计输出）
│  └─ demo/                           ← 演示相关
├─ RTC-VLM-DEMO-SUMMARY/              ← 交付摘要（总览/指标/复现/限制/清单）
├─ 视觉问答测试素材/                   ← 视频、抽帧、questions.csv、QUESTIONS.md
└─ 其它历史目录（_work_*、_sdk 等）    ← 旧实验，可忽略
```

## 1.5 术语表

| 术语 | 含义 |
|---|---|
| STA-TTFT | 树莓派侧 `t3−t0`：问题发出 → 首个答案字节到达 |
| model TTFT | 笔记本侧 `t2−t1`：问题到达 → 模型首 token |
| 传输时延 | `STA-TTFT − model TTFT`，剔除模型时间后的传输/排队时延 |
| quota | 入队按份额驱逐/拒绝（保护准入） |
| ai-first | 出队 AI 优先、类内 FCFS |
| ai_jump | AI 帧实际越过更早入队 bulk 的次数 |
| 4addr/WDS | 802.11 四地址模式，Wi-Fi 透明桥接必需 |

---

# 第二部分 · 网络、环境与凭据（敏感）

> ⚠️ 以下为内网实验环境凭据，仅用于本项目交接。

## 2.1 当前验证拓扑（已验证可用）

```
树莓派 (STA, wlan0 192.168.240.126)
   │  Wi-Fi 5G  BPI-R4-5G（开放，无密码）
   ▼
BPI-R4 AP (OpenWrt, br-lan 192.168.240.1)
   │  有线
   ▼
笔记本 (以太网 192.168.240.2)  ← 服务端：Ollama + 网页 + 调度
```

## 2.2 目标拓扑（待打通）

```
Jetson Orin ──有线── OW1 ──无线(5G)── OW2 ──无线(2.4G)── OW3 ──有线── 笔记本(STA/终端)
  算力平台            AP/STA 桥(STA+AP)          STA
```

- 每台 OpenWrt：**1 WAN + 3 LAN**；WAN 不接，LAN1 接本地设备；
- 管理地址建议：OW1 `192.168.240.11`、OW2 `.12`、OW3 `.13`、笔记本 `.10`、Orin `.20`；
- OW2 必须开 **4addr/WDS**，否则源 MAC 被改写、透明桥接不成立；
- 两跳用不同频段（5G + 2.4G），避免同 radio STA+AP 半双工。

## 2.3 凭据与访问

| 设备 | 地址 | 账号/密码 | 备注 |
|---|---|---|---|
| 树莓派 | `192.168.240.153`（eth0）/ `192.168.240.126`（wlan0） | 用户 `bai` / 密码 `12345678` | 已配 SSH key：`C:/Users/15732/.ssh/id_ed25519_pi_rtc` |
| BPI-R4 AP | `192.168.240.1` | `root` / `12345678` | 可从树莓派 `ssh root@192.168.240.1` |
| AP Wi-Fi 5G | SSID `BPI-R4-5G` | **开放（无密码）** | 2026-11-27 改 |
| AP Wi-Fi 2.4G | SSID `BPI-R4` | `12345678` | 未改 |
| 笔记本 | `192.168.240.2` | Windows 用户 `15732` | 本机 |
| GitHub | `github.com/baiyahao0012-netizen/bpi-r4-wireless-tuning` | SSH key 已配置 | `git push origin main` |

树莓派上资源目录：`/home/bai/rtc-vlm/`（`video_tx.py`、`video_proto.py`、`questions.csv`、`vframes/` 2880 帧）。
> 以前放 `/tmp`，重启会丢；**已迁到 `/home/bai/rtc-vlm/`，不要再放 `/tmp`**。

## 2.4 常用命令

```bash
# 笔记本：启动接收端（仓库 tools 目录）
python video_rx_web.py --seconds 7200 --tx-seconds 122 --port 8080

# 树莓派：手动跑发送端（正常由网页 /start 拉起）
cd /home/bai/rtc-vlm && sudo python3 video_tx.py --loop 1 --seconds 122 --preload \
  --frames /home/bai/rtc-vlm/vframes --questions /home/bai/rtc-vlm/questions.csv --out /tmp/run.json

# 网页
http://127.0.0.1:8080/          # 主页面
```

---

# 第三部分 · 代码说明（文件级）

## 3.1 协议格式

| EtherType | 用途 | 关键字段 |
|---|---|---|
| `0x88B5` | 视频分片 | `frame_idx u32 / pts_us u64 / frag u16 / total u16 / plen u16` + JPEG |
| `0x88B6` | 问答 | 问题 `Q01`：qid/frame_idx/pts/t0/text；答案 `A01`：qid/seq/flags/text |
| `0x88B7` | 合成背景流 | 1400 B 全 0，仅用于制造队列竞争 |
| `0x88B8` | ACK | `K01`：qid + cum_seq + 32 位 bitmap |

- 无 IP/UDP/TCP；Pi 用 `AF_PACKET`，笔记本用 Npcap `pcap_sendpacket`；
- 帧长 1500 B（2296 B 会 `EMSGSIZE`）。

## 3.2 关键文件职责

| 文件 | 职责 | 注意 |
|---|---|---|
| `tools/video_rx_web.py` | 接收/重组/网页/SSE/Ollama/重传/调度/矩阵 | 核心，改动前先跑 `py_compile` + 页面 `node --check` |
| `tools/video_tx.py` | Pi 发送视频/问题/ACK/指标 | 依赖 `video_proto.py`；路径用 `/home/bai/rtc-vlm` |
| `tools/video_proto.py` | 帧构造/解析 | 改头格式要两端同步 |
| `tools/reliable.py` | 重传缓冲 | 账本字段见 `LEDGER_AUDIT` |
| `tools/l2_ai_sched.py` | 调度器 | 容量 500、`min_per_flow=20` |
| `tools/fast_tx.py` / `pcap_rx.py` | Npcap 封装 | Windows 需要 Npcap |

## 3.3 关键流程

1. Pi 按 24 fps 发 `0x88B5` 分片；笔记本按 `frame_idx` 重组显示。
2. 到问题时刻，Pi 先发 `0x88B6` 问题（带 `frame_idx`），再发该帧分片。
3. 笔记本收到问题 → 取同一 `frame_idx` 帧 → Ollama 流式 → 答案块进 `ReliableBuffer` → `Scheduler`（flow 0）→ 排水 → `0x88B6` 答案帧。
4. Pi 收到答案回 `0x88B8` ACK（累积+位图，3 份）；首字节记 `t3`，回 `M01` 指标（连发 5 份）。
5. 网页用 SSE 收 `stats/final/sta/matrix` 事件出图。

---

# 第四部分 · 运行与复现

## 4.1 依赖

- 笔记本：Python 3、Npcap、Ollama（`qwen3-vl:2b`、`qwen3-vl:4b`）、ffmpeg（抽帧）；
- 树莓派：Python 3、`/home/bai/rtc-vlm/vframes`（2880 帧）、`questions.csv`；
- AP：OpenWrt 默认即可（纯桥，无 TC）。

## 4.2 复现步骤

1. 确认 Pi `wlan0` 在线（`192.168.240.126`）、AP `br-lan` 正常；
2. 笔记本 `tools/` 下启动 `video_rx_web.py`；
3. 打开 `http://127.0.0.1:8080/`，点"开始测试"；
4. 基线：背景流 0；调度演示：背景流 40、排水 10 → 应用 → "对比跑 4×45s"；
5. 看指标：STA-TTFT、传输时延、`ai_jump`/`evicted`。

## 4.3 常见故障

| 现象 | 原因 | 处理 |
|---|---|---|
| 网页打不开 | 接收端没起/端口占用 | 重启 `video_rx_web.py`，检查 8080 |
| 点开始无反应 | 页面 JS 语法错误或旧进程 | `node --check` 抽取的 JS；杀旧进程 |
| 无帧 | Pi 发送端没起/`/tmp` 被清/wlan0 掉 | 用 `/home/bai/rtc-vlm`；重启 Pi |
| 无答案 | 模型未加载/空答 | 看日志 `WARMUP`/`EMPTY`，4b 兜底 |
| `wlan0` 消失 | MT7921AU 驱动/USB 卡死 | 重启 Pi（已知问题） |

---

# 第五部分 · 已得结果（可直接引用）

| 项目 | 结果 |
|---|---|
| 视频 | 2880 帧、丢 2 帧、FPS 24 |
| 问答 | 23 问、0 空答 |
| STA-TTFT | ≈1.4–1.7 s（模型主导） |
| 传输时延（空载） | 10–23 ms |
| 调度矩阵（传输时延 p50） | fifo **558.5** / quota 552.6 / ai-first **10.8** / both 19.8 ms |
| 30% 丢包 | 首答 6/6；补救率 98.2% |
| L2 证据 | 8 s 抓包 6,628 帧，`0x88B5` 6,539、`0x88B6` 26，IP/TCP/UDP/ARP = 0 |

证据位置：`_work_final/rtc_over_mac/evidence/l2_proof_20261126/proof.pcap`、`RTC-VLM-DEMO-SUMMARY/`。

---

# 第六部分 · 已知问题与限制

1. **AP 的 MAC 队列不可编程**：TC 试过失败（分类不生效、HTB 恶化时延）；调度只能在发送端应用层。
2. **顺序不保证延续到空口**：AP 还有 A-MPDU/EDCA。
3. **排水速率未按实测容量校准**（现在人为 10 Mbps）。
4. **单 STA 验证**：多 STA/多流未做；8090 平台的 iperf3 流量不经过我们的队列。
5. **深队列 RTO 400 ms 偏小**（补救率 85–91%）；1.2 s 修复被回退，可按需加回。
6. **MJPEG 非真实 RTC 编码**：真实场景是 H.264 类（1–3 Mbps）。
7. **Pi Wi-Fi 驱动稳定性**：MT7921AU 偶发 `wlan0` 消失，需重启。
8. **三台 OpenWrt 尚未打通**：4addr/WDS、角色分配、fleet 脚本待做。

---

# 第七部分 · 下一步（给下一个 Agent 的行动清单）

## P0：打通新场景 RTC 链路

1. 确认三台 OpenWrt 的型号/端口/无线能力；
2. 按 `2.2` 配 IP、SSH key、fleet 脚本；
3. OW1：LAN→Orin，5G AP；OW2：5G STA + 2.4G AP（开 4addr/WDS）；OW3：2.4G STA + LAN→笔记本；
4. 验证：三台互 ping、笔记本 SSH 直达三台、PCAP 看到 `0x88B5/0x88B6` 跨两跳；
5. 把现有 `video_rx_web.py`/`video_tx.py` 指到新地址，跑通 23 问。

## P1：把调度放到更接近瓶颈的位置

- 方案 A：AP 应用层转发（队列搬到 AP，少一跳有线）；
- 方案 B：改 mac80211/mt76 txq（真正 MAC 调度，需重编内核，风险高）。

## P2：指标与报告

- 每模式 3 轮、60 s+，取中位；
- 排水按实测容量校准；
- 补 3.3 报告的缺陷台账与操作手册。

---

# 第八部分 · 交接检查清单

- [ ] 能打开 `http://127.0.0.1:8080/` 并点开始
- [ ] Pi `wlan0` 在线、`/home/bai/rtc-vlm` 资源完整
- [ ] 能 SSH 到 Pi 和 AP
- [ ] 能复现一次 23 问、0 空答
- [ ] 能跑一次四模式矩阵
- [ ] 读过 `AP_TC_FINDINGS_20261124.md`（知道为什么不能在 AP 上做 TC）
- [ ] 知道目标拓扑与 4addr/WDS 要求
