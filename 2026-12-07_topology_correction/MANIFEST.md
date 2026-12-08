# MANIFEST

## 版本

```text
快照名称: 2026-12-07_topology_correction
修改起止: 2026-12-07 18:03:59 – 18:04:23 +0800
源提交:   bccf7ac41bcc7c1712060b6bf0281f61ae0af0ef
元数据:   c4a64b05f8c95472b436dfa4ea392ae02be333f9
快照日期: 2026-12-08
版本定位: 上一周/上一轮（2026-12-07）版本，不是最新
归档时最新分支: handoff/rtc-over-wifi-2026-12-07 HEAD 5d39970（2026-12-08 20:51:42 +0800）；归档后仍在推进，具体以 git log -1 为准
```

## 内容统计

- `docs/`：50 个 Markdown 文件（2026-12-07 提交时的完整 docs 快照）
- `AGENTS.md`：1 个
- `PROJECT_README.md`：1 个（项目根 README 副本）
- `README_NETWORK.redacted.md`：1 个（脱敏）
- `README.md`：本包说明

## 关键文件

```text
docs/11_topology_correction.md
docs/12_topology_correction_prompt.md
docs/01_architecture.md
docs/10_handoff.md
docs/00_project_overview.md
docs/05_experiment_design.md
docs/06_experiment_results.md
docs/07_issues_and_solutions.md
docs/08_technical_decisions.md
docs/09_todo.md
docs/02_environment.md
docs/03_code_guide.md
docs/04_implementation.md
docs/README.md
docs/experiments/
AGENTS.md
```

## 排除项

```text
fleet/                         源码，不在本包
probe/                         原始探测，不在本包
*.json / *.jsonl               原始实验数据，不在本包
backups/                       FIT/模块大文件，不在本包
fleet/inventory.json           测试床凭据，不在本包
fleet/captures/                抓包，不在本包
*.rdp / *.cmd / SSH 私钥       不在本包
README_NETWORK.md 原文          含实验室 Wi-Fi/默认密码，未放入；仅放脱敏副本
2026-12-08 之后的 26+ 个 commit 不在本包（归档时点 5d39970，之后仍在推进）
```

## 校验

本包是 2026-12-07 `bccf7ac` 的文档快照，并做了密码脱敏。它不是最新结论（归档时点为 `5d39970`，之后仍在推进）；如果和最新分支冲突，以最新分支为准。
