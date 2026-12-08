# 2026-12-07 拓扑纠错交接包（上一周批次，不是最新）

## 1. 日期与版本

| 项 | 值 |
|---|---|
| 修改起止 | **2026-12-07 18:03:59 – 18:04:23 +0800** |
| 源提交 | `bccf7ac`（拓扑纠错主提交） |
| 元数据提交 | `c4a64b0`（记录纠错 commit ID） |
| 隔离归档 | **2026-12-08** |
| 版本定位 | **上一周/上一轮（2026-12-07）版本，不是最新** |
| 归档时最新分支 | `handoff/rtc-over-wifi-2026-12-07` HEAD `5d39970`（2026-12-08 20:51:42 +0800）；归档后仍在推进，具体以 `git log -1` 为准 |

> **重要：本包不是当前最新结论。**
>
> 2026-12-07 的拓扑纠错提交之后，`handoff/rtc-over-wifi-2026-12-07` 又新增了 **26+ 个 commit**（归档后仍在增加；截至 2026-12-08 21:09 为 `9293456`），包括 2026-12-08 的路径审计 `5d39970`（“OW1 mt7531 DSA 在硬件层桥接 lan2↔lan3，绕过其 OS 栈”）。本包只保存 2026-12-07 当时的文档版本，不包含这些后续提交。需要当前结论时，请读最新分支（以 `git log -1` 为准），不要拿本包当最新。

## 2. 这个包是什么

这是 2026-12-07 那次「网络拓扑纠错与 AI 上下文交接」的**只读文档快照**，用于：

- 复盘当时为什么把 T1 两跳误写成“当前单跳”；
- 查看当时的 T2/T1/T0 拓扑定义、ACK 语义、数据口径修正；
- 给需要“上一周版本”的人一个明确隔离的入口，避免和 2026-12-08 之后的最新工作混在一起。

核心文件：

- `docs/11_topology_correction.md` —— 当时的拓扑唯一事实源；
- `docs/12_topology_correction_prompt.md` —— 可直接复制给新 AI 的纠错提示词；
- `AGENTS.md` —— 项目级拓扑约束；
- `docs/00`–`docs/10` —— 当时修正后的项目文档；
- `docs/experiments/` —— 当时修正过的实验记录。

## 3. 当时的核心结论（仅代表 2026-12-07 版本）

- T2 当前实测：`笔记本—OW3—2.4G—OW2—有线 lan2—OW1—有线 lan3—Orin`，单跳 2.4G。
- T1 归档实验数据：`笔记本—OW3—2.4G—OW2—5G—OW1—有线—Orin`，两跳无线；OW2 `lan3` 未接，OW2 5G STA 当时桥接；审计时 OW1 `lan2` 还接过 OW4 `lan3`。
- T0 目标单跳：与 T2 数据路径相同；T2 当时尚未重跑基线。
- 归档的 2026-12-07 30 s/500 s/100 题/FEC 数据属于 T1，不是 T2 单跳。
- 归档长跑 `video_mac_* = 0`，MAC 快路径未实际生效；OW2 AP 反馈未真机部署。
- 17.9 fps 是客户端 ACK，12.19 fps 是网关完成；48.66% 含 874 个 `decoded=false`，可用解码率 41.67%。

## 4. 包含与不包含

**包含：**

- `docs/`：2026-12-07 提交 `bccf7ac` 时的全部文档（含历史文档横幅、`docs/11`、`docs/12`、实验记录）；
- `AGENTS.md`；
- `PROJECT_README.md`（当时项目根 README 的副本）；
- `README_NETWORK.redacted.md`（当时 `README_NETWORK.md` 的脱敏副本）。

**不包含：**

- `fleet/` 源码、`probe/`、原始 JSON/JSONL、`backups/`、`fleet/inventory.json`、`fleet/captures/`、SSH 私钥、RDP/密码文件；
- 2026-12-08 之后的 26+ 个 commit（包括 `5d39970` 的 DSA 路径审计）；
- 原始 `README_NETWORK.md`（含实验室 Wi-Fi/默认密码，未放入公开包）。

## 5. 安全说明

- 本包已把实验室 Wi-Fi 密码、OBSS 密码和默认密码替换为占位符；
- 不包含私钥、RDP、`inventory.json`、抓包；
- 仍包含测试床 IP、MAC、接口名等实验环境信息；这些不是凭据，但请勿在公开场合扩散。

## 6. 怎么读

1. 先读 `docs/11_topology_correction.md`；
2. 再读 `docs/12_topology_correction_prompt.md`；
3. 然后读 `docs/01_architecture.md`、`docs/10_handoff.md`、`docs/09_todo.md`；
4. 需要当前最新状态时，回到仓库分支 `handoff/rtc-over-wifi-2026-12-07` 的 HEAD（以 `git log -1` 为准），不要以本包为准。

## 7. 来源

```text
仓库: https://github.com/baiyahao0012-netizen/bpi-r4-wireless-tuning.git
源分支: handoff/rtc-over-wifi-2026-12-07
源提交: bccf7ac41bcc7c1712060b6bf0281f61ae0af0ef
元数据: c4a64b05f8c95472b436dfa4ea392ae02be333f9
快照日期: 2026-12-08
```
