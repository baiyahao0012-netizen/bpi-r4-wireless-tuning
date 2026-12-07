# 动态 FEC 自激复测（真机，2026-12-07）

> **拓扑标签：T1 两跳历史。** 本文数据在 `OW3→OW2 2.4G，OW2→OW1 5G` 上完成，不是 T2 单跳。机制结论可保留，具体数字需在 T2 复测。详见 [11_topology_correction.md](11_topology_correction.md)。

## 1. 结论

**动态 FEC 仍然存在自激，而且很严重；固定 10+1 正常。**

动态 FEC 在测试开始后约 1 秒就把 `fec_rate` 推到 **1.0**，并保持到结束；25 秒内发送 **13,401 个 FEC 包**，但网关只恢复了 **95 个缺片**，626 帧只有 84 帧完成。  
同链路固定 10+1 在同样 626 帧上 **626 帧全部完成、0 dropped**，FEC 只有 1,662 个；关闭 FEC 的 12 s 对照也明显好于动态 FEC。

## 2. 测试条件

| 项 | 配置 |
|---|---|
| 路径 | 笔记本有线 → OW3 2.4G STA → OW2 2.4G AP → OW2 5G STA → OW1 5G AP → 有线 → Orin |
| 视频 | 720p25、H.264、目标 6 Mbps、GOP 25、zerolatency |
| Deadline | 100 ms |
| OBSS | **未启动 9 类 OBSS 背景流**；OW1/OW3 无相关进程，OW1 STA RX 约 282 B/2 s |
| 网关 | Orin `eno1`，vLLM `127.0.0.1:8000` |
| 客户端 | 笔记本 `rtc_camera_client.py`，默认动态 FEC |
| 时长 | 动态 FEC 25 s；`--no-fec` 对照 12 s |

> 这不是 0.03× OBSS 标定；它测试的是“当前 2.4G 链路 + 动态 FEC”本身。

## 3. 结果

### 3.1 动态 FEC（默认）

```text
发送帧            626
视频分片          13,831
FEC 包            13,401
FEC/分片          96.9%
fec_rate          1.0（从 t=1.05 s 起，所有 1 s 采样均为 1.0）
ACK/完成帧        84
dropped 帧        378
FrameAck          61
TTFT p50          844 ms
网关 FEC 恢复      95 个缺片
```

### 3.2 固定 10+1（同 25 s）

每组最多 10 个数据分片、固定 1 个 XOR 校验包。

```text
发送帧            626
视频分片          13,831
FEC 包            1,662（FEC/分片 12.0%）
ACK/完成帧        626
dropped 帧        0
客户端分片重传     32
FrameAck          626
TTFT p50          276 ms
网关 FEC 恢复      2 个缺片
```

### 3.3 同链路关闭 FEC（对照）

```text
发送帧            301
视频分片          6,642
FEC 包            0
ACK/完成帧        243
dropped 帧        58
客户端分片重传     59
TTFT p50          785 ms
```

### 3.4 直接对比

- 动态 FEC 每发 1 个视频分片，就发 **0.97 个 FEC 包**；
- 13,401 个 FEC 包只换回 **95 个缺片**，约 **141 个 FEC 包 / 1 个恢复缺片**；
- 动态 FEC 下 626 帧只有 84 帧完成（13.4%），378 帧被 drop；
- 固定 10+1 在同样 626 帧上 **626 帧全部完成、0 dropped**，FEC 只有 1,662 个；
- 关闭 FEC 后 301 帧有 243 帧完成（80.7%），drop 只有 58；
- 所以当前动态 FEC 不是“保护”，而是把空口压垮的正反馈；固定 10+1 才是可用基线。

## 4. 根因

和之前的判断一致：

1. `_filtered_loss()` 用应用层缺片率，且在 **10 s 窗口取 max**；一次坏窗口会把 FEC rate 抬到 1.0 并保持 10 s；
2. `fec_rate=1.0` 时 `count = group_size`，即 100% 开销（数据和校验各半），不是“无法还原”；
3. 发送端对同一组发送 `count` 个 **完全相同 XOR** 的副本；接收端每组仍只能补 **1 个缺片**，其余副本是纯开销；
4. 2.4G/1500 B/6 Mbps/100 ms 下，空口余量本来就小，FEC 增大后进一步拥塞，缺片更多，形成正反馈。

## 5. 建议

- **不要把仿真完整动态 FEC 表直接用于当前 2.4G demo**；
- **固定 10+1 已实测可用**：626/626 帧完成、0 dropped、FEC 开销 12.0%；可作为当前基线；
- 修 FEC 控制：
  - 用窗口化包级 loss，不用 10 s max；
  - 给 `fec_rate` 设上限（例如 0.2–0.3）；
  - 把重复 XOR 改成独立校验（RS/多 XOR），否则增加副本没有意义；
- 修复后重跑同一 25 s 场景，判定标准：
  - `fec_rate` 不再到 1.0；
  - `FEC/分片` < 0.3；
  - 完成帧数不低于 `--no-fec` 对照。

## 6. 原始数据

- 动态 FEC：`D:\Desktop\RTC over Wi-Fi\fec_selfexcitation_dynamic.json`
- 固定 10+1：`D:\Desktop\RTC over Wi-Fi\fec_fixed_10p1.json`
- 无 FEC 对照：`D:\Desktop\RTC over Wi-Fi\fec_off_control.json`
- Orin 网关日志：`/tmp/fec_test_gw.log`、`/tmp/fec_test_fixed_gw.log`
- Orin 网关 ledger：`/tmp/fec_test_gw.jsonl`、`/tmp/fec_test_fixed_gw.jsonl`
