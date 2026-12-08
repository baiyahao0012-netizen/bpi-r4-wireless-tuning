# FEC 当前状态与快速测试（2026-12-07）

## 1. 当前实现

发送端 `rtc_camera_client.py`：

- 每个视频帧按 `min(total, 28)` 个分片一组；
- 每组做一次 XOR，得到一个 parity；
- `count = min(group, round(group × fec_rate))` 个 FEC 包，**每个包都是同一份 XOR 的副本**；
- `fec_rate` 来自 `webrtc_fec_table.py` 的 `WebRTCAdaptivePolicy` 表，再用 10 s 最大丢包和 RTT 调整；
- FEC 包携带 `frame_idx/group_idx/start_idx/data_lens/parity`，不需要 ns-3 的 `FecMetadataTag`。

接收端 `rtc_gateway_orin.py`：

- 按 `(frame_idx, group_idx)` 缓存一份 FEC；
- 每组只在**恰好缺 1 个分片**时恢复：
  `recovered = parity XOR 已收到的同组数据分片`；
- 缺 2 个及以上时，当前 XOR 无法恢复。

## 2. 固定 10+1 模式

客户端新增：

```sh
python fleet/rtc_camera_client.py ... \
  --fixed-fec --fixed-fec-group 10 --fixed-fec-count 1
```

它不再读动态 FEC 表，而是每组最多 10 个数据分片、固定 1 个 XOR 校验包。

## 3. 快速离线测试

```sh
python fleet/test_fec.py
```

实际结果：

```text
PASS FEC packet size: 1500 B <= 1500 B
PASS FEC rate table:
      loss=0.00  rate=0.0660  count=1/10
      loss=0.01  rate=0.1980  count=2/10
      loss=0.02  rate=0.1980  count=2/10
      loss=0.05  rate=0.1980  count=2/10
      loss=0.10  rate=0.3960  count=4/10
      loss=0.20  rate=0.6600  count=7/10
PASS single-loss recovery: frag 3, 141 B
PASS two-loss behavior: not recovered (current XOR is 1-loss only)
all 4 FEC tests passed
```

同时测试了：

- 28 个 1400 B 分片时，FEC 帧正好 **1500 B**，不超以太网 MTU；
- 单缺片可以恢复；
- 双缺片不能恢复（这是当前重复 XOR 的已知限制）；
- `webrtc_fec_table` 的 rate/count 映射可正常计算。

## 4. 已知问题

- **同一 XOR 的多个副本只能补 1 个缺片**，其余副本是纯开销；
- 2.4G/1500B/100ms 下，10 s max loss + 应用层缺片率会高估丢包，动态 FEC 可能升到 `fec_rate=1.0`，形成正反馈；
- 当前 `count` 个 FEC 包不会增加独立恢复能力；若要补多个缺片，需要独立 XOR/RS/网络编码。

一句话：**FEC 编码、封装、单缺片恢复都正常；但它现在只能每组补 1 个缺片，重复副本不增加恢复能力。**

> 2026-12-07 真机复测：动态 FEC 仍会自激，`fec_rate` 1 秒内到 1.0，25 秒发 13,401 个 FEC 包只恢复 95 个缺片；同链路固定 10+1 为 626/626 帧完成、0 dropped、1,662 个 FEC 包。详见 `docs/FEC_SELF_EXCITATION_2026-12-07.md`。
