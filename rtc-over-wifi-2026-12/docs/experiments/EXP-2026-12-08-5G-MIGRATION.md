# EXP-2026-12-08 无线迁移到 5G ch36 / 20 MHz（与仿真对齐，进行中）

**目标**：主链路与 OBSS 全部迁到 5 GHz、20 MHz、ch36（仿真：802.11be /
5 GHz / 20 MHz / 单信道；交付材料未记录信道号，ns-3 默认 ChannelSettings 为
`{36, 20, BAND_5GHZ}`，故取 ch36）。

## 1. 已完成（2026-12-08 深夜）

| 项 | 状态 |
|---|---|
| OW2 新 5G AP `RTC-LINK-5G24`（radio1，ch36 EHT20，psk2，wds=1，network=lan） | ✅ 运行（5180 MHz） |
| OW2 旧 5G STA（rtc_sta5 → OW1） | ✅ 已禁用 |
| OW3 新 5G STA（radio1，wds=1，network=lan，powersave=0） | ✅ 关联（-33 dBm，ping OW2 0.8–2.2 ms） |
| OW3 旧 2.4G STA（rtc_sta24） | ✅ 已禁用（回滚保留配置） |
| OW1 旧 5G AP（rtc_ap5） | ✅ 已禁用（释放 ch36） |
| OW1/OW2/OW3 的 `tc` 组件 | ✅ 已补齐（同固件二进制 + libbpf/libelf/libxtables/libz） |
| fq_codel（OW1/OW2/OW3，br-lan+lan1/2/3，root qdisc） | ✅ 已生效并写入 `/etc/rc.local`（脚本 `/root/set_fq_codel.sh`） |

验证：OW3↔OW2 5G 20MHz ch36，ping 0.8–2.2 ms；OW2 2.4G AP 与 AP/VLAN 保留
（不承载 RTC）；`brctl show br-lan` 无 2.4G STA。

## 2. 未完成 / 事故

- **OW4 事故（进行中）**：在 OW4（官方固件）启用 5G radio1 并新增 `OBSS-LOAD5` AP 时，
  OW4 的 2.4G AP 仍在发 beacon（OW1 的 OBSS STA 仍 "Connected"），但 `192.168.2.1`
  的 IP 消失（ping/ssh 均不可达）——疑似 `wifi up radio1` 触发 netifd 无线重配失败，
  obss 网络接口未恢复。已请用户现场处理（首选：OW4 lan3 ↔ OW1 lan1 接线，
  从 `192.168.1.1` 进入修复；备选：OW4 断电重启）。
- OW1 的 7 个 OBSS STA（obss_sta/2–8，radio0 2.4G，SSID OBSS-LOAD）**尚未迁移**
  （等 OW4 5G AP 就绪）：计划改为 `device=radio1`、`ssid=OBSS-LOAD5`。
- OW4 的 tc/fq_codel 待恢复后补装。
- 0.03× OBSS 标定需按 5G ch36 EHT20 重新标定；2.4G 时代数据不可与新 5G 数据混表。
- 主链路速率控制：OW3 5G STA 当前 6 Mbps 起步（rate control 爬升中，如需固定速率
  需把 `ow3_main_rate.sh` 改成 5G 版本再评估）。

## 3. 备份

- OW1/OW2/OW3：`/etc/config/wireless.bak5g_20261208` + sandbox
  `/tmp/wireless_bak5g/ow{1,2,3}_wireless.txt`。
- 回滚主链路：OW3 启用 `rtc_sta24`、禁用 `rtc_sta5`、`wifi up radio0`；
  OW2 禁用 `rtc_ap5g`、恢复 `rtc_sta5`（如需）。

## 3. 完成（2026-12-09 凌晨补记，本文件转为已完成状态）

- **OW4 恢复与配置**：用户断电重启 OW4 后系统自愈（之前 `wifi up radio1` 的失败只是运行时
  netifd 重载问题，重启即恢复；期间 192.168.1.1 有线管理与 LuCI 一直可用，SSH 曾短暂异常）。
  修正 OW4：禁用意外的开放 AP `default_radio1`（曾以 SSID `OpenWrt` 无密码桥进管理网）；
  新建 `OBSS-LOAD5`（radio1，**ch36 EHT20**，psk2/obss12345678，network=obss）。
  `192.168.2.1` 正常，2.4G AP `OBSS-LOAD` 保留（不承载主链路，兼容笔记本 USB OBSS STA）。
- **OW1 OBSS STA 迁移**：8 个 STA section 全部改到 radio1/`OBSS-LOAD5`；实验只启用 3 个
  （`.150=obss_sta`、`.154=obss_sta5`、`.157=obss_sta8`），其余 5 个禁用——OW4 官方固件的
  5G AP 实测最多稳定接纳 4 个 STA（8 个时出现关联轮换）。
  发现并修复 `obss_sta` 自动 MAC 与 `obss_sta2` 固定 MAC 冲突（统一为 42）。
  vif 名变为 `phy0.1-sta0/1/2`，**`ow1_obss_policy.sh` 已改为按源地址动态解析设备名**。
- **fq_codel 全覆盖**：OW1/OW2/OW3/OW4 四台的 `br-lan + lan1/2/3` 全部 root `fq_codel`
  （OW4 经 HTTP 从 OW1 分发 tc+依赖库安装），均写入 `/etc/rc.local` 持久化。
- **主链路回归（5G ch36 EHT20）**：文本机制快测 10 问 = 10 次发送、`ap_mac_acked=10`、
  无 dropped/retx（agent v1、watchdog=0）；OW1/OW2/OW3/Orin 全网 ping 0% 丢包；
  OBSS 三源地址（.150/.154/.157）ping OW4 192.168.2.1 全部 0% 丢包。
- **清理**：OW1 的临时 192.168.1.2 别名与 `/www` 安装文件、Orin 上的临时私钥已删除。

## 4. 遗留与口径

- **0.03× OBSS 标定需在 5G ch36 EHT20 上重新标定**（2.4G 时代参数与历史数据不可混表）。
- OW4 5G AP 并发容量约 4 STA；实验固定 3 个 OBSS STA。
- 笔记本 USB OBSS STA 仍在 OW4 的 2.4G `OBSS-LOAD`（跨频，不构成 5G 同频干扰），
  如需完整 4 STA 同频，需要把笔记本 USB 也切到 `OBSS-LOAD5`。
- 仿真信道号在交付材料中未记录，按 ns-3 默认取 ch36/20MHz；报告口径如此注明。

## 5. OW4 刷合并固件与 OBSS 容量实测（2026-12-09 凌晨）

- **刷机**：OW4（同板型 BPI-R4 2.5GE PoE）刷入与 OW1/2/3 相同的合并 FIT
  （p7 前 33,168 扇区，md5 `478d3eae…`；官方 FIT 备份 `/overlay/rtc_backup_20261208/ow4_fit_official.bin`，
  md5 `3c5442cc…`，可回滚）；合并模块解压到 `/lib/modules`（mac80211.ko `f452c68c…`）。
  重启后合并内核（`6.6.73 #2 SMP`）、`wifi_dscp` tracepoint、OBSS-LOAD5/ch36 AP、
  fq_codel、overlay 配置全部正常。
- **容量实测（关键）**：关联容量 8 个 STA 达成（OW1 8 vif 全部 Connected），
  但**数据面并发**：3 个 → 3/3 全通（多次、稳定）；4 个 → 3/4（每次随机一个 STA
  "半死"：关联正常、AP 不回 ARP）；5/6 个 → 2/5、3/6。结论：**该硬件（mt7996）的
  多 STA 数据面有效并发为 3（4 偶发）**，与固件版本关系不大（官方固件为 3 稳定/4 半死）。
  限制不在"关联"而在于同 radio 多 STA 的数据面，AP 侧与 STA 侧同源。
- **最终 OBSS 配置**：OW1 仅启用 3 个 STA（`.150=obss_sta`、`.154=obss_sta5`、
  `.157=obss_sta8`），策略路由表 200/204/207；`obss_flows.py` 12 条流/9 类业务
  按 3 STA 分配（.150 视频通话+email+web+后台上传，.154 游戏+文件+后台下载，
  .157 视频上下行；video 端口改 6005/6105 避免误匹配 laptop 端口）。
- **STA 供给口径（与用户确认）**：能提供同频额外 STA 的只有 OW1 的多 vif（合成背景
  负载，空口行为与真实 STA 相同：独立 MAC/关联/EDCA/速率自适应；差异是共享一个射频、
  RSSI 相同）+ 笔记本外插网卡（1 个真实终端）。OW3 不能提供（radio1 是 AI 主链路，
  radio0 为 2.4G 跨频）；OW2 不能提供（无线是 RTC AP 本身）。笔记本 USB 若连
  `OBSS-LOAD5` 会占用第 4 个并发名额，可能挤掉一个 OW1 STA——默认不启用。

## 6. "9 类业务各 1 套"打流冒烟（scale 0.03，2026-12-09）

- **口径**：9 类业务各 1 个实例（双向业务保留上下行）= 12 条方向流，满配
  （scale 1.0）名义 offered = **49.512 Mbps**（= `BASE_MBPS`）；0.03× = 1.485 Mbps。
- **STA 数决策**：4 个 STA 在本硬件（mt7996 同 radio）数据面不稳定——多次实测
  2/4～4/4 波动（关联正常、随机 STA 半死、AP 不回 ARP）；3 个 STA 则稳定 3/3。
  因此采用 **3 STA（.150/.154/.157）承载全部 9 类业务**，4-STA 仅作硬件边界实验。
- **冒烟结果（scale 0.03、45 s，12 条流全部启动）**：
  - OW4 下行 5 条流 + 2 个 tcp_sink 正常运行；`/www/web3750.bin` 就绪；
  - OW1 上行 6 条流 + web_loop 正常运行，日志无错误；
  - 三 STA 上行 tx 字节 10 s 增量：.150 470 KB / .154 161 KB / .157 397 KB，
    合计 ≈0.82 Mbps —— 与 ul 配置合计 0.03×26.256≈0.79 Mbps 吻合；
  - 冒烟后已清理进程与临时文件。
- **结论**：该方案可行；正式实验用 3 STA + scale（0.03× 为历史工作点，需在 5G ch36
  EHT20 上重新标定），1.0 满配属重载场景（20 MHz 空口无法全承载，符合仿真意图）。

## 7. OBSS 2 分钟 A/B 标定（2026-12-09，最终版）

**方法**：`fleet/obss_cca_ab.py {b|a}`；主链路 = OW3 `vflood` 合成 720p25 视频
（25 fps × 28 × 1400 B = 7.84 Mbps 载荷，L2 口径 8.122 Mbps）；OBSS = 9 类业务
0.03×（12 条方向流）；每臂 120 s。视频 deadline 基准：网关对发送端 t_send 做
**偏差中位数自校准**（<50 ms 直用；否则 5 帧后补偿；前 4 帧回退 arrival），
实测 `encode_base=2996/3000`（无需跨机 NTP）。

| 指标 | B（OBSS 关） | A（OBSS 开） |
|---|---:|---:|
| CCA busy OW3（5180 MHz） | 39.4% | 44.9% |
| CCA busy OW2 | 63.0%（波动，另两次 42.4/44.6%） | 52.9% |
| 背景流量 OW1→OW4 上行 | 0.007 Mbps | 1.043 Mbps |
| 背景流量 OW4→STA 下行 | 0.044 Mbps | 0.937 Mbps |
| 主链路 offered（OW3 STA tx） | 8.122 Mbps | 8.122 Mbps |
| 主链路 delivered（OW2 AP/VLAN rx） | 8.122 Mbps | 8.122 Mbps |
| 视频完成率（3000 帧） | 100% | 100% |
| Retry OW3 上行（STA→AP） | 9.23% | 12.27% |
| Retry OW2 下行（AP→STA） | 6.93% | 7.53% |

**结论**：0.03× OBSS 抬升 OW3 CCA +5.5 pp、上行重传 +3 pp，但主链路吞吐与完成率
不变（轻载工作点）。注：① OW2 侧 CCA 单窗口波动大，以 OW3 侧为主口径；
② AP→STA tx 帧数 ≈ 上行帧数（14019≈14018）为 4addr 回声（空口 2×），报告注明；
③ 真实客户端（笔记本）场景由网关自校准吸收笔记本时钟偏差，仅建议可选 w32tm。

**时钟语义（回答"要不要全校准"）**：只有"视频发送端（OW3 或笔记本）↔ Orin"参与
跨机时间（RTCP `t_send` → 100 ms deadline）；OW1/OW2/OW4 不参与（各自指标均为
窗口内相对量或单机单调钟）。网关自校准后无需外部 NTP；实测 encode 基准 2996/3000。
