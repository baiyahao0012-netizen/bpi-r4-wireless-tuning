# EXP-2026-12-07-FEC-DYNAMIC：动态 FEC 自激复测

> **拓扑标签：T1 两跳历史，不是 T2 单跳。** 本实验在 `OW3→OW2 2.4G，OW2→OW1 5G` 上完成；OW2 `lan3` 未接。机制结论可保留，具体数字需在 T2 复测。详见 [../11_topology_correction.md](../11_topology_correction.md)。

## 1. 目的

复测仿真完整 `WebRTCAdaptivePolicy` 动态 FEC 在真机 2.4G/1500B/100 ms 下是否仍自激。

## 2. 假设

应用层缺片率 + 10 s max 滤波 + 同一 XOR 多副本，会把 `fec_rate` 推到 1.0 并压垮空口。

## 3. 拓扑

**T1 两跳**：笔记本—OW3 2.4G—OW2—5G—OW1—Orin；OW2 `lan3` 未接；未启动 9 类 OBSS 背景流；固定 10+1 对照另见 EXP-FIXED。

## 4. 设备/配置

- 720p25/6 Mbps，100 ms，默认动态 FEC，25 s；
- 客户端 `rtc_camera_client.py`；
- 网关 `rtc_gateway_orin.py`，Orin eno1；vLLM 正常。

## 5. 执行

```sh
python fleet/rtc_camera_client.py --video ... --duration 25 --no-preview \
  --target-bitrate 6000 --label fec_selfexcitation_dynamic \
  --output D:\Desktop\RTC over Wi-Fi\fec_selfexcitation_dynamic.json
```

## 6. 结果

| 指标 | 动态 FEC |
|---|---:|
| 发送帧 | 626 |
| 视频分片 | 13,831 |
| FEC 包 | 13,401 |
| FEC/分片 | 96.9% |
| ACK/完成帧 | 84 |
| dropped 帧 | 378 |
| TTFT p50 | 844 ms |
| 网关 FEC 恢复 | 95 |

时间线 25 个 1 s 采样全部 `fec_rate=1.0`；网关 `fec_recover` 95。

## 7. 数据分析

- `fec_rate=1.0` 是 100% 开销，不是“0 数据”；
- 同一 XOR 多副本只补 1 片；13,401 FEC 仅恢复 95；
- 626 帧仅 84 完成，关闭 FEC 的 12 s 对照 243/301 完成。

## 8. 结论

**动态 FEC 自激仍然存在**；不可直接用于当前 demo。

## 9. 原始数据

`fec_selfexcitation_dynamic.json`、`fec_off_control.json`、`docs/FEC_SELF_EXCITATION_2026-12-07.md`。

## 10. 后续

修 loss 估计、限幅、独立校验；见 `docs/09_todo.md`。
