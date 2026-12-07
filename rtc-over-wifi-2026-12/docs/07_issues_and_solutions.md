# 07 问题与解决

**最后更新：2026-12-07**

## 1. 动态 FEC 自激（未完全解决）

**现象**：真机动态 FEC 在 1 s 内 `fec_rate=1.0`，25 s 发 13,401 个 FEC，只恢复 95 缺片；626 帧仅 84 完成。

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

TX 恢复 114.7–143.3 Mbps。注意：这是固定 MCS，不是生产级自适应策略；长跑/换环境需重新确认稳定性。

## 3. OW1 策略路由丢失，上行全压一个 STA

**现象**：OW1 `.150/.154/.157` 无 `ip rule`；`192.168.2.0/24` 只指向 `sta7`，1.2 Mbps 背景上行全走一个 6 Mbps STA，OW2 CCA 86.3%。

**处理**：`fleet/ow1_obss_policy.sh` 恢复 table 200/204/207。OW2 CCA 降到 74.9%，30 s 视频完成率提升。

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

**处理**：设计 `rtc_fb_agent --role ow2_ap` + OW2 合并内核/tracepoint；代码已完成，**尚未在 OW2 真机部署验证**。不做 AP 队列/EDCA/AI-first 调度。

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

**状态**：OW2 是 4addr AP/VLAN，station dump 不按预期返回；OW1 只有 `.150/.154/.157` 可用。属于测试床限制，未完全 root-cause。不要在报告中把 OW1 的 7 个 vif 都当作可用。

## 13. OBSS 信道文档不一致

**现象**：旧 `OBSS_OW4.md` 写 ch6；2026-12-07 实测 OW4/OW2 为 ch11。

**处理**：以实测为准；文档已注明。若切换信道，必须重新标定 0.03×。

## 14. 历史结果无法完全复现

- 旧 0.03× 16.95 fps 是 3 STA/200 ms/无 FEC；
- 新协议 0.03× 17.88 是 4 STA/100 ms/固定 10+1 的短测；
- 本次 100 题全程 12.19 fps，与 30 s 冒烟 17.9 fps 不同，说明长跑工作点不稳定；
- 这些不能混成“同一 0.03× 结果”。

## 15. 失败但有价值的实验

- 动态 FEC 40/243 帧、4805 FEC（旧报告）与本次 84/626、13401 FEC 都保留；
- 模型名 404 导致的 65 题空回答保留为失败记录，不纳入最终准确率；
- 仅策略路由/MCS9 无 EDCA 的 111/751 保留为消融对照。
