# RTC over MAC 新场景：三台 OpenWrt 链式组网

> **重要纠错（2026-12-07）**：本文是 **2026-12-01 的建网记录**，描述的是 WDS/4addr、`LAN1`、ch6 的历史设计；它不是 2026-12-07 实验实际拓扑。实际端口/信道/数据路径以 [docs/11_topology_correction.md](docs/11_topology_correction.md) 为准。本文中的 `LAN1`、ch6、OW2 5G STA 回程等描述**不得直接用于当前 T2 单跳实验**。
>
> 当前 T2 实测（摘要）：笔记本—有线—OW3 `lan2`—2.4G ch11—OW2 `lan2` 有线—OW1 `lan2`/`lan3`—Orin；OW2 `lan3` 无载波、OW2 5G STA 未桥接、OW4 `lan3` 无载波。
>
> 配套文档：`D:\Desktop\AI 辅助对话\HANDOFF_RTC_OVER_MAC_20261130.md`
>
> 历史目标：`Orin ──有线── OW1 ──5G 无线── OW2 ──2.4G 无线── OW3 ──有线── 笔记本`
> OW2 只做二层透明桥；AP 的 MAC 队列/EDCA/A-MPDU 不做任何修改；
> 先打通 L2（自定义 EtherType 能跨两跳），再做 `MAC vs UDP/IP vs TCP` 的收益验证。

---

## 0.0 2026-12-07 实测端口（以此为准，覆盖下文历史设计）

| 设备 | 实际接线/接口 | 状态 |
|---|---|---|
| 笔记本 | 有线 `192.168.240.10` → OW3 `lan2` | 1 Gbps |
| OW3 | `lan2` → 笔记本；`phy0.0-sta0` → OW2 2.4G AP | `lan2` carrier 1；2.4G `RTC-LINK-24` ch11 |
| OW2 | `lan2` → OW1 `lan2`；`lan3` 未接；`phy0.1-sta0` 关联 OW1 5G AP 但未桥接 | `lan2` carrier 1；`lan3` carrier 0；5G STA 无 master/无 IP |
| OW1 | `lan2` → OW2 `lan2`；`lan3` → Orin `eno1`；`lan1` 未接 | `lan2`/`lan3` carrier 1 |
| OW4 | `lan3` 未接；`phy0.0-ap0` 做 `OBSS-LOAD` ch11 | `lan3` carrier 0；AP IP `192.168.2.1` |
| Orin | `eno1` → OW1 `lan3`；`wlP1p1s0` 管理 | `eno1` 1 Gbps full，`.20` |

**结论**：当前 T2 只有一段 RTC 无线（OW3→OW2 2.4G）；OW2 5G STA 不是数据回程；OW4 只做空口 OBSS。下文的 `LAN1`/ch6/WDS 是历史设计，不要照抄。

---

## 0. 先回答两个问题

### 0.1 笔记本到底怎么接？

图里笔记本写的是 **“STA（终端）”**，但它到 OW3 是 **网线**。这里的 STA 是**业务端点角色**，不是 Wi-Fi 关联。

- **历史设计（与图一致）**：笔记本网口 → **OW3 的 LAN1**。**2026-12-07 实测是 OW3 `lan2`**；见 §0.0。
- 三台 OpenWrt 的 `br-lan` 通过 WDS/4addr 连成**同一个二层域**，管理地址同网段：
  `OW1 192.168.240.11 / OW2 .12 / OW3 .13 / 笔记本 .10 / Orin .20`。
- 所以笔记本虽然只插 OW3，但 `ssh root@192.168.240.11`、`.12`、`.13` 都能直达，**不需要逐台插拔，也不需要逐台配 Wi-Fi**。

> 如果你确实想让笔记本用 Wi-Fi 连 OW3：也可以，但 OW3 必须一个 radio 做 2.4G STA 上行、另一个 radio 做 5G AP 给笔记本，等于多了一跳无线，而且第一版 bring-up 更容易出问题。建议先按图走网线；链路稳定后再考虑 Wi-Fi 终端。

### 0.2 能不能通过 SSH 控制所有 OpenWrt？

**可以，而且这是推荐方式。** 三台在同一个二层桥里，笔记本从 OW3 进入后：

```
笔记本 --eth-- OW3 --2.4G WDS-- OW2 --5G WDS-- OW1 --eth-- Orin
                 同一 br-lan / 同一 192.168.240.0/24
```

- 对 `.13` 是直连；对 `.12`、`.11` 是二层转发，SSH 直接可达。
- 首次配置时三台默认都是 `192.168.1.1`，需要**一台一台**接 LAN 口初始化；初始化完成后就只需要笔记本接 OW3 这一根线。
- 本目录的 `fleet/fleet.py` 就是批量 SSH 工具：状态、执行命令、下发配置、抓包、校时、重启都可以一次对三台做。

---

## 0.3 参考版本（2026-12-01 核对）

交接文档里的 **BPI-R4 参考机**版本是：

| 项 | 值 |
|---|---|
| OpenWrt | **24.10.0** |
| Revision | `r28427-6df0e3d02a` |
| Kernel | **6.6.73** |
| Target | `mediatek/filogic` |
| Profile | `bananapi_bpi-r4-poe` |

本地镜像：

```
D:\Desktop\AI 辅助对话\_work_recover\openwrt-24.10.0-bpi-r4-poe-sysupgrade.itb
SHA256 7BEB02230E715FC6F193A7062DF876510DB480A9E0552C994D34136AD17D16A6
```

该 SHA256 与 OpenWrt 官方 24.10.0 的
`bananapi_bpi-r4-poe-squashfs-sysupgrade.itb` 一致，是官方原版。

> **同版本 ≠ 同镜像。** `24.10.0` 只是 release；每个型号有各自的 target/profile 和
> `sysupgrade` 文件。BPI-R4 PoE 的 `.itb` **不能**刷到别的型号。
> 三台 OW 如果是同一型号，可以用同一个 24.10.0 镜像；如果型号不同，分别下载对应
> target/profile 的 24.10.0 镜像。刷机时建议**不保留配置**，刷完由本目录脚本重新下发。

### 0.4 已确认设备台账（2026-12-01）

当前有线接入的 OW3 已读出：

| 项 | 值 |
|---|---|
| 型号 | **Bananapi BPI-R4 2.5GE PoE** |
| board_name | `bananapi,bpi-r4-poe` |
| OpenWrt | **24.10.0** |
| Revision | `r28427-6df0e3d02a` |
| Kernel | **6.6.73**（本机为自定义构建：`#2 SMP Mon Nov 2 19:32:30 CST 2026`） |
| Target | `mediatek/filogic` |
| 原管理地址 | `192.168.240.1/24` + `192.168.1.1/24` |
| 配置后地址 | `192.168.240.13/24` |

> 这台 BPI-R4 的 `/lib/modules/6.6.73/` 里有 `mac80211.ko.stock`、`mt76.ko.combo` 等
> 旧实验留下的自定义模块。**版本号仍是 24.10.0**，但内核是 2026-11-02 重新编的。
> 如果刷官方 24.10.0 `.itb`，会变成官方内核/模块，旧 WDRR/A-MPDU 补丁不会保留。
> 新场景只需要标准 4addr 桥接，官方 24.10.0 足够；如果要复现旧 AP 队列实验，则要保留
> 这台的自定义构建，不能直接刷官方镜像。

配置前已备份：

```
D:\Desktop\RTC over Wi-Fi\backups\ow3_config_before_*.tar.gz
D:\Desktop\RTC over Wi-Fi\backups\ow3_state_before_*.txt
```

### 0.5 当前三台进度（2026-12-01）

| 节点 | 型号 | 固件 | 地址 | 角色/状态 |
|---|---|---|---|---|
| OW1 | BPI-R4 2.5GE PoE | **官方 24.10.0 r28427 / 6.6.73** | `192.168.240.11` | 5G AP `RTC-LINK-5G`，ch36/VHT80，WDS=1；已配好 |
| OW2 | 待确认 | 待刷/待配 | `192.168.240.12`（计划） | 5G STA + 2.4G AP；未配置 |
| OW3 | BPI-R4 2.5GE PoE | **自定义 24.10.0 / 6.6.73** | `192.168.240.13` | 2.4G STA `RTC-LINK-24`，WDS=1；已配好，但内核与 OW1 不同 |

> 注意：OW1 刷的是官方 24.10.0，OW3 仍是 2026-11-02 的自定义内核构建。
> 如果要做严格一致的对比，建议把 OW3 也刷成同一官方 24.10.0，再重新下发配置；
> 否则两台的内核/mac80211 模块不同，可能引入额外变量。

**OW1 端口实测（2026-12-01）：**

| 端口 | 结果 |
|---|---|
| `lan1` | 同一根线、同一台笔记本只能协商 **100M/Full**，dmesg 反复 `Link Down/Up` |
| `lan2` | 同一根线立即 **1000M/Full**，partner 广告包含 `1000baseT-F`，0 错误 |

结论：**不是网线，也不是 OW1 的软件配置；是 OW1 的 lan1 口/RJ45 接头有问题。**
最终接线时 Orin 用 **lan2**（或 lan3），不要用 lan1。笔记本 Realtek 的
`Gigabit Lite` 原先为开启，已关闭；关闭后 lan2 正常 1G。

BPI-R4 PoE 的 radio 映射（本机实测）：

| radio | band | 原用途 | OW3 配置后 |
|---|---|---|---|
| `radio0` | 2.4G | AP `BPI-R4` + STA `DianGroup103` | **2.4G STA `RTC-LINK-24`（wds=1）** |
| `radio1` | 5G | AP `BPI-R4-5G` | disabled |
| `radio2` | 6G | disabled | disabled |

> BPI-R4 的 `br-lan` 默认包含 `lan1 lan2 lan3 eth1`，WAN 是独立的 `br-wan`。
> OW3 只用 LAN1 接笔记本，WAN 不接。

---

## 1. 拓扑、角色、地址（2026-12-01 历史设计）

> 下面是历史 WDS/4addr 设计，**不是 2026-12-07 的 T2 实测**。当前端口见 §0.0 和 [docs/11_topology_correction.md](docs/11_topology_correction.md)。

```
                      5 GHz, ch36, VHT80, WDS/4addr        2.4 GHz, ch6, HT20, WDS/4addr（历史；实测 ch11/EHT20）
 Orin .20 ──eth── OW1 .11  <========================>  OW2 .12  <====================>  OW3 .13 ──eth── 笔记本 .10
  算力/VLM          5G AP                                5G STA + 2.4G AP                2.4G STA          RTC 终端
                    br-lan                                 br-lan（纯二层桥）                br-lan
```

| 设备 | 角色 | br-lan 管理地址 | 有线接哪里 | 无线 |
|---|---|---|---|---|
| OW1 | 算力侧边缘桥 + 5G AP | `192.168.240.11/24` | LAN1 → Orin | 5G AP，SSID `RTC-LINK-5G` |
| OW2 | 中间透明桥 | `192.168.240.12/24` | 不接（调试时可接 LAN1） | 5G STA 上行 + 2.4G AP 下行 |
| OW3 | 终端侧边缘桥 + 2.4G STA | `192.168.240.13/24` | LAN1 → 笔记本 | 2.4G STA，SSID `RTC-LINK-24` |
| 笔记本 | RTC 终端 + 控制机 | `192.168.240.10/24` | 网口 → OW3 LAN1（历史；实测 `lan2`） | 不参与数据链路 |
| Orin | 算力/VLM 端点 | `192.168.240.20/24` | 网口 → OW1 LAN1（历史；实测 `lan3`） | 不参与数据链路 |

**端口约定（2026-12-01 历史设计，已过时）**

- 每台 **WAN 不接**，也不要桥进 `br-lan`。
- 历史设计用 **LAN1** 接本地设备；**2026-12-07 实测是 OW3 `lan2`、OW2 `lan2`、OW1 `lan2`/`lan3`**。以 §0.0 为准。
- 三台 `br-lan` 同一网段，**全部关闭 DHCP**，全部静态地址。
- 不做 NAT、不做路由、不做防火墙；OW2 只做二层转发。

**无线约定**

| 链路 | AP 端 | STA 端 | SSID | 信道 | 带宽 | 加密 |
|---|---|---|---|---|---|---|
| L1 | OW1 5G | OW2 5G | `RTC-LINK-5G` | 36 | VHT80 | WPA2-PSK |
| L2 | OW2 2.4G | OW3 2.4G | `RTC-LINK-24` | 6 | HT20 | WPA2-PSK |

- 密钥统一先用 `<LAB_WIFI_PASSWORD>`，后面可改；三台脚本里的 `KEY` 必须一致。
- 改信道时：5G 要同时改 `ow1.sh` 和 `ow2.sh` 的 `CH5`；2.4G 要同时改 `ow2.sh` 和 `ow3.sh` 的 `CH24`。
- 两跳用**不同频段**，避免 OW2 同一 radio 同时 STA+AP 的半双工问题。
- 5G 用 36；如果设备/固件不支持 36，改 149。2.4G 用 6；实验前先扫一下，选 1/6/11 里最干净的，但**同一组实验内固定不变**。
- **WDS/4addr 必须两端都开**：AP 端 `option wds '1'`，STA 端也 `option wds '1'`。只开一端 = 源 MAC 被改写或直接不通。
- 加密用 **WPA2-PSK (`psk2`)**，不要 WPA3/SAE；关闭 802.11w/PMF。WDS + SAE/PMF 在不少驱动上不工作。

---

## 2. 物理接线与上电顺序（2026-12-01 历史设计）

> 本节是历史 WDS 接线/上电流程；当前 T2 端口见 §0.0，不要按本节 `LAN1` 直接接线。

### 最终形态（2026-12-01 历史设计）

> 实际 T2 是 `笔记本—OW3 lan2—2.4G—OW2 lan2—OW1 lan2/lan3—Orin`；下面是历史 WDS 设计，不要照抄。

```
Orin ──网线── OW1 LAN1
OW1  ～～～ 5G ～～～  OW2
OW2  ～～～ 2.4G ～～～ OW3
OW3 LAN1 ──网线── 笔记本
```

- 三台都插原装电源，天线全部接好、竖直。
- OW1 和 OW2 之间尽量视距/少遮挡（5G）；OW2 和 OW3 之间 2.4G 可穿一堵墙。
- OW2 放中间；不要太靠近 OW1/OW3，否则两跳互相过强，后面做 OBSS 不好控制。
- **不要**把笔记本同时插到两台 OpenWrt 的 LAN 口（会形成二层环路）。
- **不要**把 WAN 口接到 LAN 口或另一台 LAN 口。
- 新链路调试时把旧 BPI-R4（`192.168.240.1`）断电或从该网段断开，避免旧 DHCP/ARP 干扰。

### 首次配置时的接线

三台默认管理地址都是 `192.168.1.1`，所以要**一台一台**来：

1. 只给 OW1 上电，笔记本网口接 **OW1 LAN1**，配置 OW1。
2. 拔下，接 **OW2 LAN1**，给 OW2 上电，配置 OW2。
3. 拔下，接 **OW3 LAN1**，给 OW3 上电，配置 OW3。
4. 最后按最终形态接线：Orin→OW1 LAN1，笔记本→OW3 LAN1。

> 初始化期间不要让两台未改地址的设备同时连在同一个二层域里，否则 `192.168.1.1` 冲突。

> **不要假设默认 IP 一定是 `192.168.1.1`。** 本次实测有一台 BPI-R4 的旧/出厂配置是
> `192.168.7.1/24`，DHCP 发 `192.168.7.221`。如果 `192.168.1.1` 不通，先在链路上抓
> DHCP/ARP，或用 `fleet/add_ow1_alias.ps1` 临时给笔记本加 `192.168.7.2/24` 再访问。
> 刷官方 24.10.0 并“不保留配置”后，才会回到标准 `192.168.1.1`。

---

## 3. 笔记本网口准备（Windows）

笔记本网口当前是 `192.168.240.2`（旧环境留下的）。新方案建议改成：

- `192.168.240.10/24`（实验网）
- 同时加一个 `192.168.1.2/24` 别名（初始化新设备用）
- **不设默认网关**，这样上网仍然走 Wi-Fi，`192.168.240.0/24` 和 `192.168.1.0/24` 走网线。

用管理员 PowerShell 运行：

```powershell
cd "D:\Desktop\RTC over Wi-Fi"
powershell -ExecutionPolicy Bypass -File .\fleet\Set-LabEthernet.ps1 -Mode Both
```

脚本会自动找 Realtek 有线网卡，设置两个地址、关闭 DHCP、把接口 metric 调低。恢复普通 DHCP：

```powershell
powershell -ExecutionPolicy Bypass -File .\fleet\Set-LabEthernet.ps1 -Mode Dhcp
```

检查：

```powershell
Get-NetIPAddress -InterfaceAlias "以太网" -AddressFamily IPv4 |
  Select-Object IPAddress,PrefixLength,InterfaceAlias
```

> 如果网卡别名不是“以太网”，加 `-InterfaceAlias "你的网卡名"`。
> 需要 Npcap（旧 demo 已装）。确认 `C:\Windows\System32\Npcap\wpcap.dll` 存在。

**为了时延测量干净，建议在设备管理器里对这块有线网卡做：**

- 关闭 **Energy Efficient Ethernet / Green Ethernet**；
- 关闭 **Interrupt Moderation**（或至少记录开关状态，实验内不要变）；
- **Jumbo Frame 关闭**，MTU 保持 1500；
- **Speed & Duplex** 固定 `1.0 Gbps Full Duplex`（如果对端也是 1G）；
- Windows 防火墙把该网口识别为 **Private**（脚本已尽量设置）。

---

## 4. 首次配置：一台一台来

### 4.1 生成 SSH key 和 inventory

```powershell
cd "D:\Desktop\RTC over Wi-Fi"
python .\fleet\fleet.py init-key
Copy-Item .\fleet\inventory.example.json .\fleet\inventory.json
notepad .\fleet\inventory.json
```

`inventory.json` 里填三台的最终地址和密码。默认示例已经按上表写好；只需要改 `default_password`。

> `inventory.json` 含密码，不要提交到 git；目录里已有 `.gitignore` 规则（如复制进仓库请确认）。

### 4.2 先探测设备（强烈建议）

只接 OW1 LAN1，确认能 ping 通 `192.168.1.1`：

```powershell
ping 192.168.1.1
python .\fleet\fleet.py discover --host ow1 --at 192.168.1.1 --password 你的密码
```

`discover` 会打印/保存：型号、OpenWrt 版本、radio 数量、每个 radio 的 band、LAN/WAN 端口、`iw phy` 能力。
**把这份输出发我**，我可以确认 5G 是否支持 ch36/VHT80、2.4G 是否支持 HT20，以及端口名。

> 如果设备还没有 root 密码：先用浏览器打开 `http://192.168.1.1`，在 LuCI 里设置 root 密码；或者直接用脚本：
>
> ```powershell
> python .\fleet\bootstrap_luci.py --host 192.168.1.1 --new-password <LAB_DEFAULT_PASSWORD>
> ```
>
> 新刷的 OpenWrt 常常是“LuCI 能进但 SSH 空密码被拒”。这个脚本会通过 LuCI 的
> `luci.setPassword` 设置 root 密码，然后测试 SSH。设置完再跑 `fleet.py apply`。

### 4.3 配置 OW1

笔记本接 OW1 LAN1，执行：

```powershell
python .\fleet\fleet.py apply ow1 --at 192.168.1.1 --password 你的密码 --reboot
```

它会：

- 上传 `configs/lib.sh` + `configs/ow1.sh` + 公钥；
- 设置 `br-lan=192.168.240.11`；
- 关闭 DHCP/DNS/odhcpd/firewall；
- 配置 5G AP `RTC-LINK-5G`，ch36/VHT80，**WDS=1**；
- 安装 SSH 公钥；
- 需要时重启，然后等 `192.168.240.11:22` 起来。

完成后：

```powershell
ssh root@192.168.240.11 "uci show wireless | grep -E 'ssid|mode|wds|channel|htmode'"
```

### 4.4 配置 OW2

拔笔记本，接 OW2 LAN1，给 OW2 上电（OW1 保持上电）：

```powershell
python .\fleet\fleet.py apply ow2 --at 192.168.1.1 --password 你的密码 --reboot
```

OW2 会：

- `br-lan=192.168.240.12`；
- 5G STA 连 `RTC-LINK-5G`（WDS=1）；
- 2.4G AP 发 `RTC-LINK-24`（WDS=1）；
- 两个无线接口都进 `br-lan`。

此时笔记本还接在 OW2 LAN1，应该能同时 ping 通：

```powershell
ping 192.168.240.12
ping 192.168.240.11
```

`ping .11` 通 = 5G WDS 这一跳成功。若 `.12` 通、`.11` 不通，看 OW2 的 5G STA 是否关联：

```powershell
ssh root@192.168.240.12 "iw dev; iw dev \$(iw dev | awk '/Interface/{print \$2; exit}') link"
```

### 4.5 配置 OW3

拔笔记本，接 OW3 LAN1，给 OW3 上电（OW1、OW2 保持上电）：

```powershell
python .\fleet\fleet.py apply ow3 --at 192.168.1.1 --password 你的密码 --reboot
```

OW3 会：

- `br-lan=192.168.240.13`；
- 2.4G STA 连 `RTC-LINK-24`（WDS=1）；
- 5G radio 先禁用（后面做 OBSS 干扰源时再开）。

此时从笔记本（仍接 OW3 LAN1）应该三台全通：

```powershell
ping 192.168.240.13
ping 192.168.240.12
ping 192.168.240.11
```

### 4.6 最终接线 + Orin 地址 + 批量验收

- Orin 网口 → OW1 LAN1。
- 笔记本网口 → OW3 LAN1。
- OW2 不接网线。

**Orin 配 `192.168.240.20/24`，不设默认网关**（这样 Orin 上网仍走它自己的 Wi-Fi/其它网卡）。

NetworkManager（Jetson 常见）：

```bash
# 先看连接名
nmcli connection show
# 假设有线连接名是 "Wired connection 1"，网卡是 eth0
sudo nmcli connection modify "Wired connection 1" \
  ipv4.method manual \
  ipv4.addresses 192.168.240.20/24 \
  ipv4.never-default yes
sudo nmcli connection up "Wired connection 1"
```

没有 NetworkManager 时：

```bash
sudo ip link set eth0 up
sudo ip addr add 192.168.240.20/24 dev eth0
```

确认：

```bash
ip -4 addr show eth0
ip route        # 不应出现 192.168.240.0/24 的默认路由
```

从笔记本：

```powershell
python .\fleet\fleet.py status
python .\fleet\fleet.py verify
```

`verify` 会打印三台的 `br-lan`、`iw dev`、`bridge link`、`bridge fdb`、STA 关联信息，以及从 OW3 ping `.11/.20/.10` 的结果。

> Orin 上要开 SSH（`sudo systemctl enable --now ssh`），否则 `fleet.py` 只能管三台 OpenWrt，管不到 Orin。Windows 防火墙可能挡住 OW3 发来的 ping，所以 `verify` 里 `.10` 不通不一定是链路问题；以 `.11/.12/.13/.20` 为准。

---

## 5. 关键配置原理（排错时看）

### 5.1 为什么必须 4addr/WDS

普通 Wi-Fi STA 模式是 **3 地址**：AP 会把源 MAC 改写成 STA 的 MAC。这样 Orin 看到的源 MAC 全是 OW1/OW2 的，回包也回不到笔记本，二层透明桥不成立。

4 地址模式（WDS）在 802.11 头里多带一个源/目的地址，**保留端到端 MAC**。所以：

- OW1 AP：`option wds '1'` → hostapd `wds_sta=1`，为 OW2 创建 `wlanX.sta1` 之类的 WDS 接口，并加入 `br-lan`。
- OW2 STA：`option wds '1'` → 用 4addr 关联。
- OW2 2.4G AP：`option wds '1'` → 为 OW3 创建 WDS 接口。
- OW3 STA：`option wds '1'`。

**两端都开**，缺一不可。

### 5.2 为什么关 DHCP/防火墙

- 三台同一网段，只靠静态地址；任何一台开 DHCP 都会和别的 DHCP 冲突，且会给 STA 接口发地址，污染实验。
- 防火墙对 IP 转发做过滤；虽然自定义 EtherType 是非 IP，默认能过，但为了排除变量，直接关掉。
- 同时关 `br_netfilter` 的 `bridge-nf-call-*`，避免桥接帧被 iptables/nftables 看到。
- 关 IPv6，减少 RA/ND 背景流量（延迟实验更干净）。

### 5.3 为什么 5G + 2.4G

OW2 只有一套 radio 时，不能同一频段同时做 STA 和 AP（半双工，且 mac80211 通常也不允许同 radio 的 STA+AP 同信道）。用 5G 做上行、2.4G 做下行，OW2 两块 radio 各司其职。

### 5.4 “AP 不修改”到底改了什么

- 没有改 OW1/OW2 的 EDCA、A-MPDU、TXQ、TC/HTB、驱动或固件。
- 只开了标准 802.11 的 **4addr/WDS**，这是透明桥接的必要模式，不是队列调度修改。
- OW2 不跑 NAT、不跑路由、不跑 DHCP、不跑防火墙；业务帧原样过桥。

---

## 6. 怎么验证 L2 真的通了

### 6.1 看桥表（最快）

在 OW2 上：

```sh
ssh root@192.168.240.12
bridge link show
bridge fdb show | grep -v "00:00:00:00:00:00"
```

期望：

- `br-lan` 的成员里有 5G STA 接口、2.4G AP 接口（以及它们的 WDS 子接口）。
- FDB 里能看到**笔记本的 MAC** 学在 2.4G 侧，**Orin 的 MAC** 学在 5G 侧。
- 如果 FDB 里只有 OW2 自己的 MAC，说明 4addr 没成立或端点是 3 地址。

### 6.2 看 WDS 接口

在 OW1：

```sh
iw dev
bridge link show
```

期望看到类似 `wlan0.sta1` / `phy0-ap0.sta1` 的 WDS 接口在 `br-lan` 里。没有 `.sta` 接口 = AP 端 `wds_sta` 没生效。

在 OW2/OW3：

```sh
iw dev
iw dev <sta_iface> link
iw dev <sta_iface> info
```

期望 `link` 里有 SSID、信号、bitrate；`info` 里 channel 与 AP 一致。

### 6.3 抓包看原始 MAC

在 OW2 上（需装 tcpdump）：

```sh
tcpdump -i br-lan -e -n ether proto 0x88b5 or ether proto 0x88b6
```

期望：

- 源 MAC 是**笔记本网卡 MAC**（`40:c2:ba:52:70:95`），目的 MAC 是 Orin 网卡 MAC。
- 不是 OW2/OW1 的 radio MAC。

如果源 MAC 被改写，说明某一跳还是 3 地址，回到 5.1 检查两端 `wds`。

> 新 OpenWrt 可能没装 tcpdump。有 WAN 上网时：`opkg update && opkg install tcpdump`；没有就先用 `bridge fdb` + 端点抓包。

### 6.4 用 L2 探针（推荐，不依赖业务代码）

`probe/` 下有两个脚本：

**Orin（Linux）起回声端：**

```bash
sudo python3 l2echo.py --iface eth0
```

**笔记本（Windows）发探针：**

```powershell
python .\probe\l2ping_win.py --dst-ip 192.168.240.20 --count 200 --interval 0.05
```

期望：0% 丢包，RTT p50 大约几毫秒到二十几毫秒（两跳 Wi-Fi + 桥）。这条通了，再上视频/问答业务。

> 先 `ping 192.168.240.20` 让 ARP 表有记录；或者直接 `--dst-mac <Orin MAC>`。
> 探针走 `0x88B5` 请求、`0x88B6` 回复，和正式协议同一组 EtherType。

---

## 7. SSH 自动化工具

### 7.1 命令

```powershell
cd "D:\Desktop\RTC over Wi-Fi"

# 三台状态（主机名/版本/地址/无线接口/uptime）
python .\fleet\fleet.py status

# 对一台或全部执行命令
python .\fleet\fleet.py exec --host ow2 --cmd "uci show wireless"
python .\fleet\fleet.py exec --all --cmd "logread | tail -20"

# 推文件（走 ssh cat，不依赖 sftp-server）
python .\fleet\fleet.py push ow2 .\somefile.bin /tmp/somefile.bin

# 重新下发某台配置
python .\fleet\fleet.py apply ow2

# 重启
python .\fleet\fleet.py reboot --host ow2
python .\fleet\fleet.py reboot --all

# 抓包 30 秒并拉回本地 captures/
python .\fleet\fleet.py capture ow2 --seconds 30

# 实验前静默（停 uhttpd/firewall/dnsmasq，Wi-Fi 省电关）
python .\fleet\fleet.py quiet --all on
python .\fleet\fleet.py quiet --all off

# 三台校时（从笔记本发 UTC）
python .\fleet\fleet.py sync-time
```

### 7.2 inventory 的 `via` 跳板

正常情况下同网段直连，不需要跳板。若某台防火墙/路由导致直连不通，可在 `inventory.json` 给该台加：

```json
"ow1": { "ip": "192.168.240.11", "via": "ow3" }
```

`fleet.py` 会先 SSH 到 OW3，再从 OW3 开 `direct-tcpip` 到 OW1。相当于 `ssh -J`。

### 7.3 为什么不用 scp/sftp

旧 BPI-R4 的 dropbear 没有 sftp-server，`scp` 要 `-O`。这里统一用：

```sh
ssh root@host "cat > /tmp/file"
```

不依赖 sftp，Windows/Linux 都一样。

---

## 8. OBSS 与“去掉传输层/网络层收益”的实验设计

### 8.1 先打通，再谈对比

第一阶段只验证：

1. 三台同网段互 ping；
2. 笔记本 SSH 直达三台；
3. `bridge fdb` 看到两端真实 MAC；
4. L2 探针 0 丢包；
5. 再跑现有视频/问答业务。

### 8.2 OBSS 干扰怎么造

“两段均为无线、干扰为 OBSS”意味着需要**同信道、重叠覆盖的另一个 BSS**，而不是简单加噪声。可用：

- **方案 A（推荐，先做单段）**：用一台额外 AP（旧 BPI-R4 或手机热点）放在**被干扰链路接收端**附近，同信道，跑固定 UDP 下行/上行负载。分别对 5G 段、2.4G 段做，再做两段同时。
- **方案 B（不用额外硬件）**：三台 OpenWrt 都有空闲 radio：
  - OW3 的 5G radio 可开 AP，同 ch36，给笔记本 Wi-Fi 连，制造 5G 段 OBSS；
  - OW1 的 2.4G radio 可开 AP，同 ch6，给 Orin Wi-Fi/手机连，制造 2.4G 段 OBSS。
  - 但 OW1/OW3 在链路两端，要保证干扰信号能覆盖到被干扰的接收端，否则只是“远处同频”，OBSS 能量不够。
- 干扰强度用位置/衰减器/`txpower` 调，记录在接收端的 RSSI（`iw dev ... station dump` 的 signal）和 CCA busy（`iwinfo ... survey` / `iw ... survey`）。
- 每个干扰档位固定：信道、带宽、干扰 AP 的 TX power、干扰流速率（如 20/50 Mbps UDP）、持续时间。

### 8.3 对比矩阵

同一拓扑、同一视频源、同一问题序列，只换承载方式：

| 组 | 承载 | 可靠性 | 说明 |
|---|---|---|---|
| A | `0x88B5/0x88B6` 自定义 L2 | 应用层 `ReliableBuffer` | 去掉 IP/UDP/TCP |
| B | UDP/IP + 同样的应用层可靠性 | 应用层 `ReliableBuffer` | 隔离“去掉 IP/UDP”的收益 |
| C | TCP/IP | TCP 自身重传 | 传统 RTC/HTTP 基线 |

指标：

- STA-TTFT、模型 TTFT、传输时延（`STA-TTFT − model TTFT`）；
- 视频帧端到端时延 p50/p95/p99、FPS、丢帧/重传/补救率；
- 问答首答时延、答案完整率；
- 空口侧：MCS/bitrate、重传率、CCA busy、RSSI；
- 每档 OBSS 负载（0/20/50 Mbps）× 每组 × 3 轮，取中位数。

> 预期要如实写：1500 B 帧下，去掉 IP/UDP/TCP 头的**带宽收益只有约 3%**；真正的收益在**尾时延、无 TCP 拥塞控制/RTO、无 IP 队列耦合、可控重传**。报告里要把“头部开销”和“排队/恢复行为”分开说。

### 8.4 业务代码的角色互换（下一步）

当前仓库是：

- `video_tx.py`：Linux AF_PACKET 发送（原树莓派）；
- `video_rx_web.py`：Windows Npcap 接收 + Ollama + 网页（原笔记本）。

新场景正好反过来：

- **笔记本（Windows）发视频/问题**；
- **Orin（Linux）收视频、跑 VLM、回答案**。

所以链路打通后还需要一次代码适配：

1. 把发送端搬到 Windows：用现成的 `fast_tx.PcapTx` 发包，ACK 接收用 `PcapRx`；
2. 把接收端搬到 Linux/Orin：把 `PcapRx` 换成 `AF_PACKET` 收包（或新增 `af_packet_rx.py`），Ollama 仍在 Orin 本地；
3. 网页可以跑在 Orin `:8080`，笔记本浏览器访问 `http://192.168.240.20:8080/`；发送控制再做一层（本机小控制页或 SSH 拉起）。

这一步不影响现在的网络配置；先用 L2 探针把链路验收，再改业务代码。

---

## 9. 常见坑

| 现象 | 可能原因 | 处理 |
|---|---|---|
| 三台都 ping 不通 | 三台都还是 `192.168.1.1`，IP 冲突 | 一台一台初始化，改完地址再接下一台 |
| `.12` 通、`.11` 不通 | 5G WDS 没关联/只开了一端 wds | 两端 `option wds '1'`；看 OW1 `iw dev` 有没有 `.sta1`；看 OW2 `iw dev <sta> link` |
| `.13` 通、`.12` 不通 | 2.4G WDS 没关联 | 同上，检查 OW2 AP 与 OW3 STA 两端 wds、SSID、key、channel |
| SSH 能通但业务帧不通 | 防火墙/桥过滤；或 4addr 没成立 | 关 firewall、`bridge-nf-call-*`；`tcpdump -i br-lan -e` 看源 MAC |
| 源 MAC 被改写 | 某一跳是 3 地址 | 两端都开 wds；确认 AP 端出现 `.sta` 接口 |
| 5G AP 起不来 | 设备不支持 ch36/VHT80 | `discover` 看 `iw phy`；改 ch149 或 HT80/VHT40 |
| 2.4G 很慢/丢包 | 信道拥挤、OBSS、 legacy 速率 | 换 1/6/11 中干净信道；固定带宽；实验时记录 CCA |
| 笔记本 ping 不通但 Wi-Fi 正常 | 网口没有 `192.168.240.10` 或有旧 `.2` | 跑 `Set-LabEthernet.ps1 -Mode Both`；检查是否被防火墙判为公用网络 |
| `tcpdump: not found` | OpenWrt 没装 | 有 WAN 时 `opkg install tcpdump`；否则用端点抓包 + `bridge fdb` |
| WDS 关联不上 | WPA3/SAE/PMF | 改 `psk2`，`ieee80211w=0` |
| 改了配置后失联 | IP 变了/无线没起来 | 笔记本直接接该台 LAN1，用新地址或 `192.168.1.1` 救回；脚本有 `.bak` 备份 |
| 1500 B 帧发不出 | 应用发了 1500 payload + 14 头 | 保持**整帧 1500 B**（含以太头），与旧 demo 一致 |

### 救砖/回滚

每台脚本执行前会把 `/etc/config/{network,wireless,dhcp,firewall,system}` 备份为 `*.YYYYmmdd-HHMMSS.bak`。失联时接 LAN1，SSH 上去：

```sh
ls /etc/config/*.bak
cp /etc/config/network.20261201-120000.bak /etc/config/network
cp /etc/config/wireless.20261201-120000.bak /etc/config/wireless
reboot
```

或者用 OpenWrt failsafe（上电时按住 reset，网口设 `192.168.1.2`，`telnet 192.168.1.1`）。

---

## 10. 我需要你确认的信息

为了把脚本从“通用模板”改成“你这三台一定能用”，请给我：

1. 三台 OpenWrt 的**型号**（或照片/`ubus call system board` 输出）；
2. OpenWrt **版本**（`cat /etc/openwrt_release`）；
3. 每台是否**双频**（2.4G + 5G 各一个 radio），5G 是否支持 ch36/VHT80；
4. 当前 LAN 地址、root 密码（或先设成临时密码）；
5. Orin 的**有线网口名**（`ip link`）、是否有 Wi-Fi、Ollama 是否已装；
6. 笔记本是否按图走**网线**，还是确实想 Wi-Fi 连 OW3。

接好第一台后，直接运行：

```powershell
python .\fleet\fleet.py discover --host ow1 --at 192.168.1.1 --password 你的密码
```

把输出贴给我，我就能把三台的 radio/信道/带宽/端口名全部对齐，并继续做 SSH 批量下发和 L2 验收。
