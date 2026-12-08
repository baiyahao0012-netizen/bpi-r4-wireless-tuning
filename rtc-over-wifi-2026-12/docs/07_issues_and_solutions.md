# 07 问题与解决

**最后更新：2026-12-07**

## 1. 动态 FEC 自激（未完全解决；T1 两跳历史）

**现象**：T1 真机动态 FEC 在 1 s 内 `fec_rate=1.0`，25 s 发 13,401 个 FEC，只恢复 95 缺片；626 帧仅 84 完成。机制结论仍成立，具体数字需在 T2 复测。

**根因**：

1. `_filtered_loss()` 用应用层缺片率 + 10 s 窗口取 max；
2. `fec_rate=1.0` 时 `count=group`，100% 开销；
3. 同一 XOR 的多个副本只能补 1 个缺片；
4. 2.4G/1500B/100ms 空口余量小，形成正反馈。

**当前处理**：改用固定 10+1（`--fixed-fec`），已验证 626/626、0 dropped。**动态 FEC 仍未修**，见 [09_todo.md](09_todo.md)。

## 2. OW3 主链路 TX 只有 6 Mbps

**现象**：`iw dev phy0.0-sta0 link` 显示 RX 114.7 Mbps、TX 6.0 Mbps；6 Mbps 视频上行自堵，视频完成率低。

**根因**：2.4G rate control 在 OBSS/负载下掉到最低档，形成“速率低→排队/丢包→更低”的循环。

**处理**：`fleet/ow3_main_rate.sh`：

```sh
iw dev phy0.0-sta0 set bitrates eht-mcs-2.4 9
```

TX 恢复 114.7–143.3 Mbps。注意：这是固定 MCS，不是生产级自适应策略；长跑/换环境需重新确认稳定性。**T2 默认基线应先不固定 MCS9，再单独做 MCS9 消融**；不要把它当 T2 的默认配置。

## 3. OW1 策略路由丢失，上行全压一个 STA

**现象**：OW1 `.150/.154/.157` 无 `ip rule`；`192.168.2.0/24` 只指向 `sta7`，1.2 Mbps 背景上行全走一个 6 Mbps STA，OW2 CCA 86.3%。

**处理**：`fleet/ow1_obss_policy.sh` 恢复 table 200/204/207。OW2 CCA 降到 74.9%，30 s 视频完成率提升。**注意**：它只影响 OW1 的 OBSS STA `.150/.154/.157`，不是 RTC 数据路径的路由修复。

**注意**：该策略路由默认未持久化；`obss_flows.py` 现在在 `start()` 里自动恢复。

## 4. 视频默认 BE，和 OBSS 同队

**现象**：无 EDCA 映射时，0x88B5 视频与背景 BE 竞争；30 s 只有 111/751。

**处理**：`fleet/ow3_edca.sh apply lan2`：

```text
0x88B5 → TID5/VI
0x88B6 → TID4/VI
0x88B7/0x88B8 → TID6/VO
```

30 s 提升到 538/751（17.9 fps）。但 `tc -s filter` 的 `Sent` 计数仍为 0，说明计数/挂载点可能不在统计路径；**EDCA 是否在所有帧上生效仍需进一步确认**，不能只凭 30 s 结果断言。

## 5. 网关模型名 404，回答全空

**现象**：100 题（实际跑到 65 题）回答全空，`chunks=0`。

**根因**：网关默认 `qwen3-vl-2b-instruct`，Orin vLLM 实际 `qwen2.5-vl-3b-instruct`；404 JSON 不以 `data:` 开头，流式解析直接跳过。

**处理**：默认模型改为 `qwen2.5-vl-3b-instruct`；`resp.status_code != 200` 打印并写 `vllm_error`。30 s 冒烟回答正常。

## 6. OW2 官方固件没有 AP 侧 MAC 事件

**现象**：OW2 是不可改 AP；文本下行无法使用 `AckedMpdu/MacTxDrop/DroppedMpdu`；只能应用 ACK/RTO。

**处理**：设计 `rtc_fb_agent --role ow2_ap` + OW2 合并内核/tracepoint；代码已完成，**尚未在 OW2 真机部署验证**。不做 AP 队列/EDCA/AI-first 调度。**拓扑注意**：OW2 2.4G AP 是 T2 回答下行的最后一跳；OW1 5G AP 在 T1 只是第一跳，不能替代 OW2 的末跳反馈。

## 7. 2296 B L2 不可达

**现象**：以太网 1500 MTU，OW2 桥接；2296 B 不能直接发。

**处理/状态**：新增 `--vid-payload 2246 --no-fec` 和 `l2_echo_orin.py`/`l2_mtu_test.py` 作为精确测试工具；**尚未做全链路 jumbo 实测**。即使 jumbo 打通，2.4G/4 STA 与仿真 5G/18 STA 仍不可直接比。

## 8. FEC 帧正好 1500 B

**现象/验证**：28×1400 B 分片时，`P.fec_packet` 为 1500 B（14+18+12+56+1400），刚好不超 MTU；单缺片可恢复，双缺片不能。见 `test_fec.py`。

## 9. `udp_rate -n` 把 0.03× 打翻倍

**现象**：重建的 OBSS 工具把 `-n 2` 实现成“每周期 2 包、间隔不变”，实际速率翻倍；0.03× 变成约 2.5–2.7 Mbps。

**处理**：`obss_tools.c` 改为 `interval = PKT*n*8/(mbps*1e6)`；重建/部署后实际 offered 约 1.5 Mbps。**这是排查中的重要坑**。

## 10. OW1/OW4 的 `/tmp/udp_rate` 等在重启后丢失

**现象**：`obss_flows.py start` 报 `can't execute /tmp/udp_rate`。

**处理**：`obss_tools.c` + `build_obss_tools.sh` 重新交叉编译，`deploy_obss_tools.py` 部署 OW1/OW4。二进制在 `backups/`（Git 忽略），源码已纳入 Git。

## 11. Orin 有线 SSH 异常

**现象**：`ssh root@192.168.240.20` 出现 banner/认证异常；Orin 的 vLLM/网关仍正常。

**处理**：从笔记本走 `ssh root@192.168.3.203`（Orin Wi-Fi），再用 `--iface eno1` 访问数据面。已在 [02_environment.md](02_environment.md) 记录。

## 12. OW2/OW3 station dump 不可用

**现象**：OW2 `phy0.0-ap0 station dump` 无输出；OW3 的 7 个 vif 中只有 3 个能稳定单播。

**状态**：OW2 是 4addr AP/VLAN，station dump 不按预期返回；OW1 实际使用 `.150/.154/.157`（sta0/4/7），另有 sta5/6 关联但未用于 OBSS 流。属于测试床限制，未完全 root-cause。不要在报告中把 OW1 的 7 个 vif 都当作可用。

## 13. OBSS 信道文档不一致

**现象**：旧 `OBSS_OW4.md` 写 ch6；2026-12-07 实测 OW4/OW2 为 ch11。

**处理**：以实测为准；文档已注明。若切换信道，必须重新标定 0.03×。

## 14. 历史结果无法完全复现

- 旧 0.03× 16.95 fps 是 3 STA/200 ms/无 FEC，拓扑待核实；
- 新协议 0.03× 17.88/17.9 是 T1 两跳、4 STA/100 ms/固定 10+1 的 30 s 客户端 ACK；
- 本次 100 题 T1 两跳全程 12.19 fps 是网关完成，与 30 s 的客户端 ACK 17.9 不是同一指标；
- 这些不能混成“同一 0.03× 结果”，也不能当 T2 单跳基线。

## 15. 失败但有价值的实验

- 动态 FEC 40/243 帧、4805 FEC（旧报告）与本次 84/626、13401 FEC 都保留；
- 模型名 404 导致的 65 题空回答保留为失败记录，不纳入最终准确率；
- 仅策略路由/MCS9 无 EDCA 的 111/751 保留为消融对照。

## 16. 拓扑错接：T1 两跳 + OW4 LAN 桥接（2026-12-07 纠错）

**现象**：

- 文档把“笔记本—OW3—2.4G—OW2—5G—OW1—有线—Orin”写成当前单跳；
- 实际审计发现 OW2 `lan3` 无载波、OW2 用 5G STA 回 OW1；
- 审计时 OW1 `lan2` 接的是 OW4 `lan3`，不是 OW2；OW4 的 `br-lan` 被桥进 RTC `br-lan`；
- 归档 30 s/500 s/100 题数据是在这个 T1 两跳拓扑上跑的。

**证据**：

- OW2 `lan3` `carrier=0`、`speed=-1`、rx/tx 0；OW2 5G STA 已连 OW1 1300 Mbps；
- OW1 `lan2` `brctl showmacs` 学到 OW4 `br-lan` MAC `aa:3b:72:cc:92:08`；
- OW4 `lan3` `carrier=1`，OW4 `br-lan` 学到 OW1/OW3/Orin/OW2 的 MAC；
- 当前 T2 已改为 OW2 `lan2` 接 OW1 `lan2`，OW4 `lan3` 无载波。

**根因**：文档把“设计目标/历史接线”当成“当前实测”，没有在每次实验前记录 `carrier`/`brctl showmacs`；OW4 的管理接线被误当成 RTC 数据接线。

**处理**：

- 新建 [11_topology_correction.md](11_topology_correction.md)，区分 T2/T1/T0；
- 修正 00/01/02/05/06/10/README/README_NETWORK/experiments；
- 归档数据统一标 T1，不再当单跳结论；
- 新增 `AGENTS.md` 和 `docs/12_topology_correction_prompt.md` 防止复发。

**状态**：T2 拓扑已确认；T2 基线尚未重跑。T1 的逐次 OW4 有线桥接状态仍待核实。

## 17. MAC 反馈在归档长跑中未生效

**现象**：

- `obss003_full_100.json`：`video_mac_acked=0`、`video_mac_failed=0`、`video_mac_dropped=0`、`video_mac_retx_frags=0`；
- `full100_gw.jsonl`：没有 `ap_mac`、`mac5g` 事件；
- 只有 `0x88B7` 位图、`FrameAck`、应用 ACK/RTO 在工作。

**影响**：

- 归档 100 题结果不能用来证明“MAC 快路径/两级 ACK 提升了长跑性能”；
- `test_ap_feedback.py`/`test_video_mac_feedback.py` 是离线单元测试，不是真机链路；
- OW2 AP 反馈仍未部署；OW1 5G ACK 在 T1 只是第一跳，不是末跳。

**下一步**：

- 先确认 OW3 `rtc_fb_agent` 是否启动、UDP 9999 是否可达、`wifi_dscp` 是否触发；
- 再在 T2 上做“开/关 MAC 反馈”的同条件 A/B；
- OW2 AP 反馈需要合并内核/模块，单独验证，不能和 T1 的 OW1 5G ACK 混为一谈。

## 18. T2 双路径环路与 OW3 6 Mbps 降档（2026-12-07）

**现象**：OW2 `lan2` 有线接通后，OW2 的 5G STA（`phy0.1-sta0`）仍在 `br-lan`，与有线形成二层环；`ping` 出现 `+1 duplicates`。同期 OW3 TX 只有 6.0 Mbps。

**处理**：OW2 执行 `brctl delif br-lan phy0.1-sta0`（5G STA 仍关联但不桥接）。之后 Orin→OW2 200×1400 B **0% 丢包、无重复**，RTT 0.057/0.565/0.760 ms；OW3 TX 恢复到 **154.8 Mbps（EHT-MCS6 NSS2）**。

**结论**：6 Mbps 降档与“有线+5G 双路径环路”高度相关（修复后立即恢复）；**尚未用 30 s/500 s 长跑复测**，不能写成已完全证明。

## 19. 网关位图 `ack_rounds` 计数器从未自增

**现象**：`st["ack_rounds"]` 只初始化/读取，从未 `+=1`；网关位图“≤3 轮”上限实际失效，只受 100 ms deadline 约束。

**处理**：`_send_video_ack_locked()` 在非 final 且 `count_round=True` 时自增；客户端 bitmap-request 的即时回应不计轮数。真机快测：3 轮封顶、100 ms 过期正常。

## 20. `trace_pipe` 单读者与 agent 残留

**现象**：重复启动 agent 报 `trace_pipe: Resource busy`；旧 agent 阻塞在 `fgets` 时 `SIGTERM` 不退出，覆盖二进制报 `Text file busy`。

**处理**：每次测试前用 `comm` 精确匹配并 `kill -9`：`for p in /proc/[0-9]*; do [ "$(cat $p/comm)" = rtc_fb_agent ] && kill -9 ${p#/proc/}; done`；测试后 `echo 0 > .../wifi_dscp/enable`。agent 心跳改用独立 pthread，主循环恢复阻塞 `fgets`（select/`_IONBF` 组合在 trace_pipe 上不可靠）。

## 21. agent UDP 目标必须写 Orin 数据面

**现象**：agent 写 `--dest 192.168.3.203:9997`（Orin 管理 Wi-Fi）时，OW3 无路由，监听端 0 事件；心跳也没有。

**处理**：改为 `--dest 192.168.240.20:9997`（Orin eno1）。OW3→Orin 数据面 ping 0% 丢包（RTT≈11 ms）。

## 22. 回答重复：9 次发送、OW3 收到 18 帧（待修）

**现象**：T2 完成测试中，网关 `ReliableBuffer` ledger 明确 `attempts=9`（首发+8 次重发）、Orin eno1 tcpdump 只有 9 个回答；但 OW3 的文本客户端收到 **18 个同源/同目的/同长度** 回答帧，成对出现（间隔 2–100 ms）。已排除多网关实例（进程数=1、`gateway on` 只有 1 条）。

**怀疑**：OW2 的 AP/VLAN（`phy0.0-ap0.sta1`，4addr on）与父 AP 的桥接/回声导致同一帧被送两次；OW3 agent 也观察到自己发出的视频分片出现 RX 事件，支持“AP 侧回声”判断。

**影响**：应用层按 `(qid, seq)` 去重，不会改变答案正确性；但浪费空口/触发多余 ACK，且会干扰事件计数。

**下一步**：需要改 OW2 的 AP/VLAN/4addr 配置（或改用普通 AP 模式）后复测；当前不把 18 当协议重传，也不据此算重传率。0x88b6/type=2 变体帧与本问题很可能同源。

## 23. 模型名现状与目标不一致

**现象**：用户要求服务器模型为 `Qwen/Qwen3-VL-2B-Instruct`；2026-12-07 实测 vLLM `/v1/models` 仍返回 `qwen2.5-vl-3b-instruct`。

**处理**：网关默认改为 `Qwen/Qwen3-VL-2B-Instruct`，并在启动时查询 `/v1/models`，不匹配时打印 `WARNING`。**切换 vLLM 模型并重启后**再做真实客户端 E2E；否则会 404。

## 24. OW2 合并内核/AP 反馈真机部署（2026-12-07，已完成）

**操作**：

- OW2 备份：FIT `/overlay/rtc_backup_20261207/ow2_fit_backup.bin`（md5 `3c5442cc…`）、
  `/etc`、官方模块 tar；另存 `D:\Download\ow2_*_20261207.*`；
- 写入 OW3 合并 FIT（md5 `478d3eae…`）到 `/dev/mmcblk0p7`，回读校验一致；
- 解压 OW3 合并模块，`mac80211.ko` md5 `f452c68c…`；
- `ubus call system reboot` 重启（`reboot` 命令报 I/O error，ubus 正常）。

**验证**：

- `uname -a` = `6.6.73 #2 SMP Mon Nov 2 19:32:30 CST 2026`；
- `wifi_dscp` tracepoint 存在，字段齐全；
- `rtc_fb_agent --role ow2_ap --dest 192.168.240.20:9998 --filter1 ans`：
  9 个回答产生 18 个 `ap_mac` ACK 事件（见问题 22 的 4addr 回声），
  事件带 `queue_ms/ack_ms/retry`；网关 `ap_mac_acked=18`、`fb_dropped=0`、
  心跳 18。**AP 反馈链路已打通**。

**重启后注意事项**：

- OW2 时钟重置为 2025-02-06（与 Orin 差约 669 天）；已手动 `date -s` 同步，
  NTP 默认关闭；`fb_receiver` 已关闭跨主机过期过滤（`max_age_ms=0`），
  去重仍靠 seq。
- OW2 的 5G STA 重启后按配置重新进入 `br-lan`，与 lan2 有线再次成环；
  已再次 `brctl delif br-lan phy0.1-sta0`。**重启后必须检查**；尚未持久化。
- preflight 现在检查 OW2 时钟；OW2 合并内核需 `--allow-ow2-merged`。

## 25. AP/VLAN 4addr 回声：尝试修复但需架构调整（2026-12-08 已定位，非 4addr 回声）

> **2026-12-08 更新**：探点实测证明"每帧 2×"不是 4addr 协议回声，而是 OW3 桥对桥后
> MAC（40:c2）FDB 过期后的**未知单播泛洪回灌空口**；OW2 入口过滤挡住二次回弹。
> 两组对照见 [experiments/EXP-2026-12-08-FLOOD-ECHO.md](experiments/EXP-2026-12-FLOOD-ECHO.md)。
> 当前稳定 T2 下 ENQ:发送 = 1:1，无 2×；真实客户端持续流量下不会发生。残留风险是
> OW2 br-lan 的 ap0+ap0.sta1 双端口结构，后续可评估移出父口。以下为原始记录。


- OW3 STA 与 OW2 AP/VLAN 均 `4addr: on`，OW3 站点挂在 `phy0.0-ap0.sta1`；
- 移除 AP/VLAN 会断 OW3；移除普通 AP 后重复仍在；
- 桥级 `nft` hairpin 过滤因接口名解析失败未生效（未继续）；
- OW3 关 4addr 试验：12 s 内到 Orin 不通，自动回退；4addr 是 OW3 多 MAC 桥接的必需项；
- **结论**：9 次发送仍产生 18 个 AP TX ACK/18 帧到达 OW3；应用层 `(qid,seq)` 去重可吸收，
  但空口开销翻倍。根治需要重构 OW3/OW2 的 4addr/WDS 桥接方式（非参数级修改），
  暂不作为本轮改动。

## 26. qdisc / MAC 队列丢包可观测性审计（2026-12-07）

**实测**：

- OW3 `br-lan`/`lan2`/`phy0.0-sta0` = `noqueue`（`lan2` 另有 ingress）；
  OW2/OW1 未安装 `tc`；Orin `eno1` = `mq` + `pfifo_fast`；
  **硬件上没有 tc=fq_codel**。
- mac80211 内部 AQM 是 fq_codel/AQL：
  - 全局 `/sys/kernel/debug/ieee80211/phy0/aqm`：
    OW2 `fq_overlimit=158539`、`fq_overmemory=158539`、`fq_collisions=1738801`
    （累计）；OW3 `fq_overlimit=82`；
  - 站点级 `/sys/kernel/debug/ieee80211/phy0/netdev:<if>/stations/<peer>/aqm`
    按 TID 给出 `drops/marks/overlimit/collisions/tx-bytes/tx-packets`；
    `mac_probe.py` 已加入 `ow2_aqm_*`/`ow3_aqm_*` 采样列。

**可观测性结论**：

| 层次 | 可得 | 粒度 |
|---|---|---|
| 逐帧 MAC 结果 | `wifi_dscp` `acked/retry/dropped` + tag | 逐帧（free_txskb/retry-limit 路径） |
| AQM/fq_codel 丢包 | `aqm` 全局/站点/TID 计数 | **聚合**，非逐包 |
| 队列时延 | ENQ/DEQ/ACK 时间戳 | 逐帧 |
| 逐次重传时间线 | 无（固件内部） | 只能 monitor 抓包 |

- 若报告需要“tc=fq_codel”，应写成 **mac80211 AQM fq_codel**，或另行在实验里给有线口
  挂 tc fq_codel（需先安装 tc），不能把 AP 的队列说成 tc fq_codel。
- 若必须逐包 AQM drop 事件，需要在 mac80211 fq_codel drop 路径加 tracepoint
  （新增内核补丁），当前不做。

**AP↔算力平台假设**：OW2↔OW1↔Orin 为有线 1GbE，实测 0% 丢包、
RTT 0.565–0.9 ms；分析上按**无损、零延时**处理，只关注 2.4G AP↔STA 与 AP 内部 AQM。

## 26c. mt7996 多 STA 数据面并发上限 ~3（2026-12-09）

**现象**：OW1 同一 5G radio 上多个 STA vif 挂 OW4 AP：3 个时全部数据面健康；
4 个时每次随机一个"半死"（`iw link` 显示 Connected、AP station dump 有该站，
但 AP 不回其 ARP，ssh/ping 均不可达）；8 个时关联全部成功但仅 ~3 个能通。
OW4 官方固件与合并固件表现相同（合并固件下曾出现一次 4/4 全通，但不稳定）。

**结论**：限制在 mt7996 同 radio 多 STA 的数据面（AP/STA 两侧同源固件），
不是"关联容量"（关联可到 8）、也不是 OpenWrt 版本。**可用并发 = 3**。

**处置**：OBSS 场景固定 3 个 OW1 STA（.150/.154/.157）+ 每 STA 多类流量近似
"多 STA、多业务"；笔记本 USB 作为可选第 4 个 STA（会挤占名额）。

## 26b. 5G 迁移中的运行时坑（2026-12-08/09）

- **OW4 `wifi up radio1` 后 192.168.2.1 消失**：官方固件上运行时重载无线（radio1 + 新 AP
  section）导致 netifd 无线重配失败——2.4G AP 的 beacon 仍在发（STA 仍显示 Connected），
  但 obss 网络接口丢失；`192.168.1.1` 有线管理与 LuCI 一直正常，SSH（dropbear）
  一度不响应。**断电重启后自愈**（配置本身正确）。教训：这类设备优先"改 uci + 重启"，
  避免运行时 `wifi up` 新频段 section。
- **OW1 netifd 多 STA 绑定错乱**：8 个同频 STA section 在 `wifi down/up` 后出现
  IP 绑错 vif/关联轮换。正确做法：只启用实验所需的 3 个 STA（`.150=obss_sta`、
  `.154=obss_sta5`、`.157=obss_sta8`——注意 IP 与 section 编号错位），其余禁用；
  并修掉 `obss_sta` 自动 MAC 与 `obss_sta2` 固定 MAC（52）的冲突。
- **OW4 5G AP 并发容量约 4 STA**：8 个 STA 时关联轮换，3 个稳定。
- **策略路由脚本必须动态解析设备名**：2.4G→5G 后 vif 名从 `phy0.0-sta*` 变
  `phy0.1-sta*`，`ow1_obss_policy.sh` 已改为按源地址查接口。

## 27. OW2 重启后 5G STA 回桥：环路风暴复发与持久化修复（2026-12-08）

**现象**：2026-12-08 为部署新 mac80211 重启 OW2 后，配置中
`wireless.rtc_sta5.network='lan'` 使 5G STA 再次桥进 `br-lan`；与 lan2 有线形成二层环路，
广播风暴压死 OW1/OW2 的 CPU：OW1 100% 丢包，OW2 只剩 3–5 s RTT 的 ICMP，SSH banner 无响应。

**恢复过程**：

1. 用户拔掉 OW1↔OW2 网线（环路只剩 5G 单路径）；
2. 从 sandbox 经 OW3 `ssh -W`（ProxyJump）进入 OW2（OW3 到 OW2 的 2.4G 链路始终稳定，
   信号 -36 dBm；直连 SSH 因 RTT 太长在 banner 阶段超时）；
3. OW2 执行 `brctl delif br-lan phy0.1-sta0`，并 `date -s` 校准时钟；
4. `uci delete wireless.rtc_sta5.network && uci commit wireless` **持久化**（重启不再回桥，
   STA 仍可关联但不进 bridge）；
5. 用户插回网线，环路不再复发；Orin→OW1 0.98 ms、OW2 0.82 ms。

**经验**：

- `ssh -o ConnectTimeout` 在 OpenWrt 的 dropbear 客户端（`/usr/bin/ssh`）上不生效；
  跨 OW3 跳转要用 sandbox 侧 OpenSSH 的 `ProxyCommand="ssh -W %h:%p"`。
- `pkill -f <pattern>` 会匹配到 ssh 会话自身的命令行把 shell 杀掉；用 `pkill -x` 或按 PID。
- 后台任务在非交互 shell 中继承 `SIGINT=SIG_IGN`（`nohup`/`&` 同样），
  需要前台 + `timeout -s INT` 才能拿到 Python 的 KeyboardInterrupt 统计输出。
- OW2 的 `nohup` 不存在，用 `setsid` 守护。

## 28. mac80211 定制模块构建坑（2026-12-08）

详见 [13_ow2_mac80211_build.md](13_ow2_mac80211_build.md)。要点：

- SDK 的 `CONFIG_AUTOREMOVE` 会在 compile 后清空 backports 源码树，构建必须带 `CONFIG_AUTOREMOVE=`；
- `package/kernel/mac80211/Makefile` 不清空 `PKG_DRIVERS`、不注释驱动 `.mk` include 与
  `WL_MEDIATEK/WL_TI`，prepare/compile 会下载并编译全部无关驱动；
- SDK 内核树无 Kconfig（不能 syncconfig），tracing 配置需手工生成 `autoconf.h`/`auto.conf`
  （auto.conf 字符串不带引号）；否则 `struct module` 0x280 ≠ 板端 0x480，模块无法加载；
- SDK `Module.symvers` 缺 tracing 符号，链接需 `KBUILD_MODPOST_WARN=1`（板端内核实际导出，
  新模块未定义符号集合与 f452 完全一致）；
- `-Werror=misleading-indentation`：`apply_rtc_feedback.py` 插入块必须整体缩进（已修 `ind1()`）；
- `MS2TIME()` 结果是 `long`，与 `codel_time_t(u32)` 的 `typecheck` 冲突，需显式 cast；
- 旧版 `apply_rtc_feedback.py` 的正则 `.*?` 可能从 ENQ trace 块一路吞到 DEQ 锚点（删掉整个
  `ieee80211_tx_dequeue`）；已重写为精确起止 + 4 KB 跨度上限的 `replace_block()`。
