# 2296 B L2 可达性测试（2026-12-07）

## 1. 结论先行

2296 B 的 RTC L2 包要跨过：

```text
Orin --有线-- OW1 --有线/5G-- OW2 --2.4G-- OW3 --有线-- 笔记本
```

当前标准以太网段是 1500 MTU，所以默认不可达。要试 jumbo，必须同时满足：

1. Orin、OW1、OW3、笔记本的网卡都支持并设置 MTU ≥ 2296；
2. OW2 的桥接/无线接口接受超长帧（官方固件，需实测）；
3. 路径上所有交换机/网卡不丢弃超长帧；
4. 2.4G 空口的 MSDU/AMPDU 能承载对应长度。

任何一段 1500，2296 就会失败。

## 2. 先测路径 MTU

在笔记本运行：

```sh
python fleet/jumbo_probe.py --dst 192.168.240.20
```

它用 ICMP DF 逐级探测（L2 1400→2300）。`L2 2296 OK` 只说明 IP 路径能过，不等于 OW2 桥接一定接受原始 0x88B5 帧；但 `2296 FAIL` 可以直接判定不可达。

## 3. 设置 jumbo（仅测试，不默认开启）

在 Orin、OW1、OW3、笔记本有线口：

```sh
ip link set dev <iface> mtu 9000
```

OW2 是官方固件；如果它不接受 MTU 配置，或者桥接丢弃超长帧，就不能做。不要为了 2296 改 OW2 的队列/调度；这只是一次 MTU 可达性测试。

## 4. 精确的 RTC L2 测试

`rtc_camera_client.py` 新增 `--vid-payload`。默认 1400；设成 2246 时，一个视频分片的 L2 长度为：

```text
14 (Ethernet) + 18 (RTCP) + 18 (VI body header) + 2246 = 2296 B
```

示例：

```sh
python fleet/rtc_camera_client.py --no-preview --no-fec \
  --vid-payload 2246 --video <clip> --questions <csv>
```

注意：FEC 包还要加 `FECH` 头和校验 payload，2246 的 FEC 包会超过 2296；所以 jumbo 探针默认要加 `--no-fec`。正式运行仍建议 1400 + FEC。`jumbo_probe.py` 是 IP 路径测试。精确的字节级测试用：

```sh
# Orin
sudo python3 fleet/l2_echo_orin.py --iface eno1

# 笔记本
python fleet/l2_mtu_test.py --dst-mac 4c:bb:47:4c:5f:34 \
  --start-l2 1500 --end-l2 2300 --step 50
```

`l2_echo_orin.py` 只回显 `MTUP` 前缀的 0x88B5 帧为 0x88B6，不解析 RTC、不调用 vLLM、不影响网关。`l2_mtu_test.py` 发真实大小的 0x88B5 帧，能测到 OW3→OW2 桥→OW1→Orin 的实际 L2 路径，而不是 IP MTU。

## 5. 与仿真对比

仿真的 `l2-max-packet=2296` 是非标准 L2 包；硬件默认 1500。即使 jumbo 打通，2.4G/4 STA/1.485 Mbps 与仿真 5G/18 STA/49.5 Mbps 仍不可直接比较。建议先把仿真改成 `l2-max-packet=1400` 做同包长基线，再决定是否为 2296 做 jumbo 改造。
