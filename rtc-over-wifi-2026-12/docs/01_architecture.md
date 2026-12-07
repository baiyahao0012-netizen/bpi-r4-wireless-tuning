# 01 系统架构

**最后更新：2026-12-07**

## 1. 真机拓扑

当前实际数据路径（2026-12-07 实测）：

```mermaid
flowchart LR
    L[笔记本<br/>192.168.240.10] ---|有线 1G| O3[OW3<br/>2.4G STA<br/>192.168.240.13]
    O3 ===|2.4G ch11 EHT20| O2[OW2<br/>2.4G AP<br/>192.168.240.12]
    O2 ===|5G ch36 VHT80<br/>OW2 5G STA ↔ OW1 5G AP| O1[OW1<br/>5G AP + OBSS STA<br/>192.168.240.11]
    O1 ---|有线| J[Orin AGX<br/>192.168.240.20]
    O1 -.->|2.4G OBSS| O4[OW4<br/>OBSS-LOAD AP<br/>192.168.2.1]
    L -.->|USB WLAN 3<br/>192.168.2.126| O4
```

- OW3 的 2.4G STA 是**主链路瓶颈跳**；OW3 同时也是 RTC 反馈点（`wifi_dscp`）。
- OW2 是 2.4G AP，同时用 5G STA 回 OW1 5G AP；OW2 官方固件不修改。
- OW1 是 5G AP/有线转发节点，并提供 3 个可用 OBSS STA vif（`.150/.154/.157`）。
- OW4 是同信道 2.4G OBSS AP；笔记本 USB 网卡作为第 4 个 OBSS STA。
- Orin 接 OW1 有线 `eno1`，跑 vLLM + RTC 网关；Orin 另有 Wi-Fi `192.168.3.203` 供管理和实验控制。

> 文档 `AB_TRANSPORT_REMOVAL_PLAN.md`/`OBSS_OW4.md` 里有 2026-12-03 的“OW3 STA2 改有线”拓扑更新。当前 2026-12-07 实验实际仍走 OW3 2.4G STA；以本图为准。若后续改回有线，需在实验中明确标注，不能与当前结果混用。

## 2. 硬件角色

| 节点 | 型号/系统 | 角色 | 关键配置 |
|---|---|---|---|
| 笔记本 | Windows + Realtek 有线 + USB MediaTek WLAN | RTC 客户端/管理 | 有线 `192.168.240.10`；USB `WLAN 3` 做 OBSS |
| OW3 | BPI-R4，OpenWrt 24.10，6.6.73，mt7996e | 2.4G STA / 终端侧反馈 | 合并内核 `mac80211.ko`，`wifi_dscp`；`lan2` 接笔记本 |
| OW2 | BPI-R4，OpenWrt 24.10 官方 | 2.4G AP + 5G STA | 官方固件，不修改；2.4G `RTC-LINK-24` ch11/EHT20 |
| OW1 | BPI-R4，OpenWrt 24.10，6.6.73 | 5G AP + OBSS STA + 有线转发 | 合并内核；3 个可用 STA vif；策略路由 |
| OW4 | BPI-R4，OpenWrt 24.10 | 2.4G OBSS AP | `OBSS-LOAD` ch11/EHT20，`192.168.2.1` |
| Orin | Jetson AGX Orin，Ubuntu 22.04 | vLLM + RTC 网关 | Qwen2.5-VL-3B，vLLM `127.0.0.1:8000`，网关 `eno1` |

## 3. 软件模块

### 3.1 客户端（笔记本）

`fleet/rtc_camera_client.py`：

- 读视频/摄像头 → H.264 编码 → `0x88B5` 分片；
- 发送问题 `0x88B6`，接收回答，发应用 ACK `0x88B8`；
- 接收 OW3 MAC 事件（UDP 9999）和网关视频 ACK `0x88B7`；
- `--fixed-fec` 固定 10+1；默认动态 FEC；
- `--no-fec` 关闭 FEC。

### 3.2 网关（Orin）

`fleet/rtc_gateway_orin.py`：

- AF_PACKET 绑定 `eno1`；
- H.264 重组/解码；FEC 单缺片恢复；
- 调 vLLM，流式回答；
- `ReliableBuffer` 维护回答 chunk，应用 ACK/RTO；
- 消费 OW2 AP MAC 反馈（role=3），做 AP 入队/出队/ACK/drop 处理和立即重传；
- 视频 ACK/FrameAck 回客户端。

### 3.3 反馈 agent（OW1/OW3/OW2）

`fleet/rtc_fb_agent.c`：

- 读 `/sys/kernel/debug/tracing/trace_pipe` 的 `mac80211:wifi_dscp`；
- `skb→tag` 关联 ACK；
- UDP 44 B 事件；
- `--role ow3|ow1_5g|ow2_ap`、`--filter1/2`、`--iface`；
- 角色写入 `reserved`，Python 用 `rtc_fb_events.py` 解析。

### 3.4 协议

`fleet/rtc_proto.py`：

- EtherType：`0x88B5` 视频、`0x88B6` 问答、`0x88B7` 控制/ACK、`0x88B8` 应用 ACK；
- RTCP 头：magic/ver/type/tag/t_send；
- 视频/问题/回答/ACK/组位图/FrameAck/FEC 结构；
- tag 在 Ethernet 后偏移 6（整帧 20），内核 tracepoint 读它。

### 3.5 仿真

- `wifi-mixed-traffic`，802.11be 5GHz 20MHz，A/B 模板 `traffic-baseline.toml` / `traffic-l2-native.toml`；
- L2 使用 `PacketSocket`/自定义 EtherType，背景仍 IP；
- 仿真结果与设计见 [SIM_DEV_L2_ALIGNMENT.md](SIM_DEV_L2_ALIGNMENT.md)、[PROJECT_DELIVERY_2026-12-04.md](PROJECT_DELIVERY_2026-12-04.md)。

## 4. 数据流

### 4.1 视频上行

```text
笔记本编码 AU
  → P.video_frag() 0x88B5 分片
  → OW3 lan2 → tc/EDCA → 2.4G STA → OW2 AP
  → OW2 5G STA → OW1 5G AP → 有线 → Orin eno1
  → gateway 重组 → FEC 恢复 → H.264 解码
  → 0x88B7 bitmap/FrameAck → 原路回客户端
```

### 4.2 文本

```text
问题 0x88B6 上行 → Orin
回答 chunk 0x88B6 下行 → OW3 → 笔记本
应用 ACK 0x88B8 上行
OW2 AP 的 TX 反馈（ENQ/DEQ/ACK/drop）→ Orin，触发/抑制重传
```

## 5. 关键设计边界

- OW2 不是本项目可改的 AP：官方固件没有 AP 侧 tracepoint，也不能做 TC/queue/EDCA 调度；`OW2_AP_FEEDBACK.md` 的反馈方案需要额外内核/模块，当前未真机部署。
- 2.4G 主链路是单无线跳 + 5G 回传；仿真为 5G 单跳、AI server 在 AP。
- 真机 MTU 1500、视频 payload 1400；仿真 L2 最大 2296。
- 视频 FEC 当前是同一 XOR 多副本；接收端每组只补 1 片。

## 6. 关联文档

- 代码细节：[03_code_guide.md](03_code_guide.md)
- 环境/IP：[02_environment.md](02_environment.md)
- 实验设计：[05_experiment_design.md](05_experiment_design.md)
- 已知问题：[07_issues_and_solutions.md](07_issues_and_solutions.md)
