# 第四部分：工业界实践与标准演进进展（调研稿）

## 4.1 国际标准与联盟演进

### 4.1.1 IEEE 802.11bn（Wi-Fi 8）：由峰值速率转向可靠性与可预测性

IEEE 802.11bn 的正式工作组名称为 Ultra High Reliability（UHR）。项目覆盖 1–7.25 GHz，修改 802.11 PHY 与 MAC，目标是在隔离 BSS 和重叠 BSS 环境下提升吞吐、时延和可靠性，并降低 AP 功耗、改善 P2P 操作。其 PAR 给出的性能目标以 802.11be（EHT）MAC/PHY 为基线：

| PAR 指标  | 目标条件                                   | 目标值与适用边界                                           |
| ------- | -------------------------------------- | -------------------------------------------------- |
| MAC 吞吐量 | 至少一种操作模式、至少一个 SINR 点的 Rate-vs-Range 测量 | 相对 EHT 提高至少 25%；在 MAC data service access point 测量 |
| 时延      | 至少一种操作模式                               | 时延分布第 95 百分位相对 EHT 降低至少 25%                        |
| MPDU 丢失 | 给定评估场景，特别关注 BSS 间转换                    | 相对 EHT 降低至少 25%                                    |
| 其他目标    | AP（包括移动 AP）及 P2P 操作                    | 降低 AP 功耗、改善 P2P；同时保证与既有 2.4/5/6 GHz 设备的后向兼容和共存     |

上述数值是 PAR 的项目目标，适用于规定的模式和评估条件，不能解读为所有产品、所有覆盖位置或所有 AI 会话都能获得同等幅度的改善。它也没有直接规定 GenAI 的 token/s、首 token 时延、视觉帧年龄或任务成功率。

**代表性提案方向。** 下列 Mentor 文档体现了技术讨论如何从单 AP 链路扩展到多 AP 协同、低时延接入及移动性。它们是工作组贡献稿，不应单凭文档出现就视为已经纳入标准。

| 方向          | 代表性 Mentor 文档                                                                                                                    | 与 AI 业务的关系                                          |
| ----------- | -------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| 多 AP 协同与多链路 | 11-23/1981r4，Multi-Link based Multi-AP Coordination for Low-Latency Traffic；11-23/1871r5，M-AP Coordinated Transmission framework | 协调多个 AP/链路的发送机会，为交互式语音、视频和控制流争取更低排队时延与更稳定吞吐         |
| 协调时域资源      | 11-23/1912r2，Coordinated TDMA Procedure；11-23/2084r1，Enhanced R-TWT for UHR                                                      | 以协调发送时段或受限服务周期降低竞争和时延波动，适合周期性传感、机器人控制及稳定的音视频上行      |
| 低时延接入与抢占    | 11-23/2126r3，Low latency channel access follow up；11-23/1886r3，Preemption techniques to meet low-latency targets                 | 缩短突发交互流等待信道的时间；工程难点是低时延优先级、后台流公平性与复杂度之间的平衡          |
| 跨 BSS 移动    | 11-23/2157r2，Seamless roaming within a mobility domain                                                                           | 让长时推理、云端 Agent 或移动终端在 AP 切换时减少中断；仍需和应用会话、算力端点迁移共同设计 |

截至 2026 年 11 月 TGbn 公开进度页，D2.0 工作组信函投票于 2026 年 7 月完成；11 月全会讨论约 90 份评论解决文件/技术提交，并处理了 LB296 的约 800 条评论（总计 8,045 条），议题包括 MAPC（多 AP 协调）、NPCA、CoBF/CoSR、CoRTWT、漫游、P-EDCA、CoTDMA、RU/MRU 等。代表性近期评论解决文档包括 11-26/1935r1（LB296 MAPC Comment Resolutions）、11-26/2013r3（NPCA 与 CoBF 交互）、11-26/2393r0（Co-TDMA 可用带宽讨论）及 11-26/2209r3（无缝漫游评论解决，第 2 部分）。这些文档显示该项目正在进行草案评论解决，并非已定稿的实现清单。

TGbn 官方时间表将 D3.0 工作组投票列为 2027 年 1 月、D4.0 初始 IEEE SA 投票列为 2027 年 5 月、802.11 WG 最终批准列为 2028 年 3 月、RevCom/SASB 批准列为 2028 年 5 月。后续时间可能随评论解决进度调整。主要工程阻力包括多 AP 协同所需的时钟/回传/负载状态、跨厂商实现一致性、密集网络中的公平性、6 GHz 各地区可用性，以及如何证明实验室指标能转化为真实网络中的尾时延与丢包收益。

### 4.1.2 IEEE 802.11bu：把 AI Offload 服务接入 WLAN 控制面

IEEE 802.11 AI Offload Study Group 正在推动项目编号 P802.11bu，草案 PAR 标题为“Enhancements to enable Artificial Intelligence (AI) Offload”。11-26/978r10 的提议范围是为 AI Offload 服务提供 MAC 传输与信令支持，使 STA 能发现 AI 服务提供者，向 AP、具备算力的非 AP STA，或经 AP/分布系统（DS）可达的计算设备请求安全的 AI Offload 服务，并让 MAC 子层管理实体（MLME）接口供上层请求服务和取得结果。动机包括将推理放到 AP、家庭/企业边缘或附近设备，缓解眼镜、相机、机器人等终端的算力、内存、能耗和热设计限制。

这条标准化主线对 GenAI 和具身智能的价值，在于补上“发现谁能算、如何接入、会话如何维持以及 WLAN 是否需要为流量提供特殊处理”等互操作问题，而非定义模型结构或取代上层推理协议。CSD 草案明确列举机器人将视觉推理卸载到 AP/非 AP STA，以及相机将图像帧发送到 AP 上的视觉模型并接收结果等场景。AI 眼镜贡献稿 11-26/1667r2 则以语音、场景理解、翻译和 XR 辅助为例，假设模型已部署在附近的 AP、AI PC 或可经 DS 到达的边缘设备，再讨论 L2 服务发现和卸载流程。

11-26/2269r0（OPPO，Multi-stage AI computing service discovery）提出分阶段发现：信标/探测响应提供轻量的可用性信息；关联前按需查询初步能力；建立 WLAN 安全后再通过受保护信令获取模型和算力等详细信息。其设计同时讨论 AP 托管发现（AP 隐藏实际计算节点）与 AP 协助发现（STA 可识别并选择计算服务提供者），以平衡发现开销、隐私和选择自由度。

**边界与争议。** 11-26/2264r0（小米，AIO Service Establishment and WLAN Support）提出把详细任务/模型协商、服务授权、算力准入和推理数据交换留给 L3 及以上；802.11 只在确有需要时协调 QoS、直连链路或无线资源。该稿与更积极的原生 L2 服务会话提案反映了工作组仍在讨论 MAC 应承担多少语义：MAC 若理解具体模型/任务，跨层耦合和跨厂商互操作负担会上升；若完全交给上层，AI 流量识别、无线优先级和移动连续性又可能缺乏统一接口。11 月会议纪要也将网络接入认证与 AI 计算服务授权区分，并把漫游时算力端点连续性、模型预置/清理及专用 AI 流量标记列为待研究问题。隐私、服务提供者可信度、是否能证明请求的模型确实执行、跨 AP 重新授权和会话撤销也尚待具体化。

**当前阶段。** 2026 年 11 月 802.11 工作组会议纪要记录，P802.11bu PAR 和 CSD 分别以 48Y/1N/8A、51Y/1N/7A 通过“提交 IEEE 802 LMSC 审议”的工作组动议；这不是 IEEE SA 已批准 PAR，更不是标准已发布。11-26/978r10 草案把初始 SA 投票目标列为 2029 年 7 月、提交 RevCom 目标列为 2030 年 7 月，日期仍属提议。

与之相邻的 IEEE 802.11 AIML Standing Committee（AIML SC）目前负责梳理 802.11 系统中的 AI/ML 用例、技术可行性和技术报告；它属于研究/协调工作，不等于已经有 AI 驱动的空口功能标准。应把“AI 优化 Wi-Fi 网络”与“Wi-Fi 支持 AI 推理卸载”作为两条互补但不同的路线。

### 4.1.3 Wi-Fi Alliance 与 WBA：互操作、部署指导和试验

Wi-Fi Alliance 于 2024 年启动 Wi-Fi CERTIFIED 7 认证。WFA 技术页列出的 Wi-Fi 7 能力包括 6 GHz 下最高 320 MHz 信道、Multi-Link Operation（MLO）、4K-QAM、512 压缩块确认及单 STA 多 RU 调度。MLO 可利用多频段/链路进行流量负载均衡并提升吞吐和可靠性；具体终端可能采用不同 MLO 实现（例如 eMLSR 单射频动态切换），因此“支持 MLO”并不自动等于可同时发送、可把多链路峰值吞吐简单相加或在所有环境中降低时延。320 MHz 和 6 GHz 的实际可用性还取决于国家/地区法规与设备配置。

Wi-Fi Alliance 的《The state of Wi-Fi and artificial intelligence》及配套专题页把 Wi-Fi 定位为 AI 系统的连接层：机器人、摄像头、可穿戴终端和边缘算力设备通过 Wi-Fi 交换数据；实时 AI 对覆盖、稳定上行、可靠性与确定性提出更高要求。WFA 同时讨论 AI 在 Wi-Fi 网络内部用于流量预测、干扰响应和网络管理。其《The network underneath AI》认为标准功率 6 GHz 可支持远距摄像头、机器人和 AR 眼镜等较大空间覆盖场景；这是联盟对频谱方案的产业判断，具体可用性取决于地区法规、AFC/功率规则、终端功率和部署环境，不是普遍链路保证。

WBA 的 Wi-Fi 8 项目页面把目标场景列为 XR、机器人、工业自动化等对可靠性和稳定性敏感的业务，计划产出用例、商业机会和部署要求指南，并在 802.11bn 完成、Wi-Fi 8 认证可用后开展现场试验。Qualcomm 的架构博客则把 AP/网关侧边缘 AI、Wi-Fi 8 可靠连接和 Agentic AI 作为未来组合方向；这是芯片商路线图与系统架构判断。整体上，Wi-Fi 8 仍处于“标准草案演进 + 产业前期准备”，路线图或预标准芯片公告不能视为已认证、多厂商互通的商用网络。

WBA 的 AI/ML for Wi-Fi 报告及第二阶段 POC 计划主要讨论网络运维侧 AI：从被动故障排查转向预测性、主动、自优化网络，并关注数据共享与匿名化、开放互操作、基准评测、治理与可信要求。它主要属于 AI for Wi-Fi，与终端把 GenAI 推理卸载到边缘的 AI Offload 不是同一项技术。WBA 另有端到端 QoS/L4S 与 5G/Wi-Fi 融合工作，可为后续跨接入、跨边缘的体验保障提供部署指导，但不会单独解决推理算力调度和模型会话管理。

## 4.2 工业界代表实践

### 4.2.1 芯片、AP 和网络运维平台

| 生态环节                        | 代表案例                                                                                                                                                                                                                                                                                                                                                               | 落地阶段与对 GenAI 的意义                                                                                                                                                              |
| --------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Wi-Fi 芯片                    | Broadcom 于 2025 年 10 月宣布 Wi-Fi 8 芯片/知识产权生态，覆盖家庭网关、企业 AP 和移动/终端边缘，并强调硬件遥测、智能流量管理和可预测低时延                                                                                                                                                                                                                                                                             | 属厂商预标准产品公告。说明芯片厂已围绕 AI 边缘的持续上行、低时延和可靠性布局；在 802.11bn 与 Wi-Fi 8 认证完成前，不应等同于标准定稿或多厂商互通的商用部署                                                                                      |
| 企业 AP + 云管理                 | RUCKUS R770 企业级 Wi-Fi 7 AP 搭配 RUCKUS AI 云端网络保障与业务洞察                                                                                                                                                                                                                                                                                                                | 已发布的商用产品/服务，体现“AI 用于网络运维”；可提升可观测性、故障定位和 SLA 管理，但厂商材料没有证明其本身执行 GenAI 推理卸载                                                                                                      |
| 运营商 CPE                     | KT WiFi 7D 于 MWC Barcelona 2025 首次展示并由 KT 宣布推出；厂商称最高 2.8 Gbps，使用 2.4/5 GHz MLO                                                                                                                                                                                                                                                                                     | 产品发布并进行展会体验；KT 称其展台网络使用该设备。公开材料没有 XR/机器人推理的端到端时延、上行负载或任务成功率数据，适合作为商用生态/展会案例，不宜当作 AI 性能实测                                                                                      |
| XR 终端 + AP/芯片：Meta、Qualcomm | Qualcomm 与 Meta 在 MWC Barcelona 2025 以两台 Meta Quest 3 展示 PCVR 游戏的 MR 流量 QoS；头显采用 Snapdragon XR2 Gen 2 与 FastConnect Wi-Fi 6E，AP 为 Dragonwing NPro 7 参考设计并运行 Service Defined Wi-Fi；两台头显同时游戏作为基线，再叠加环境 Wi-Fi 背景流量，信道负载最高约 75%。[Qualcomm/Meta MWC25 现场说明](https://www.qualcomm.com/news/onq/2025/06/how-meta-and-qualcomm-are-showcasing-the-future-of-mr-connectivi) | 厂商公开了可量化的展会技术演示：相对无 QoS 管理的对照，拥塞时 P95 下行传输时延最高降低 35%，视频码率提升 100%。这是 AP 侧 QoS 对无线传输和 MR 媒体流的实测效果，不是 GenAI 推理、头部运动到显示（motion-to-photon）时延或具身任务成功率；来源为 Qualcomm/Meta 厂商演示，尚非独立复现 |

### 4.2.2 WBA Wi-Fi 7 现场试验：已有网络能力证据，但不是 GenAI 基准测试

| 场景与参与方                                               | 公开试验条件/结果                                                                                                                                                                                                                                                                    | 证据边界                                                                                               |
| ---------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| 企业办公室：AT&T、Ruckus Networks、Intel，Wi-Fi 7 MLO Phase 2 | 商用级 Ruckus AP 配 Intel BE200 Wi-Fi 7 客户端，采用 eMLSR；在真实办公室、多客户端、混合吞吐/RTP 流量和 6 GHz 同信道干扰下测试。WBA 报告最高下行吞吐提升 75%、上行提升 116%；无干扰场景最高分别提升 42% 和 139%；下/上行时延最高分别降低 44% 和 66%。最大收益出现在企业常见的 40 MHz 配置。[WBA 试验报告](https://wballiance.com/wi-fi-7-mlo-trial-att-ruckus-intel-enterprise/) | 这是与实时语音、视频、远程桌面及交互式 AI 较接近的真实网络证据；指标针对无线网络流量，不是大模型首 token 时延、推理完成时间或 Agent 成功率。所有“最高”值受具体配置和测试条件约束 |
| 多户住宅：LG U+、Intel                                     | WBA 报告最高 4.9 Gbps，测试 2.4/5/6 GHz，6 GHz 使用 LPI；与 Wi-Fi 6 方案比较，用以验证拥挤住宅中的吞吐、稳定性与干扰表现。[WBA 试验公告](https://wballiance.com/wireless-broadband-alliance-announces-wi-fi-7-trials-achieving-4-9-gbps-and-improved-stability-over-wi-fi-6-in-multi-dwelling-environments/)            | 运营商/芯片商现场试验，不等于全网已部署；公开新闻摘要未给出 GenAI 专项流量或完整时延分布                                                   |
| 独栋住宅：CableLabs、Intel                                 | 约 4,500 平方英尺、两层住宅；Wi-Fi 7 对比 Wi-Fi 6E，公开 TCP 吞吐最高 3.5 Gbps，测试覆盖 5/6 GHz 和室内不同固定位置。[WBA 试验公告](https://wballiance.com/wireless-broadband-alliance-announces-residential-wi-fi-7-field-trial-with-unprecedented-results-of-up-to-3-5-gbps/)                                     | 真实住宅覆盖与吞吐试验；其 Phase 1 重点不是 AI 推理或 MLO，不能据峰值吞吐直接推出多模态实时体验                                           |
| 住宅 MLO 后续阶段：CableLabs、Intel                          | 在约 4,500 平方英尺真实住宅中以三频 Wi-Fi 7 AP 和 BE200 客户端验证 eMLSR；同信道 6 GHz 干扰下，聚合吞吐最高约为单链路的 2 倍；应用层时延降低 35–48%，MAC 层抖动降低最高 40%。[WBA 试验报告](https://wballiance.com/wi-fi-7-mlo-trial-cablelabs-intel-residential/)                                                                         | 属现场 MLO 试验，且报告涉及 XR 与云游戏的网络需求；仍未测 GenAI 推理和任务成功率，也未提供端到端视觉/语言推理 KPI                                |

这些试验把研究关注点从“最高 PHY 速率”推进到干扰下的上行、尾时延和连接连续性。对于生成式 AI，尤其是视觉语言模型、语音助手和具身智能，终端向边缘发送视频帧、图像、语音或传感器数据往往会形成突发上行；因此 MLO 的频谱分集与链路切换、企业 40 MHz 下的拥塞表现和多 AP 漫游，可能比理想信道下的峰值下载速率更有工程价值。

### 4.2.3 XR、AI 眼镜与具身智能：需求明确，商用端到端证据仍薄弱

联盟材料和标准提案正在把这些设备纳入 Wi-Fi 演进讨论：Wi-Fi Alliance 的 AI 页面列出机器人、远距摄像头和 AR 眼镜；WBA Wi-Fi 8 项目列出 AR/VR/XR、机器人和工业 IoT；IEEE 802.11bu CSD 提及机器人视觉推理卸载；Huawei 的 11-26/1667r2 以 AI 眼镜为例，提出将眼镜采集的场景/语音数据交给附近 AP、AI PC 或边缘计算端处理。Qualcomm 的 MWC25 案例则是已公开参数的 XR 无线演示：两台 Quest 3 同连 Dragonwing NPro 7 AP，在背景 Wi-Fi 流量造成拥塞的条件下比较 QoS 开/关，报告 P95 下行传输时延和媒体码率增益。

证据仍有明确边界：该 Demo 展示 PCVR 游戏的 MR 流媒体传输，使用 Wi-Fi 6E 与 AP 侧 QoS 调度，不是头显运行 GenAI 的推理卸载实测；公开材料也未给出空口频宽、具体频段、干扰源与可独立复现的完整数据。因此它可作为“XR 媒体流对拥塞敏感，AP 侧可用服务分类和排队/调度改善无线传输”的现场证据，但不能外推为 GenAI 首响应、端到端推理时间、motion-to-photon 时延或机器人任务成功率已得到验证。本次补充检索未发现 CES 官方或厂商材料同时披露类似的 XR/机器人 Wi-Fi 配置、对照条件和量化指标；因此将 MWC25 作为可核验案例，CES 仅保留为后续跟踪窗口。

智能眼镜的产业路线还呈现两种互补架构。Qualcomm 在 AWE 2025 公开展示 RayNeo X3 Pro 上本地运行 Llama 1B，采用 Snapdragon AR1+ Gen 1，不依赖手机、云或互联网（[Qualcomm 演示说明](https://www.qualcomm.com/news/onq/2025/06/a-worlds-first-on-glass-gen-ai-demo-qualcomms-vision-for-smart-glasses)）；它证明轻量端侧 GenAI 可现场演示，但与 Wi-Fi 空口性能无关。与之相对，IEEE 802.11bu 提案及 AI 眼镜贡献稿探索把较重任务卸载到邻近 AP、AI PC 或 DS 后边缘。评估系统时应分别测量端侧能耗/热/响应和卸载链路的上行负载、无线时延、边缘推理时延及任务质量。

### 4.2.4 对本项目的启发

1. **把网络指标和模型体验同时测量。** 在 Wi-Fi 侧记录上/下行吞吐、抖动、P95/P99 RTT、丢包、漫游中断、重传、MLO 链路切换和并发负载；在 AI 侧记录首 token/首帧时延、任务完成时间、帧年龄、推理超时和任务成功率。Wi-Fi KPI 的改善不能代替端到端 GenAI 体验数据。
2. **以真实业务流量设计测试。** 分别覆盖连续摄像头/VLM 上行、语音对话、Agent 多轮往返、具身智能控制和多终端并发；测试混合背景流量、遮挡、同信道干扰、拥挤住宅及企业常见窄信道，而非只测空载单用户峰值。
3. **把“算力端点”和“接入 AP”分开建模。** AI 服务可以在 AP、非 AP STA 或 DS 后的边缘服务器上。需要分别验证服务发现、算力准入、AP 选择、QoS/MLO 资源处理、漫游后端点连续性和失败回退，避免把 WLAN 关联成功误当成模型服务可用。
4. **对齐标准化边界。** 关注 P802.11bu 如何在安全服务发现/MLME、无线流量识别与上层模型会话之间划界；同时关注 802.11bn 的 MAPC、低时延接入、CoTDMA 和漫游评论解决。项目原型可先用上层服务 API 与可观测的 WLAN QoS/MLO 联动，保留对后续标准接口的替换空间。
5. **明确展会证据等级和安全要求。** Demo 至少记录终端、AP/芯片、频段/带宽、拓扑、干扰、算力位置和重复次数；对摄像头/眼镜数据还应测量服务认证、加密、数据留存、模型端点可信度和漫游撤销。公开演示未披露这些信息时，只将其作为生态动向。

## 主要参考资料

### IEEE 与 Mentor

1. IEEE 802.11 TGbn 官方背景、KPI、进度及会议记录：[TGbn UHR Group Information Update](https://www.ieee802.org/11/Reports/tgbn_update.htm)。
2. 代表性 802.11bn 技术贡献： [11-23/1981r4](https://mentor.ieee.org/802.11/dcn/23/11-23-1981-04-00bn-multi-link-based-multi-ap-coordination-for-low-latency-traffic.pptx)、[11-23/1912r2](https://mentor.ieee.org/802.11/dcn/23/11-23-1912-02-00bn-coordinated-tdma-procedure.pptx)、[11-23/1871r5](https://mentor.ieee.org/802.11/dcn/23/11-23-1871-05-00bn-m-ap-coordinated-transmission-framework.pptx)、[11-23/2084r1](https://mentor.ieee.org/802.11/dcn/23/11-23-2084-01-00bn-enhanced-r-twt-for-uhr.pptx)、[11-23/1886r3](https://mentor.ieee.org/802.11/dcn/23/11-23-1886-03-00bn-preemption-techniques-to-meet-low-latency-ll-targets.pptx)、[11-23/2126r3](https://mentor.ieee.org/802.11/dcn/23/11-23-2126-03-00bn-low-latency-channel-access-follow-up.pptx)、[11-23/2157r2](https://mentor.ieee.org/802.11/dcn/23/11-23-2157-02-00bn-seamless-roaming-within-a-mobility-domain.pptx)。
3. IEEE 802.11 AI/ML Standing Committee：[官方工作组页面](https://www.ieee802.org/11/Reports/aiml_update.htm)。
4. AI Offload PAR/CSD 草案及会议纪要：[11-26/978r10](https://mentor.ieee.org/802.11/dcn/26/11-26-0978-10-0aio-initial-par-discussion.docx)、[11-26/979r11](https://mentor.ieee.org/802.11/dcn/26/11-26-0979-11-0aio-initial-csd-discussion.docx)、[2026 年 11 月会议纪要 11-26/2389r0](https://mentor.ieee.org/802.11/dcn/26/11-26-2389-00-0aio-aio-sg-november-2026-plenary-meeting-minutes.docx)。
5. AI Offload 技术贡献：[多阶段服务发现 11-26/2269r0](https://mentor.ieee.org/802.11/dcn/26/11-26-2269-00-0aio-multi-stage-ai-computing-service-discovery.pptx)、[服务建立与 WLAN 支持 11-26/2264r0](https://mentor.ieee.org/802.11/dcn/26/11-26-2264-00-0aio-aio-service-establishment-and-wlan-support.pptx)、[AI 眼镜框架 11-26/1667r2](https://mentor.ieee.org/802.11/dcn/26/11-26-1667-02-0aio-aio-framework-for-ai-glasses.pptx)。

### Wi-Fi Alliance 与 WBA

6. [Wi-Fi Alliance Wi-Fi/MAC-PHY 与 Wi-Fi 7/8 能力页面](https://www.wi-fi.org/wi-fi-macphy)；[AI 与 Wi-Fi 专题](https://www.wi-fi.org/artificial-intelligence-ai)及[AI 专题资源目录](https://www.wi-fi.org/artificial-intelligence-ai-resources)，包括《The state of Wi-Fi and artificial intelligence》《Aligning AI and Wi-Fi》《The network underneath AI》。
7. [WBA Wi-Fi 8 项目页](https://wballiance.com/wi-fi-8/)；[WBA AI/ML for Wi-Fi 报告](https://wballiance.com/ai-ml-for-wi-fi-report/)及[第二阶段 POC 项目](https://wballiance.com/ai-ml-for-wi-fi-phase-2-pocs/)。
8. [AT&T/Ruckus/Intel 企业 Wi-Fi 7 MLO 现场试验](https://wballiance.com/wi-fi-7-mlo-trial-att-ruckus-intel-enterprise/)；[CableLabs/Intel 住宅 MLO 试验](https://wballiance.com/wi-fi-7-mlo-trial-cablelabs-intel-residential/)，含同信道干扰、吞吐、应用层时延和 MAC 层抖动结果。
9. [CableLabs/Intel 住宅 Wi-Fi 7 试验公告](https://wballiance.com/wireless-broadband-alliance-announces-residential-wi-fi-7-field-trial-with-unprecedented-results-of-up-to-3-5-gbps/)；[LG U+/Intel 多户住宅试验公告](https://wballiance.com/wireless-broadband-alliance-announces-wi-fi-7-trials-achieving-4-9-gbps-and-improved-stability-over-wi-fi-6-in-multi-dwelling-environments/)。
10. [KT WiFi 7D 的 MWC25 展示与产品公告](https://wballiance.com/kt-unveils-koreas-first-wi-fi-7-router-at-mwc25/)；[Broadcom Wi-Fi 8 芯片公告](https://wballiance.com/broadcom-introduces-industrys-first-wi-fi-8-silicon-ecosystem-powering-the-ai-era/)；[RUCKUS R770 与 RUCKUS AI](https://wballiance.com/ruckus-networks-leads-the-wi-fi-7-revolution-with-the-r770-access-point-the-first-enterprise-class-wi-fi-7-solution-driven-by-ruckus-ai/)。
11. [Qualcomm/Meta MWC25 MR Wi-Fi QoS 演示](https://www.qualcomm.com/news/onq/2025/06/how-meta-and-qualcomm-are-showcasing-the-future-of-mr-connectivi)；[Qualcomm AWE25 RayNeo X3 Pro 端侧 GenAI 演示](https://www.qualcomm.com/news/onq/2025/06/a-worlds-first-on-glass-gen-ai-demo-qualcomms-vision-for-smart-glasses)；[Qualcomm Wi-Fi 8 与 Agentic AI 架构博客](https://www.qualcomm.com/news/onq/2025/12/framework-for-next-gen-connectivity-wi-fi-8-agentic-ai)。
