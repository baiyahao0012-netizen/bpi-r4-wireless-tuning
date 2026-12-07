# L2 probe (no IP/UDP/TCP)

Two scripts prove that custom EtherType frames cross both wireless hops with the
original MAC addresses.

## 1. Orin (Linux)

```bash
# bring the wired NIC up with the management IP first
sudo ip link set eth0 up
sudo ip addr add 192.168.240.20/24 dev eth0

# echo 0x88B5 -> 0x88B6
sudo python3 l2echo.py --iface eth0
```

`--iface` may be `enP8p1s0`, `enp0s31f6`, etc. (`ip link`). The script prints the
interface MAC and a per-second count.

## 2. Laptop (Windows)

```powershell
ping 192.168.240.20          # populate ARP
python .\probe\l2ping_win.py --dst-ip 192.168.240.20 --count 200 --interval 0.05
```

If ARP does not resolve:

```powershell
arp -a | findstr 192.168.240.20
python .\probe\l2ping_win.py --dst-mac 48:b0:2d:xx:xx:xx --count 200
```

The script auto-selects the Realtek/Intel wired NIC and prints the Npcap device.
`--iface` accepts a name/description substring, e.g. `--iface "Realtek PCIe GbE"`.

## 3. What success looks like

```
[l2ping] tx=200 rx=200 lost=0 loss=0.0%
[l2ping] rtt ms: min=2.1 p50=3.7 p95=6.2 p99=8.9 max=12.0 mean=4.0
```

- 0% loss is required before running the video/VLM stack.
- RTT includes both Wi-Fi hops + OW2 bridge + two wired segments. If it is much
  higher than ~20 ms, check channel width, retries, power save, and OBSS.
- If `rx=0`, check in this order:
  1. `bridge fdb` on OW2 shows both endpoint MACs on opposite ports;
  2. both ends of each wireless link have `option wds '1'`;
  3. OW1/OW2/OW3 are all in the same `br-lan` / same subnet;
  4. the Orin's NIC is up and `l2echo.py` is listening on the right interface;
  5. destination MAC is the Orin NIC MAC (not the OW1 MAC).

## 4. Frame format

```
Ethernet: dst(6) src(6) 0x88B5/0x88B6(2)
payload : "RTCP"(4) ver(1) type(1) seq(4) t_send_ns(8) + fill
```

The echo server returns `0x88B6`, swaps src/dst, and preserves seq/timestamp and
payload. The client computes RTT with `perf_counter_ns`, so no clock sync is
needed for this test.
