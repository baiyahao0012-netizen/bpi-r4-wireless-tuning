# EXP-2026-12-01-KERNEL：OW3/OW1 wifi_dscp RTC 扩展与移植

> **拓扑标签：T1 两跳（OW3→OW2 2.4G，OW2→OW1 5G）。** 本实验验证的是内核 tracepoint 能力，不是 T2 单跳数据路径。OW1 5G ACK 在 T1 是回答下行第一跳，不是末跳。详见 [../11_topology_correction.md](../11_topology_correction.md)。

## 1. 实验目的

让 OW3（终端 STA）和 OW1（5G AP）能输出 RTC 帧的逐帧 ENQ/DEQ/ACK/RX 事件，并带上 32-bit tag、dropped、retry、ts_real，供应用层重传状态机使用。

## 2. 实验假设

mac80211 `wifi_dscp` 已能匹配 IPv4 DSCP；扩展 EtherType 0x88B5/6/7/8 和 tag 后，可在不改 OW2 的前提下得到端侧 MAC 反馈。

## 3. 拓扑

OW3 STA 2.4G ↔ OW2 AP；OW1 5G AP ↔ OW2 5G STA；OW1 有线 ↔ Orin。OW2 不修改。

## 4. 设备与环境

- OW1/OW3：BPI-R4，OpenWrt 24.10，6.6.73，mt7996e；
- OW3 合并内核 `mac80211.ko` md5 `f452c68ca1085362cf3b8b1dacc8b9f3`；
- OW1 克隆 OW3 FIT + `/lib/modules/6.6.73`；
- 构建：OpenWrt SDK backports-6.12.6。

## 5. 实验配置/执行

- `fleet/apply_rtc_feedback.py` 修改 `ieee80211_i.h`、`trace.h`、`tx.c`、`rx.c`、`status.c`；
- `make package/kernel/mac80211/clean/prepare/compile`；
- OW3 部署新模块；OW1 写 FIT + 全量模块；
- `echo 1 > events/mac80211/wifi_dscp/enable`；
- `rtc_fb_agent` 读 trace_pipe。

## 6. 实际过程

- 第一次编译在 `status.c` 因 `misleading-indentation` 失败，修正后 19:21 产出；
- OW1 首次重启因官方模块 0x280 与合并内核 0x480 不匹配，复制 OW3 全量模块后恢复；
- OW1 5G ACK 通过 agent 到达 Orin。

## 7. 原始证据

- `docs/OW1_MERGED_KERNEL_PORT.md`
- `docs/IMPLEMENTATION_PLAN_FEEDBACK.md` §14
- `fleet/apply_rtc_feedback.py`
- WSL `/root/mac80211_build_rtc2.log`
- 备份 `backups/ow1_fit_20261201.bin`、`ow3_fit_20261201.bin`、`ow3_modules_20261201.tar.gz`（Git 忽略）

## 8. 结果

- OW3/OW1 `wifi_dscp/format` 含 `tag/dropped/ts_real`；
- l2ping 验证 ENQ/ACK/RX，tag 关联正常；
- OW1 5G ACK `{"event":"mac5g","qid":5,"seq":0,"acked":1,"retry":0}`；
- 361 patch 文件未生成（构建清理删了 `.rtc_bak`），以脚本为可复现源。

## 9. 结论

**已完成且已验证**；但 patch 文件缺失，复现必须保留 `apply_rtc_feedback.py`。

## 10. 问题/后续

- 固件内部逐次重传时间线仍不可见；
- 需要把 OW3 事件正式接入视频/文本状态机（已部分完成）。
