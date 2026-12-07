# 10 AI 交接文档

**最后更新：2026-12-07**

这是给一个完全没有参与过本项目的新 AI 的入口。先读完本文件，再读 [00_project_overview.md](00_project_overview.md)、[01_architecture.md](01_architecture.md)、[09_todo.md](09_todo.md)。

## 1. 项目是什么

RTC/实时视频问答在 Wi-Fi 上的传输研究。终端（笔记本）采集 720p25 视频并提问，经 Wi-Fi 到 Orin 的 Qwen2.5-VL-3B 推理，答案流式返回。对比：

- 传统五层栈：视频 UDP/IP、文本 WebSocket/TCP；
- RTC-over-MAC：视频/文本直接走 802.11 L2 自定义 EtherType（0x88B5/0x88B6）。

仿真在 ns-3 `wifi-mixed-traffic`；真机是 BPI-R4 三节点 + OW4 OBSS + Orin AGX。

## 2. 最终目标

- 在 2.4G 真机上复现仿真的 L2 vs 五层栈对照；
- 复现 100 ms deadline、FrameAck、组 ACK 位图、组 RTX、动态 FEC；
- 通过 OBSS 强度扫描找到 20→16 fps 工作点；
- 明确区分：OW2 不可改、硬件/频段/规模限制、软件未实现；
- 用仿真口径（帧投递率、frame age P95、E2E P95、TTFT/ITL、正确率）报告，而不是只看 ACK fps。

## 3. 当前完成度（2026-12-07）

### 已完成且已验证

- L2 视频/文本/ACK/FrameAck/组位图/组 RTX 真机链路；
- 旧协议 100 题 0.03× 标定：ACK 16.95 fps；
- 固定 10+1 无 OBSS：626/626 帧、0 dropped；
- 0.03× 完整 100 题（固定 10+1）：**100/100 回答、67 格式、53 正确；视频 6,083/12,500=48.7%；TTFT p95 3.65 s；E2E p95 6.08 s**；
- 动态 FEC 自激已真机复现：25 s、13,401 FEC、84/626 帧；
- OW3/OW1 `wifi_dscp` RTC 扩展、OW1 合并内核移植；
- OW1 策略路由、OW3 MCS9、OW3 EDCA 的 30 s 正常点：538/751（17.9 fps）；
- 模型名 404 bug 已修（`qwen2.5-vl-3b-instruct`）。

### 已完成但尚未验证

- OW2 AP 反馈（`--role ow2_ap`、`_on_ap_mac_event`、`ReliableBuffer.on_mac_*`）：代码/单元测试完成，**尚未在 OW2 真机部署**；
- 全链路 2296 B/jumbo：工具已写，未实测；
- 500 s 长跑工作点稳定性：30 s 17.9 fps，500 s 平均 12.2 fps，原因待查。

### 正在进行

- 无（完整 100 题已结束；测试床已停）。

### 尚未开始

- 同条件 TCP/WebSocket、UDP 视频完整 0.03× 对照；
- 独立 XOR/RS 多校验 FEC；
- 仿真 `l2-max-packet=1400` 基线；
- 字节级 `NetworkPacket/VideoPacket/DataPacket` + 56 B 文本头；
- 5G/18 STA/AP 调度复现。

## 4. 当前实验环境

```text
笔记本 192.168.240.10 --有线--> OW3 2.4G STA 192.168.240.13
  --2.4G ch11--> OW2 2.4G AP 192.168.240.12
  --5G ch36--> OW1 5G AP 192.168.240.11 --有线--> Orin 192.168.240.20
OW4 OBSS-LOAD 192.168.2.1；笔记本 USB 192.168.2.126
```

- OW3/OW1 合并内核；OW2 官方不改；OW4 OBSS AP。
- Orin 有线 `.20` 的 SSH 在 2026-12-07 异常；从笔记本走 `ssh root@192.168.3.203`，网关用 `--iface eno1`。
- vLLM：`qwen2.5-vl-3b-instruct`，`127.0.0.1:8000`。
- 详细见 [02_environment.md](02_environment.md)。

## 5. 最重要的代码

| 文件 | 作用 |
|---|---|
| `fleet/rtc_camera_client.py` | 客户端视频/问题/FEC/ACK/重传 |
| `fleet/rtc_gateway_orin.py` | Orin 网关重组/FEC/vLLM/回答/AP 反馈 |
| `fleet/rtc_proto.py` | 协议/头/tag |
| `fleet/reliable.py` | 回答可靠缓冲 + AP MAC 反馈 |
| `fleet/rtc_state.py` | 问题两级 ACK 状态机 |
| `fleet/webrtc_fec_table.py` | 动态 FEC 表 |
| `fleet/rtc_fb_agent.c` | OW3/OW1/OW2 trace_pipe agent |
| `fleet/obss_flows.py` | 9 类 OBSS + 策略路由 |
| `fleet/ow3_edca.sh` | OW3 EDCA 映射 |
| `fleet/sim_metrics.py` | 仿真口径统计 |

调用链见 [03_code_guide.md](03_code_guide.md)。

## 6. 最近一次有效实验

**EXP-2026-12-07-OBSS003-FULL**

- 0.03×（1.485 Mbps，4 OBSS STA）、固定 10+1、100 ms、100 题、500 s；
- 100/100 回答、67 格式、53 正确；
- TTFT p50/p95 2,116/3,645 ms；ITL 71.3/263 ms；E2E 4,106/6,085 ms；
- 视频完成 6,083/12,500=48.7%；frame age P95 完成 91 ms、含超时 171 ms；
- FEC 33,017（12.2%），恢复 4,303；客户端分片重传 1,189；
- 原始：`obss003_full_100.json`、`full100_gw.jsonl`、`obss003_full_100_metrics.json`。

**注意**：30 s 冒烟 17.9 fps，500 s 平均 12.2 fps；不要把 17.9 当作全程稳定结果。

## 7. 已知坑（务必先看）

1. **动态 FEC 自激**：不要直接开动态 FEC 跑长测；用 `--fixed-fec --fixed-fec-group 10 --fixed-fec-count 1`。
2. **OW3 TX 可能掉到 6 Mbps**：跑前用 `fleet/ow3_main_rate.sh`，并确认 `iw dev phy0.0-sta0 link` TX 在 100+ Mbps。
3. **OW1 策略路由会丢**：跑 OBSS 前用 `fleet/ow1_obss_policy.sh`；`.150/.154/.157` 不能全走 sta7。
4. **EDCA 是否真生效需确认**：`tc -s filter show dev lan2 parent ffff:` 的 `Sent` 可能为 0；30 s 结果不能证明所有帧都分类。
5. **模型名必须 `qwen2.5-vl-3b-instruct`**；错误名会 404 且旧网关静默空回答。
6. **Orin 走 `.203` 管理**；`.20` SSH 可能异常。
7. **0.03× 不是信道利用率**；CCA 仍可能 70–86%。
8. **旧协议/新协议、3/4 STA、200/100 ms、动态/固定 FEC 不能混表**。
9. **FEC 同 XOR 多副本只补 1 片**；增加 count 不等于增加恢复能力。
10. **`udp_rate -n` 是每周期包数，不是倍率**；重建工具时不要写错。
11. **OBSS 工具在重启后丢失**：源码 `obss_tools.c` + `build_obss_tools.sh`，二进制在 `backups/`（Git 忽略）。
12. **OW2 station dump/7 vif**：只有 3 个 OW1 vif 稳定可用，不要按 7 个算。

## 8. 怎么跑

```sh
# 1) OW1 策略路由
ssh root@192.168.240.11 'sh /tmp/ow1_obss_policy.sh'

# 2) OW3 主链路速率 + EDCA
ssh root@192.168.240.13 'iw dev phy0.0-sta0 set bitrates eht-mcs-2.4 9'
scp fleet/ow3_edca.sh root@192.168.240.13:/tmp/
ssh root@192.168.240.13 'sh /tmp/ow3_edca.sh apply lan2'

# 3) OBSS 0.03
python fleet/obss_flows.py start --scale 0.03 --flow-seconds 1800

# 4) Orin 网关（从 .203 进）
ssh root@192.168.3.203
cd /tmp/rtc_demo
PYTHONPATH=/tmp/rtc_demo/pyav_pkgs:/tmp/rtc_demo python3 rtc_gateway_orin.py \
  --iface eno1 --laptop-mac 40:c2:ba:52:70:95 \
  --model qwen2.5-vl-3b-instruct \
  --ledger /tmp/run_gw.jsonl

# 5) 客户端
python fleet/rtc_camera_client.py \
  --video D:\Download\dataset_ref\video.mp4 \
  --questions D:\Download\dataset_ref\questions.csv \
  --sample 1 --max-questions 0 --duration 0 --no-preview \
  --fixed-fec --fixed-fec-group 10 --fixed-fec-count 1 \
  --label run --output run.json

# 6) 指标
python fleet/sim_metrics.py --client run.json --gateway run_gw.jsonl
```

## 9. 下一步最应该做什么

**先做 P0-1：查 500 s 长跑为何从 17.9 掉到 12.2 fps。** 不要先跑更多题或改协议。

具体：

1. 同一次 100 题，1 s 采样：OW3 TX MCS、CCA、OW1 上行分摊、`tc` 计数、OBSS offered；
2. 确认是速率掉档、EDCA 未生效、还是 OBSS/CCA 漂移；
3. 修稳定后再决定是否重跑 100 题；
4. 然后做 P0-2 独立 FEC；再做 P1-1 同条件 TCP/UDP 完整对照。

## 10. 限制/规则（新 AI 必须遵守）

- 不要重复已完成的 L2 链路、deadline、FrameAck、固定 10+1、kernel tracepoint、OW1 移植；
- 不要擅自推翻 L2-over-MAC 方案或改成“纯 UDP”；
- 不要修改 OW2 队列/EDCA/AI-first 后还声称“AP 未改”；
- 修改代码前先读 [03_code_guide.md](03_code_guide.md) 的调用链；
- 修改后必须跑对应单元测试；真机实验必须记录到 `docs/experiments/`；
- 不确定的写“待确认”，不要把计划写成完成；
- 不 push 远程仓库，除非用户明确授权；
- 不提交 SSH 私钥、RDP/密码、`fleet/inventory.json`、`fleet/captures/`、`backups/` 大文件；
- 重要结论必须能追溯到 JSON/JSONL/日志/代码。

## 11. Git 状态

当前工作目录 `D:\Desktop\RTC over Wi-Fi` 本身**不是 Git 仓库**；交付归档进入已有仓库：

```text
本地克隆: D:\Desktop\AI 辅助对话
远程:     https://github.com/baiyahao0012-netizen/bpi-r4-wireless-tuning.git
分支:     handoff/rtc-over-wifi-2026-12-07（从 main 创建）
子目录:   rtc-over-wifi-2026-12/
```

- 该仓库 `main` 已有内核/驱动/RTC over MAC 历史；本次只新增子目录，不覆盖已有提交/未提交工作；
- 本地 commit 完成后以 `git log` 为准；远程 push **未执行**（需用户明确授权）；
- 旧仓库的 `main` 和未提交文件属于用户工作，未被清理。
