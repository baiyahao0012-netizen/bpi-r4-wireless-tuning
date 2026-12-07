# 第四部分：工业界实践与标准演进进展（按指定架构重组版）

**调研口径：截至 2026 年 12 月 2 日。** 本稿聚焦 Wi-Fi 如何承载、加速或保障生成式 AI 与具身智能业务，同时区分“AI for Wi-Fi”（用 AI 优化网络）和“Wi-Fi for AI”（Wi-Fi 支持 AI 终端、边缘推理及实时业务）。

为避免把愿景写成落地，本文按证据状态区分 IEEE 工作组提案、联盟路线图、厂商架构/产品公告、展会演示、现场试验和商用产品。凡厂商发布的性能数字均按其公开测试条件表述，不外推为所有网络或端到端 AI 体验保证。

## 4.1 国际标准与联盟演进

### 4.1.1 IEEE 802.11bn（Wi-Fi 8）：由峰值速率转向可靠性与可预测性

#### 1. 立项背景与 KPI 目标

IEEE 802.11bn 的工作组名称为 Ultra High Reliability（UHR）。项目覆盖 1–7.25 GHz，修改 802.11 PHY 与 MAC，目标是在隔离 BSS 和重叠 BSS 环境下提升吞吐、时延和可靠性，降低 AP 功耗并改善 P2P 操作。PAR 中的主要性能目标以 802.11be（EHT）MAC/PHY 为基线：

| 指标 | PAR 目标及适用条件 |
|---|---|
| MAC 吞吐量 | 至少一种操作模式、至少一个 SINR 点的 Rate-vs-Range 测量中，相对 EHT 提高至少 25%；在 MAC data service access point 测量 |
| 时延 | 至少一种操作模式下，时延分布第 95 百分位相对 EHT 降低至少 25% |
| MPDU 丢失 | 在给定评估场景（特别关注 BSS 间转换）相对 EHT 降低至少 25% |
| 其他目标 | 降低 AP（包括移动 AP）功耗、改善 P2P 操作；保持与既有 2.4/5/6 GHz 设备的后向兼容和共存 |

这些是项目目标，适用于规定模式和评估条件，不是所有产品或 AI 会话的性能保证；PAR 没有直接规定 GenAI token/s、首 token 时延、视觉帧年龄或任务成功率。

#### 2. 关键提案与技术方向

以下 Mentor 文档是工作组贡献稿，反映讨论方向；文档提交本身不表示技术已纳入标准。

| 方向 | 代表提案 | 对 AI/GenAI 业务的潜在意义 |
|---|---|---|
| 多 AP 协同与多链路 | 11-23/1981r4，Multi-Link based Multi-AP Coordination for Low-Latency Traffic；11-23/1871r5，M-AP Coordinated Transmission Framework | 协调多个 AP/链路的发送机会，为交互式语音、视频及控制流争取更低排队时延与更稳定吞吐 |
| 协调时域资源 | 11-23/1912r2，Coordinated TDMA Procedure；11-23/2084r1，Enhanced R-TWT for UHR | 通过协调发送时段或受限服务周期降低竞争和时延波动，适合周期性传感、机器人控制及稳定音视频上行 |
| 低时延接入与抢占 | 11-23/2126r3，Low Latency Channel Access Follow-up；11-23/1886r3，Preemption Techniques to Meet Low-Latency Targets | 缩短突发交互流等待信道的时间，同时需要平衡低时延优先级、后台流公平性与实现复杂度 |
| 跨 BSS 移动 | 11-23/2157r2，Seamless Roaming within a Mobility Domain | 降低移动终端在长时推理、云端 Agent 或机器人控制期间的切换中断；仍要与应用会话和算力端点迁移共同设计 |

#### 3. 当前进度与争议点

截至 2026 年 11 月 TGbn 公开进度页，D2.0 工作组信函投票已于 2026 年 7 月完成；11 月全会继续处理草案评论，包括约 90 份评论解决文件/技术提交，并讨论 LB296 约 800 条评论（累计 8,045 条）。讨论议题包括多 AP 协调（MAPC）、NPCA、CoBF/CoSR、CoRTWT、漫游、P-EDCA、CoTDMA、RU/MRU 等。11-26/1935r1（LB296 MAPC Comment Resolutions）、11-26/2013r3（NPCA 与 CoBF 交互）、11-26/2393r0（Co-TDMA 可用带宽）和 11-26/2209r3（无缝漫游评论解决，第 2 部分）等材料显示，项目仍在处理草案评论，并非实现细节已经冻结。

公开时间表将 D3.0 工作组投票列为 2027 年 1 月、D4.0 初始 IEEE SA 投票列为 2027 年 5 月、802.11 WG 最终批准列为 2028 年 3 月、RevCom/SASB 批准列为 2028 年 5 月；时间表可能调整。主要工程阻力包括多 AP 协同所需的时钟、回传与负载状态，跨厂商实现一致性，密集网络中的公平性，各地区 6 GHz 可用性，以及如何证明实验室目标能转化为真实网络中的尾时延与丢包收益。

#### 4. 信源链接

- [IEEE TGbn 官方背景、KPI、进度及会议记录](https://www.ieee802.org/11/Reports/tgbn_update.htm)
- Mentor 提案：[11-23/1981r4](https://mentor.ieee.org/802.11/dcn/23/11-23-1981-04-00bn-multi-link-based-multi-ap-coordination-for-low-latency-traffic.pptx)、[11-23/1912r2](https://mentor.ieee.org/802.11/dcn/23/11-23-1912-02-00bn-coordinated-tdma-procedure.pptx)、[11-23/1871r5](https://mentor.ieee.org/802.11/dcn/23/11-23-1871-05-00bn-m-ap-coordinated-transmission-framework.pptx)、[11-23/2084r1](https://mentor.ieee.org/802.11/dcn/23/11-23-2084-01-00bn-enhanced-r-twt-for-uhr.pptx)、[11-23/1886r3](https://mentor.ieee.org/802.11/dcn/23/11-23-1886-03-00bn-preemption-techniques-to-meet-low-latency-ll-targets.pptx)、[11-23/2126r3](https://mentor.ieee.org/802.11/dcn/23/11-23-2126-03-00bn-low-latency-channel-access-follow-up.pptx)、[11-23/2157r2](https://mentor.ieee.org/802.11/dcn/23/11-23-2157-02-00bn-seamless-roaming-within-a-mobility-domain.pptx)。

### 4.1.2 IEEE P802.11bu：AI Offload 服务的 WLAN 发现与接入

#### 1. 立项背景与 KPI 目标

AI Offload Study Group 正在推动 P802.11bu，草案 PAR 标题为“Enhancements to Enable Artificial Intelligence (AI) Offload”。背景是眼镜、相机、机器人等终端受到算力、内存、能耗和热设计限制，需要把较重的 AI 推理任务交给 AP、具备算力的非 AP STA，或经 AP/分布系统（DS）可达的边缘计算端。当前草案关注服务发现、MAC 传输与信令支持、MLME 接口等 WLAN 机制；它没有给出 GenAI 推理时延或模型质量 KPI，也不打算定义模型本身。

#### 2. 关键提案与技术方向

- **11-26/978r10（PAR）与 11-26/979r11（CSD）：**描述 AI Offload 服务的范围与标准化理由。STA 可发现服务提供者，并向 AP、具备算力的非 AP STA，或经 AP/DS 可达的计算设备请求安全的 AI Offload 服务。CSD 举例包括机器人视觉推理卸载，以及相机向 AP 上的视觉模型发送图像帧并接收结果。
- **11-26/2269r0（OPPO，多阶段服务发现）：**提议在 Beacon/Probe Response 中提供轻量可用性信息，关联前按需查询初步能力，建立 WLAN 安全后再用受保护信令获取模型和算力等详细信息；讨论 AP 托管发现与 AP 协助发现两种方式。
- **11-26/2264r0（小米，服务建立与 WLAN 支持）：**建议将详细任务/模型协商、服务授权、算力准入和推理数据交换留给 L3 及以上，802.11 仅在需要时协调 QoS、直连链路或无线资源。
- **11-26/1667r2（Huawei，AI 眼镜框架）：**以眼镜语音、场景理解、翻译及 XR 辅助为例，讨论把数据交给附近 AP、AI PC 或 DS 后边缘处理。

#### 3. 当前进度与争议点

2026 年 11 月 IEEE 802.11 工作组会议纪要记载，PAR 与 CSD 分别以 48Y/1N/8A、51Y/1N/7A 通过“提交 IEEE 802 LMSC 审议”的工作组动议。这不是 IEEE SA 已批准 PAR，更不是标准已发布。11-26/978r10 草案所列初始 SA 投票目标为 2029 年 7 月、提交 RevCom 目标为 2030 年 7 月，均为提议时间。

核心争议是 MAC 应承担多少 AI 语义。若 MAC 直接理解任务或模型，跨层耦合和跨厂商互操作负担会上升；若完全交给上层，AI 流量识别、无线优先级和移动连续性可能缺少统一接口。会议讨论还区分了 WLAN 接入认证与 AI 计算服务授权，并提出漫游时算力端点连续性、模型预置/清理、专用 AI 流量标记、服务可信度、跨 AP 重新授权和会话撤销等问题。

#### 4. 信源链接

- [PAR 草案 11-26/978r10](https://mentor.ieee.org/802.11/dcn/26/11-26-0978-10-0aio-initial-par-discussion.docx)；[CSD 草案 11-26/979r11](https://mentor.ieee.org/802.11/dcn/26/11-26-0979-11-0aio-initial-csd-discussion.docx)；[2026 年 11 月会议纪要 11-26/2389r0](https://mentor.ieee.org/802.11/dcn/26/11-26-2389-00-0aio-aio-sg-november-2026-plenary-meeting-minutes.docx)
- 技术贡献：[11-26/2269r0，多阶段服务发现](https://mentor.ieee.org/802.11/dcn/26/11-26-2269-00-0aio-multi-stage-ai-computing-service-discovery.pptx)；[11-26/2264r0，服务建立与 WLAN 支持](https://mentor.ieee.org/802.11/dcn/26/11-26-2264-00-0aio-aio-service-establishment-and-wlan-support.pptx)；[11-26/1667r2，AI 眼镜框架](https://mentor.ieee.org/802.11/dcn/26/11-26-1667-02-0aio-aio-framework-for-ai-glasses.pptx)

### 4.1.3 IEEE 802.11 AIML Standing Committee：网络内 AI/ML 研究

#### 1. 立项背景与 KPI 目标

AIML Standing Committee（AIML SC）梳理 AI/ML 在 802.11 系统中的用例、技术可行性和技术报告，为后续标准工作提供输入。其关注点包括网络侧利用 AI/ML 改善预测、管理和响应能力，属于“AI for Wi-Fi”；目前不是已经批准的 AI 驱动空口功能标准，也没有可作为产品承诺的统一 KPI。

#### 2. 关键提案与技术方向

现阶段主要工作是汇集用例、分析 802.11 系统可用数据与 AI/ML 功能适用边界。与 P802.11bu（让 WLAN 支持 AI 服务卸载）相比，AIML SC 探讨的是 AI/ML 如何辅助 WLAN 系统，两条路线相互补充但不能混为一谈。

#### 3. 当前进度与争议点

AIML SC 仍处于研究和协调阶段。关键工程问题包括训练/推理数据的可得性与隐私、跨设备和跨厂商数据语义、模型泛化、性能基准以及 AI 决策的可解释和可验证性。只有当用例与机制成熟后，才可能形成后续标准化工作；目前不应把它描述为已部署的 Wi-Fi AI 空口能力。

#### 4. 信源链接

- [IEEE 802.11 AI/ML Standing Committee 官方页面](https://www.ieee802.org/11/Reports/aiml_update.htm)

### 4.1.4 Wi-Fi Alliance：Wi-Fi 7 认证与 Wi-Fi/AI 产业指导

#### 1. 立项背景与 KPI 目标

Wi-Fi Alliance（WFA）于 2024 年启动 Wi-Fi CERTIFIED 7 认证，推动 Wi-Fi 7 多厂商互操作。其技术页介绍的能力包括 6 GHz 下最高 320 MHz 信道、Multi-Link Operation（MLO）、4K-QAM、512 压缩块确认及单 STA 多 RU 调度。联盟的 AI 主题资料把 Wi-Fi 定位为机器人、摄像头、可穿戴设备与边缘算力之间的连接层，同时讨论 AI 用于流量预测、干扰响应和网络管理。WFA 没有在这些资料中提出统一的 GenAI 端到端 KPI。

#### 2. 关键提案与技术方向

WFA 的重点是认证、互操作和产业指导，而不是 IEEE Mentor 式单篇 MAC 提案。MLO 可用于多频段/链路的流量调度、负载均衡和可靠性改善；终端实现可能不同，例如 eMLSR 可在单射频条件下动态切换，因此“支持 MLO”不必然意味着同时发送、峰值吞吐可线性相加或所有环境下时延下降。WFA 的《The state of Wi-Fi and artificial intelligence》《Aligning AI and Wi-Fi》《The network underneath AI》讨论 AI 业务对覆盖、稳定上行、可靠性和网络可预测性的要求。

#### 3. 当前进度与争议点

Wi-Fi CERTIFIED 7 已进入认证和产品生态阶段。WFA 将标准功率 6 GHz 视为可服务较大空间覆盖的重要频谱选择，但实际可用性取决于国家/地区法规、AFC/功率规则、终端功率和部署环境；这不是普遍覆盖保证。Wi-Fi 7 的 320 MHz 及 6 GHz 能力也会受地区频谱规则与设备配置限制。AI 专题文件属于行业判断和指导材料，不能替代具体网络的链路预算和端到端验证。

#### 4. 信源链接

- [WFA Wi-Fi/MAC-PHY 与 Wi-Fi 7/8 能力页面](https://www.wi-fi.org/wi-fi-macphy)
- [AI 与 Wi-Fi 专题](https://www.wi-fi.org/artificial-intelligence-ai)及[AI 专题资源目录](https://www.wi-fi.org/artificial-intelligence-ai-resources)，包括《The state of Wi-Fi and artificial intelligence》《Aligning AI and Wi-Fi》《The network underneath AI》

### 4.1.5 Wireless Broadband Alliance：Wi-Fi 8 路线与 AI/ML for Wi-Fi

#### 1. 立项背景与 KPI 目标

WBA 的 Wi-Fi 8 项目面向 XR、机器人、工业自动化等对可靠性和稳定性敏感的场景。项目计划形成用例、商业机会和部署要求指南，并在 802.11bn 完成、Wi-Fi 8 认证可用后开展现场试验。WBA 的 AI/ML for Wi-Fi 工作则聚焦网络运维侧 AI，从被动故障排查转向预测性、主动、自优化网络；其目标偏向试验和运维实践，不是 Wi-Fi 8 PHY/MAC 的统一性能保证。

#### 2. 关键提案与技术方向

WBA 的重点是跨厂商试验、部署指导和行业协作，而非定义 IEEE 802.11 空口条款。Wi-Fi 8 工作跟踪高可靠连接和 XR/机器人要求；AI/ML for Wi-Fi 报告及第二阶段 POC 关注数据共享与匿名化、开放互操作、基准评测、治理与可信要求。WBA 另有端到端 QoS/L4S 及 5G/Wi-Fi 融合工作，可为跨接入、跨边缘体验保障提供部署指导，但不会单独解决推理算力调度和模型会话管理。

#### 3. 当前进度与争议点

Wi-Fi 8 仍处于 802.11bn 草案演进与产业前期准备阶段，WBA 所述现场试验属于后续路线。预标准芯片公告和联盟规划不能视为已完成认证或多厂商互通的商用网络。AI/ML 运维试验还面临数据权限、匿名化、不同厂商数据定义不一致、模型治理和可复现实验基准等问题。

#### 4. 信源链接

- [WBA Wi-Fi 8 项目](https://wballiance.com/wi-fi-8/)
- [WBA AI/ML for Wi-Fi 报告](https://wballiance.com/ai-ml-for-wi-fi-report/)及[第二阶段 POC 项目](https://wballiance.com/ai-ml-for-wi-fi-phase-2-pocs/)

## 4.2 工业界代表实践

### 4.2.1 Qualcomm、Meta：MWC25 的 MR 无线 QoS 演示

#### 1. 切入的 AI 场景

演示瞄准 XR/MR 的实时 PCVR 媒体流，对生成式 AI 的关联在于头显助手、场景理解等业务也需要在拥塞无线网络上传送交互式媒体与传感数据。此次演示本身测试的是 PCVR 游戏 MR 流媒体 QoS，不是 GenAI 推理或具身任务。

#### 2. 核心技术抓手

头显为两台 Meta Quest 3，采用 Snapdragon XR2 Gen 2 与 FastConnect Wi-Fi 6E；接入 Qualcomm Dragonwing NPro 7 AP 参考设计，运行 Service Defined Wi-Fi。两台头显同时运行游戏，再叠加环境 Wi-Fi 背景流量，演示信道负载最高约 75%，比较 AP 侧 QoS 管理开关时的网络传输表现。

#### 3. 商业落地状态

这是 MWC Barcelona 2025 的厂商技术演示，公开了对照结果：在拥塞场景下，相对无 QoS 管理，P95 下行传输时延最高降低 35%，视频码率提升 100%。它证明 AP 侧服务分类与 QoS 可改善 MR 无线媒体流表现；不代表 GenAI 首响应、端到端推理时间、motion-to-photon 时延或机器人任务成功率得到验证，且尚无独立复现。

#### 4. 参考资料链接

- [Qualcomm/Meta MWC25 MR Wi-Fi QoS 演示说明](https://www.qualcomm.com/news/onq/2025/06/how-meta-and-qualcomm-are-showcasing-the-future-of-mr-connectivity)

### 4.2.2 Qualcomm、RayNeo：AI 眼镜端侧 GenAI 演示

#### 1. 切入的 AI 场景

轻量端侧 GenAI 用于眼镜上的语音、问答或视觉辅助。该路线减少云端往返和无线链路依赖；与把较重任务卸载到 AP 或边缘的路线形成对照。

#### 2. 核心技术抓手

Qualcomm 在 AWE 2025 展示 RayNeo X3 Pro 本地运行 Llama 1B，使用 Snapdragon AR1+ Gen 1，不依赖手机、云或互联网。这里的技术抓手是眼镜端芯片与本地模型部署，没有测试 Wi-Fi 空口。

#### 3. 商业落地状态

属于厂商公开演示，说明轻量 GenAI 可在眼镜端现场运行；公开材料未提供与云端/边缘卸载方案对照的能耗、热、响应时延或任务质量数据，因此不能作为 Wi-Fi 性能证据。

#### 4. 参考资料链接

- [Qualcomm AWE25 RayNeo X3 Pro 端侧 GenAI 演示](https://www.qualcomm.com/news/onq/2025/06/a-worlds-first-on-glass-gen-ai-demo-qualcomms-vision-for-smart-glasses)

### 4.2.3 Broadcom：Wi-Fi 8 芯片与 AI 边缘连接路线

#### 1. 切入的 AI 场景

家庭、企业和移动边缘网络承载更多摄像头、机器人及 AI 终端流量，需要更稳定的上行、低时延与可预测连接。厂商将 Wi-Fi 8 与 AI 时代连接需求相联系。

#### 2. 核心技术抓手

Broadcom 于 2025 年 10 月宣布 Wi-Fi 8 芯片/知识产权生态，覆盖家庭网关、企业 AP 和移动/终端边缘，并强调硬件遥测、智能流量管理和可预测低时延。其着力点是芯片、设备平台与网络管理能力。

#### 3. 商业落地状态

属于厂商预标准产品/生态公告。可视为芯片厂围绕 AI 边缘负载提前布局；在 802.11bn 和 Wi-Fi 8 认证成熟之前，不应等同于标准定稿或多厂商互通的商用 Wi-Fi 8 网络。

#### 4. 参考资料链接

- [Broadcom Wi-Fi 8 芯片生态公告（WBA）](https://wballiance.com/broadcom-introduces-industrys-first-wi-fi-8-silicon-ecosystem-powering-the-ai-era/)

### 4.2.4 RUCKUS：Wi-Fi 7 企业 AP 与 AI 网络运维

#### 1. 切入的 AI 场景

该案例主要属于 AI for Wi-Fi：用云端分析和网络保障服务帮助企业发现问题、理解业务体验并管理 SLA。它可改善承载 AI 应用的网络运维，但公开资料没有证明 RUCKUS AI 本身执行 GenAI 推理卸载。

#### 2. 核心技术抓手

以 RUCKUS R770 企业级 Wi-Fi 7 AP 搭配 RUCKUS AI 云端网络保障与业务洞察，涉及 AP 产品、网络遥测和云端运维分析。

#### 3. 商业落地状态

属于已发布的商用 AP 与服务，代表企业网络中“AI 辅助管理 Wi-Fi”的产品化路径。对 Wi-Fi for GenAI 的直接价值在于网络可观测性、故障定位和 SLA 管理。

#### 4. 参考资料链接

- [RUCKUS R770 与 RUCKUS AI 产品说明（WBA）](https://wballiance.com/ruckus-networks-leads-the-wi-fi-7-revolution-with-the-r770-access-point-the-first-enterprise-class-wi-fi-7-solution-driven-by-ruckus-ai/)

### 4.2.5 KT：WiFi 7D 运营商 CPE 与展会体验

#### 1. 切入的 AI 场景

家庭宽带网关为 XR、AI 眼镜、摄像头和家庭边缘设备提供多频 Wi-Fi 接入。公开材料将其定位为 Wi-Fi 7 家庭路由器，没有公布 GenAI 业务专用性能数据。

#### 2. 核心技术抓手

KT WiFi 7D 使用 2.4/5 GHz MLO，厂商标称最高 2.8 Gbps；抓手主要在运营商 CPE、家庭网络与多链路能力。

#### 3. 商业落地状态

产品于 MWC Barcelona 2025 展示并由 KT 宣布推出，KT 称其展台网络使用该设备。公开信息没有 XR/机器人推理的端到端时延、上行负载或任务成功率，因此属于产品发布与展会体验，不是 AI 性能实测。

#### 4. 参考资料链接

- [KT 在 MWC25 展示 WiFi 7D 并宣布推出（WBA）](https://wballiance.com/kt-unveils-koreas-first-wi-fi-7-router-at-mwc25/)

### 4.2.6 AT&T、Ruckus、Intel：企业 Wi-Fi 7 MLO 现场试验

#### 1. 切入的 AI 场景

试验面向企业办公室中的实时语音、视频、远程桌面及交互式 AI 等混合业务。它提供的是 AI 业务可能受益的无线吞吐和时延证据，并未运行大模型或测量 Agent 任务。

#### 2. 核心技术抓手

使用商用级 Ruckus AP 与 Intel BE200 Wi-Fi 7 客户端，采用 eMLSR；在真实办公室、多客户端、混合吞吐/RTP 流量及 6 GHz 同信道干扰下测试。

#### 3. 商业落地状态

这是 WBA 发布的现场试验。报告的最高结果包括：下行吞吐提升 75%、上行提升 116%；无干扰场景下最高分别提升 42% 和 139%；下/上行时延最高分别降低 44% 和 66%。最大收益出现在企业常见的 40 MHz 配置。上述是特定试验条件下的 WLAN 流量指标，不是大模型首 token 时延、推理完成时间或 Agent 成功率。

#### 4. 参考资料链接

- [AT&T/Ruckus/Intel 企业 Wi-Fi 7 MLO Phase 2 试验（WBA）](https://wballiance.com/wi-fi-7-mlo-trial-att-ruckus-intel-enterprise/)

### 4.2.7 CableLabs、Intel：住宅 Wi-Fi 7 MLO 现场试验

#### 1. 切入的 AI 场景

住宅中的 XR、云游戏和多终端交互业务要求在覆盖范围大、存在同信道干扰时维持较稳定时延。WBA 报告用 XR 和云游戏说明网络需求，但未测试 GenAI 推理。

#### 2. 核心技术抓手

在约 4,500 平方英尺住宅中使用三频 Wi-Fi 7 AP 与 Intel BE200 客户端，验证 eMLSR；设置 6 GHz 同信道干扰并比较单链路与 MLO 表现。

#### 3. 商业落地状态

属于 WBA 住宅现场 MLO 试验。报告显示干扰下聚合吞吐最高约为单链路的 2 倍，应用层时延降低 35–48%，MAC 层抖动最高降低 40%。数据说明特定住宅条件下的链路能力变化，不等于 GenAI 推理或任务成功率提升。

#### 4. 参考资料链接

- [CableLabs/Intel 住宅 Wi-Fi 7 MLO 试验（WBA）](https://wballiance.com/wi-fi-7-mlo-trial-cablelabs-intel-residential/)

### 4.2.8 LG U+、Intel：多户住宅 Wi-Fi 7 试验

#### 1. 切入的 AI 场景

多户住宅的密集邻居网络可能承载家庭摄像头、语音助手、XR 与边缘 AI 上行，是观察高密度环境接入能力的参考场景。该试验没有单独测量 AI 业务。

#### 2. 核心技术抓手

WBA 报告测试 2.4/5/6 GHz Wi-Fi 7，与 Wi-Fi 6 方案比较；6 GHz 使用 LPI 配置。

#### 3. 商业落地状态

属于运营商/芯片商参与的现场试验，报告最高吞吐约 4.9 Gbps，并关注稳定性与拥挤住宅环境下的表现。这不是全网已部署的证明，公开公告摘要没有 GenAI 专项流量或完整时延分布。

#### 4. 参考资料链接

- [LG U+/Intel 多户住宅 Wi-Fi 7 试验公告（WBA）](https://wballiance.com/wireless-broadband-alliance-announces-wi-fi-7-trials-achieving-4-9-gbps-and-improved-stability-over-wi-fi-6-in-multi-dwelling-environments/)

### 4.2.9 CableLabs、Intel：独栋住宅 Wi-Fi 7 覆盖与吞吐试验

#### 1. 切入的 AI 场景

该试验提供大户型住宅 Wi-Fi 覆盖和吞吐的参考，对家庭机器人、摄像头和边缘 AI 终端的无线接入有背景意义；没有把 AI 推理作为被测业务。

#### 2. 核心技术抓手

在约 4,500 平方英尺、两层住宅中比较 Wi-Fi 7 与 Wi-Fi 6E，覆盖 5/6 GHz，并在室内多个固定位置测量 TCP 吞吐。

#### 3. 商业落地状态

属于住宅现场试验，公开 TCP 吞吐最高 3.5 Gbps。该阶段重点是住宅覆盖与吞吐，不是 MLO 或 AI 推理；峰值速率不能直接推出多模态实时体验。

#### 4. 参考资料链接

- [CableLabs/Intel 住宅 Wi-Fi 7 现场试验公告（WBA）](https://wballiance.com/wireless-broadband-alliance-announces-residential-wi-fi-7-field-trial-with-unprecedented-results-of-up-to-3-5-gbps/)

## 综合判断与后续验证重点

1. **标准目标与产品体验需分开。** 802.11bn 的吞吐、P95 时延和 MPDU 丢失目标，以及 Wi-Fi 7 MLO 现场试验结果，都需要按其配置、场景和基线理解，不能等同于 GenAI 首响应或任务成功率。
2. **Wi-Fi for AI 与 AI for Wi-Fi 是两条路线。** AI Offload 关注终端如何发现并使用邻近算力；AIML SC、WBA AI/ML 与 RUCKUS AI 更多关注用 AI 改善网络管理。
3. **公开 XR 证据目前主要覆盖无线媒体传输。** Qualcomm/Meta MWC25 演示给出了可量化的 AP QoS 对照，但没有测试模型推理位置、边缘推理耗时、motion-to-photon 或具身任务成功率。端侧 RayNeo 演示也没有测试 Wi-Fi。
4. **后续项目验证应把网络与模型指标并行记录。** Wi-Fi 侧建议记录上下行吞吐、P95/P99 RTT、抖动、丢包、漫游中断、重传、MLO 切换和并发负载；AI 侧记录首 token/首帧时延、任务完成时间、帧年龄、推理超时和任务成功率。
5. **CES 的可复核证据仍有限。** 本次检索未发现 CES 官方或厂商材料同时公开 XR/机器人终端、Wi-Fi 配置、对照条件和量化结果的同类案例；可继续跟踪后续 CES 发布，但现阶段以 MWC25 的 Qualcomm/Meta 演示作为公开 XR 无线 QoS 案例。

