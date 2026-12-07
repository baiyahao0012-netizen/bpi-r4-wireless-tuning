# 摄像头实时 VLM 问答场景（笔记本端）

## 1. 场景路径

```text
笔记本摄像头
   │ 采集 / JPEG
   ▼
笔记本（有线）
   │
  OW3 ──2.4G── OW2 ──5G── OW1 ──有线── Orin
                                      │ vLLM Qwen2.5-VL-3B
                                      ▼
                                   推理答案
                                      │
  OW3 ◄──2.4G── OW2 ◄──5G── OW1 ◄──有线── Orin
   │
   ▼
笔记本（显示答案）
```

说明：笔记本有线接的是 **OW3**，不是 OW2；答案从 Orin 有线回 OW1，
再 5G→OW2→2.4G→OW3→有线→笔记本。没有邮件/外网参与。

## 2. 启动顺序

### 2.1 Orin 网关

```bash
# Orin
python3 /tmp/rtc_gateway_orin.py --iface eno1 \
  --laptop-mac 40:c2:ba:52:70:95
```

vLLM 只监听 `127.0.0.1:8000`。

### 2.2 OW3 agent

```bash
# OW3
setsid /tmp/rtc_fb_agent --verbose \
  --dest 192.168.240.10:9999 \
  --dest2 192.168.240.20:9999 \
  --filter1 q --filter2 ans \
  >/tmp/fb_ow3.log 2>&1 </dev/null &

echo 1 > /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable
echo 1 > /sys/kernel/debug/tracing/tracing_on
```

### 2.3 OW1 agent（5G 入口 ACK）

```bash
# OW1
setsid /tmp/rtc_fb_agent --verbose \
  --dest 192.168.240.20:9999 \
  --filter1 ans \
  >/tmp/fb_ow1.log 2>&1 </dev/null &

echo 1 > /sys/kernel/debug/tracing/events/mac80211/wifi_dscp/enable
echo 1 > /sys/kernel/debug/tracing/tracing_on
```

### 2.4 笔记本摄像头客户端

```powershell
# 交互模式：预览窗口 + 控制台输入问题
python "D:\Desktop\RTC over Wi-Fi\fleet\rtc_camera_client.py"

# 单次自动测试
python "D:\Desktop\RTC over Wi-Fi\fleet\rtc_camera_client.py" \
  --question "画面里有什么？请简短回答。" --warmup 3 --no-preview
```

常用参数：

```text
--camera 0        摄像头编号
--fps 5           采集/发送帧率
--width 640 --height 480
--quality 75      JPEG 质量
--no-preview      无窗口（服务器/自动化）
```

## 3. 实测结果

单次自动测试（笔记本内置摄像头，640×480，5 fps）：

```text
frames=8, frags=152
qid=1 ask frame=6: 画面里有什么？请简短回答。
TTFT = 906.9 ms
answer = 办公室
```

问答内容由 vLLM 根据摄像头画面生成；链路只经过
`笔记本→OW3→2.4G→OW2→5G→OW1→Orin` 和原路返回。

## 4. 运行注意

- **每次新会话重启网关**：网关的 `qid` 去重状态是进程内的；重启网关或换一个
  qid 基址，避免旧 qid 命中“已完成”缓存。
- 摄像头客户端每 2 s 重发当前帧，首帧/丢片不会导致“没有可用画面”；
- 视频分片间隔 1 ms，避免 A-MSDU 与提问/ACK 混合；
- 网关保留最近 8 帧（5 fps 约 1.6 s）；提问使用最新帧；
- 控制台中文乱码只是 Windows 编码；协议和答案本身是 UTF-8；
- 预览窗口按 ESC 退出，控制台输入 `q` 退出。

## 5. 当前状态

| 项 | 状态 |
|---|---|
| 笔记本内置摄像头 | ✅ 640×480 可用 |
| RTC 视频/提问/回答/ACK | ✅ |
| vLLM Qwen2.5-VL-3B | ✅ 本地 127.0.0.1 |
| OW1 5G ACK | ✅ `mac5g` 事件 |
| OW3 2.4G 反馈 | ✅ 提问重传、回答 RX |
| AP（OW2） | 未修改 |
| 路径合规 | ✅ 无 IP/外网旁路 |
