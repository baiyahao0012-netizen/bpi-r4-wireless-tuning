# 实验流量路径规定（强制）

> **历史规则（2026-12-01），拓扑已过时。** 本文的 ch6/OW3 STA2 有线等描述不是 2026-12-07 的 T1/T2；当前 T2 是 2.4G ch11 单跳 + OW2 lan2 有线回 OW1。执行前先看 [11_topology_correction.md](11_topology_correction.md)。

**生效日期**：2026-12-01
**适用范围**：RTC over Wi-Fi 全部对比实验、消融实验、演示。

---

## 1. 唯一允许的测试路径

```text
Orin ──有线── OW1 ──5G Wi-Fi── OW2 ──2.4G Wi-Fi── OW3 ──有线── 笔记本
```

- 两端有线只是"端点接自己的可编程网卡"，不是 Orin↔笔记本 的直连；
- 任何测试流量（视频、提问、回答、ACK、反馈控制帧）必须经过 **OW1 的 5G 和 OW3 的 2.4G 两跳**；
- OW2 保持官方固件、默认配置，不做任何修改。

## 2. 测试面与管理面分离

| 平面 | 接口 | 协议 | 允许用途 |
|---|---|---|---|
| **测试面** | Orin `eno1`、笔记本以太网 | 裸 L2 `0x88B5/0x88B6/0x88B7/0x88B8` | 视频、问答、ACK、反馈 |
| **管理面** | Orin/笔记本 Wi-Fi（192.168.3.x） | TCP/IP | SSH、RDP、更新、上网 |

管理面可以保留高速上网；**测试面的任何一帧都不得出现在管理面上**。

## 3. 禁止项

- ❌ 测试流量走 `192.168.3.0/24`（DianGroup103 直连）；
- ❌ 笔记本通过 `192.168.3.203:8000` 或 `192.168.240.20:8000` 调 Orin 的 vLLM HTTP API；
- ❌ 测试数据走 IP/UDP/TCP（包括 192.168.240.x 的 socket）；
- ❌ Orin↔笔记本 通过 USB、串口、蓝牙、共享内存等非 RTC 链路交换测试数据；
- ❌ 在 OW2 上做任何配置/内核/队列修改。

## 4. 强制隔离措施

### 4.1 Orin

```bash
# 1. vLLM 只绑本机，不对外暴露
#    启动参数：--host 127.0.0.1 --port 8000

# 2. Wi-Fi 侧兜底封 8000
iptables -I INPUT -i wlP1p1s0 -p tcp --dport 8000 -j DROP

# 3. RTC 网关用 AF_PACKET 绑 eno1（不经过路由表）
#    参考 probe/l2echo.py 的 --iface eno1
```

### 4.2 笔记本

- Npcap 发包显式选择以太网适配器，例如：
  `--iface "Realtek PCIe GbE Family Controller"`
- 不调用 Orin 的 HTTP API；
- 防火墙加一条出站规则：测试程序禁止访问 `192.168.3.0/24`。

### 4.3 OW1 / OW3：桥接层白名单

只允许两端 MAC 之间的 RTC EtherType，其他（IPv4/IPv6/ARP）丢弃。

端点 MAC：

```text
Orin eno1     4c:bb:47:4c:5f:34
笔记本 以太网  40:c2:ba:52:70:95
```

nftables bridge 示例（OW1、OW3 各一份）：

```bash
nft add table bridge rtc_guard
nft add chain bridge rtc_guard forward '{ type filter hook forward priority 0; policy accept; }'

# Orin -> 笔记本：只放行 RTC
nft add rule bridge rtc_guard forward \
  ether saddr 4c:bb:47:4c:5f:34 ether daddr 40:c2:ba:52:70:95 \
  ether type != '{ 0x88b5, 0x88b6, 0x88b7, 0x88b8 }' drop

# 笔记本 -> Orin：只放行 RTC
nft add rule bridge rtc_guard forward \
  ether saddr 40:c2:ba:52:70:95 ether daddr 4c:bb:47:4c:5f:34 \
  ether type != '{ 0x88b5, 0x88b6, 0x88b7, 0x88b8 }' drop
```

- 路由器自身管理流量不走 forward 链，不受影响；
- OW2 不加规则，保持透明桥。

## 5. 每次实验前的检查

- [ ] `ss -lntp | grep 8000` 在 Orin 上只显示 `127.0.0.1:8000`
- [ ] 笔记本 `curl http://192.168.3.203:8000/v1/models` 失败
- [ ] Orin `tcpdump -i wlP1p1s0 -e ether proto 0x88b5 or 0x88b6` 无输出
- [ ] 笔记本 WLAN 抓包无 `0x88B5/0x88B6`
- [ ] OW1/OW3 的 `nft list table bridge rtc_guard` 规则存在
- [ ] 测试程序日志打印实际使用的网卡 = 以太网
- [ ] OW2 的配置/内核与基线一致（未修改）

## 6. 路径证据（每次运行归档）

1. 在四个点抓包：
   - Orin `eno1`
   - OW1 `phy0.1-ap0`（5G）
   - OW3 `phy0.0-sta0`（2.4G）
   - 笔记本以太网
2. 用帧里的 32-bit tag/seq 做关联，确认同一 tag 依次出现在四个点；
3. 保存 pcap + `tag_trace.csv`，作为"流量确实经过两跳 Wi-Fi"的证据；
4. 若某个 tag 只出现在 Orin/笔记本有线侧、未出现在 OW1/OW3 无线侧，视为违规，该轮数据作废。

## 7. 干扰说明（不违反路径规定）

管理面 Wi-Fi 保持在线会干扰 RTC 链路：

- 笔记本 Wi-Fi 2.4G ch1 ↔ OW3 2.4G ch6：邻道；
- Orin Wi-Fi 5G ch44/80MHz ↔ OW1 5G ch36/80MHz：同一个 80 MHz 块。

处理方式：

- 能迁移就迁移：Orin 优先连 5G ch149/157；笔记本优先连 5G ch149/157；
- 不能迁移就记录：每轮实验标注 Wi-Fi 是 idle 还是有流量；
- 报告里用 "Wi-Fi idle / Wi-Fi active" 两组对照量化干扰，不把干扰混进调度/反馈收益。

## 8. 反馈机制的合规性

- tracepoint 在 OW1/OW3 上观测空口 TX/RX，只反映 RTC 链路；
- 事件发给本端（OW1→Orin、OW3→笔记本）走本地以太网，不是 Orin↔笔记本 通道；
- 跨端报告走 `0x88B7`，经过 5G+2.4G；
- 端到端 ACK `0x88B8` 走完整 RTC 路径；
- 如要求"零元数据出 Wi-Fi"，把可靠性状态机放到 OW1/OW3，端点只收发 RTC 帧。

---

## 9. 已实施状态与验证（2026-12-01 18:50）

### 9.1 已生效

| 项 | 状态 |
|---|---|
| vLLM 绑定 | `127.0.0.1:8000`（容器已重建） |
| Orin Wi-Fi 8000 封禁 | `iptables -I INPUT -i wlP1p1s0 -p tcp --dport 8000 -j DROP`，已做成 `rtc-vllm-guard.service` 开机自启 |
| OW3 桥接白名单 | `bridge rtc_guard` 已生效，`/etc/rtc_guard.nft` + `/etc/rc.local` 持久化 |
| OW1 桥接白名单 | 同上 |
| 时钟同步 | OW1/OW3 通过 `ntpd -p 192.168.240.20` 同步到 Orin；三者 epoch 差 ≤1 s |
| Orin chrony | `allow 192.168.240.0/24` 已加入 |
| OW2 | 未修改，`mac80211.ko` md5 仍为 `d562be21...` |

### 9.2 实测结果

| 检查 | 结果 |
|---|---|
| RTC L2 探针（20 帧，笔记本→Orin→笔记本） | **20/20，0 丢包**，p50 ≈ 5–10 ms |
| 笔记本 ping Orin（IP） | 100% 丢包（被 OW3 guard 丢弃） |
| Orin ping 笔记本（IP） | 100% 丢包（被 OW1 guard 丢弃） |
| 笔记本访问 `192.168.3.203:8000` | 超时（Wi-Fi 8000 已封） |
| 笔记本访问 `192.168.240.20:8000` | 连接拒绝（vLLM 只绑 localhost） |
| 路径抓包 | Orin `eno1` 40 帧、OW1 `phy0.1-ap0.sta1` 20 帧、OW3 `phy0.0-sta0` 40 帧，端点 MAC 与 EtherType 一致 |

### 9.3 注意

- **ARP 被 guard 丢弃**，L2 探针/应用必须用显式 MAC（`--dst-mac`），不能依赖 `--dst-ip` 的 ARP 解析；
- OW1/OW3 的路由器 IP（`.11/.13`）管理不受影响；Orin/笔记本之间的 IP 被有意阻断；
- OW1 的 `tcpdump` 是从 OW3 复制的临时二进制（`/tmp/tcpdump` + `/tmp/libpcap.so.1`，`LD_LIBRARY_PATH=/tmp`），重启会丢失，仅用于诊断；
- `install_vllm_idempotent.sh` 已改为 `--host 127.0.0.1`，避免重装时回退到 `0.0.0.0`；
- 每次实验前运行 `python fleet/experiment_preflight.py`，全部 PASS 才开跑；当前 16 项全部通过（L2 p50 ≈ 5 ms）。
