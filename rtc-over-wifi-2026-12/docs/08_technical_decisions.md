# 08 技术决策

**最后更新：2026-12-07**

## 1. 采用用户态 AF_PACKET，而不是内核模块

**决策**：L2 RTC 用 AF_PACKET + 自定义 EtherType（0x88B5/6/7/8），不写新的内核协议栈/驱动。

**理由**：迭代快、可跨 Windows/Orin、无需改 OW2；tracepoint 仍可在 mac80211 层做。

**代价**：Windows Scapy 发送/抓包有开销；无内核级队列/调度；OW2 AP 仍黑盒。

## 2. 视频/文本用独立 EtherType 和独立 L2 socket

**决策**：视频 `0x88B5`，文本/问答 `0x88B6`，控制/ACK `0x88B7`，应用 ACK `0x88B8`。

**理由**：各自可设优先级/统计；便于内核 tracepoint 按 tag 区分；仿真同样用两个 EtherType。

**现状**：语义对齐；字节级头仍未按仿真 `NetworkPacket/VideoPacket/DataPacket` 实现。

## 3. 视频 deadline 100 ms + FrameAck + 组位图 + 组 RTX

**决策**：采用仿真语义，而不是纯 UDP best-effort。

**理由**：与仿真可比；可区分“解码完成”和“收到部分分片”。

**限制**：真机 40 ms 位图会把晚到分片误判为丢失；`video_rto_ms=0` 下可能重复组 RTX。见 [07_issues_and_solutions.md](07_issues_and_solutions.md)。

## 4. 动态 FEC 暂时回退固定 10+1

**决策**：完整 0.03× 实验使用 `--fixed-fec --fixed-fec-group 10 --fixed-fec-count 1`；动态 FEC 保留为研究对象，不作为可用基线。

**理由**：动态 FEC 在真机 2.4G/1500B/100ms 下自激，完成率反而低；固定 10+1 无 OBSS 626/626、0 dropped。

**代价**：固定 10+1 仍只能补每组 1 个缺片；长跑 0.03× 视频完成率仍只有 48.7%。

**待决策**：是否改成独立 XOR/RS、限制 rate、修 loss 估计；见 [09_todo.md](09_todo.md)。

## 5. OW2 只反馈，不做调度

**决策**：OW2 仅通过 `wifi_dscp` 提供 AP TX ENQ/DEQ/ACK/drop；不做 fq-codel/quota/ai-first/EDCA。

**理由**：遵守“AP 不调度”的约束；反馈可用于文本下行重传；调度收益不可复现。

**限制**：OW2 需要合并内核/模块；当前尚未真机部署；AP 队列仍是官方 FIFO。

## 6. OW1 克隆 OW3 合并内核

**决策**：OW1 直接写 OW3 的 FIT + 全量 `/lib/modules/6.6.73`，恢复 OW1 配置；不为 OW1 重新编译内核。

**理由**：同型号/同内核/同驱动；OW1 已成功；时间成本低。

**限制**：struct module 0x280→0x480；不能只换 mac80211.ko；361 patch 文件缺失，当前以脚本为可复现源。

## 7. 2.4G 测试床，而不是 5G

**决策**：当前在 2.4G ch11/EHT20 做趋势对比。

**理由**：OW2 官方固件 5G 口是 STA；OW1 5G AP 对外插 USB 不可见；OW4 OBSS 是 2.4G；项目不改 OW2。

**限制**：仿真 5G/18 STA/49.5 Mbps 不可直接数值比较；2.4G 的低 MCS/OBSS 空口时间更大。

## 8. OW3 固定 MCS9 + EDCA 映射作为“正常点”

**决策**：0.03× 正常点要求 OW1 策略路由、OW3 MCS9、OW3 EDCA。

**理由**：不加这些时 0.03× 只有 6.8–14.8% 完成；加后 30 s 到 71.6%。

**风险**：固定 MCS9 非生产自适应；EDCA `tc` 统计未计数；500 s 长跑平均只有 48.7%，工作点仍不稳定。

## 9. 指标改用仿真口径

**决策**：完整 0.03× 报告使用视频完成率、frame age P95、E2E P95、TTFT/ITL、格式/正确率，而不是只看 ACK fps。

**理由**：ACK fps 会掩盖 ACK 丢失/晚到；仿真对比需要端到端。

**限制**：真机 frame age 是重组完成时延，不是采集到模型输入；E2E 含 vLLM。

## 10. 不 push 远程仓库

**决策**：本次只做本地 Git 归档；未经用户明确授权不 push。

**理由**：无远程配置/凭据确认；避免误传敏感信息。
