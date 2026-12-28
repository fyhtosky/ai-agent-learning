# Week 3 计划：从单体 Agent 到生产级系统（W3-D1 ~ W3-D7）

> 三周叙事线：Week 1 造出发动机（手写循环）→ Week 2 换上框架底盘（LangGraph + RAG + 评估）→ **Week 3 把车开上公路（标准化、协作、可观测、上线）**

## 本周目标

| 能力 | 对应日 | 面试关键词 |
|---|---|---|
| MCP 协议（手写协议层，不只是调 SDK） | D1-D2 | "我手写过 JSON-RPC 消息循环" |
| Multi-agent 协作（supervisor + 并行子任务） | D3-D4 | "我实测过多智能体并行提速" |
| 可观测性（trace/成本归因） | D5 | "每次对话都有完整调用链回放" |
| 部署上线（Docker + 公网可访问） | D6 | "我的 agent 手机上能聊" |
| 收官串联（三周叙事 + 全链路回归） | D7 | 三周故事线成稿 |

## 复用资产盘点（Week 1/2 的东西这周全部派上用场）

- `minagent/tools/registry.py` 的 `@registry.tool` → D1 作为 MCP server 的工具源
- `agent.py` 循环 → D2 动态接入外部 MCP 工具（对比 Week1 硬编码注册）
- `lessons/d12_rag_modes.py` 的 LangGraph 底座 → D3/D4 改造成多智能体
- `lessons/d13_evaluate.py` 评估体系 → D7 全链路回归
- 前端 SSE 页面 → D6 部署的展示面

## 学习纪律（不变）

1. **每日可验证交付**，实跑通过才算数
2. **AI 讲概念、审代码，不代写核心实现**——本周核心实现指：MCP 消息循环与三个方法处理、supervisor 路由逻辑、并行派发、tracing 埋点
3. 笔记自己话写，⭐ 段合上笔记能自讲
4. ruff 清零；sys.path 引导陷阱沿用 Week 2 的规矩（stdlib 后、第三方前，后续导入 noqa: E402）
5. 协议细节**以抓包实测为准**，文档与实测冲突时信实测（Week 1 传统）

---

## W3-D1（12-28）：手写 MCP Server——把工具系统标准化

- **为什么先 MCP**：直接复用你的 registry；MCP 是当前行业工具标准，求职热词；协议小到一天能手写完
- **概念清单**：MCP 解决什么问题（M×N 集成 → M+N）；JSON-RPC 2.0 帧（id/method/params/result/error）；stdio 传输 = 按 JSON 行读写；initialize 握手；notifications/initialized；tools/list；tools/call（入参 `{name, arguments}` → 出参 `{content:[{type:"text",...}]}`）
- **动手**：`minagent/mcp_server.py`——stdlib 手写（不用 mcp SDK），把 registry 的 7 个工具暴露出去
- **验收**（两道，缺一不可）：
  1. 手动管道测试：`echo '<initialize JSON>' | python -m minagent.mcp_server` 能吐出合法响应
  2. 真实客户端：`claude mcp add` 接进 Claude Code，让它调用你的工具成功
- **笔记**：`notes/2026-12-28-w3d1.md`

## W3-D2（12-29）：MCP Client——让 Agent 动态发现工具

- **概念**：client 侧生命周期；子进程 stdio 管理；工具动态发现与注册；命名空间冲突（本地 tool 和 MCP tool 同名怎么办）
- **动手**：`minagent/mcp_client.py`：启动时拉起 MCP server 子进程 → tools/list → 动态注册进 registry
- **关键实验**：往 MCP server 加一个新工具，**不改 agent 一行业务代码**，重启即用——和 Week 1 硬编码注册对比，这就是标准化的价值实证
- **验收**：对话中 agent 成功调用经由 MCP 发现的工具
- **笔记**：`notes/2026-12-29-w3d2.md`

## W3-D3（12-30）：Multi-agent——Supervisor 模式

- **概念**：为什么拆多 agent（上下文隔离：每个专家只带自己的工具和 system prompt，不被无关历史污染）；supervisor-router 模式；handoff 语义；共享状态 vs 私有状态
- **动手**：LangGraph：supervisor 节点 + 2-3 个专家节点（如 research 专家挂 retrieve_notes、coder 专家挂 shell/read/write）
- **验收**：三类问题正确路由；故意喂一个模糊问题，观察 supervisor 的路由与纠错行为
- **笔记**：`notes/2026-12-30-w3d3.md`

## W3-D4（12-31）：Multi-agent——并行子任务与汇总

- **概念**：map-reduce 式并行；LangGraph Send API（动态派发 N 个并行分支）；结果合并策略
- **实验**：并行两路子任务 vs 串行执行，用 trace 时间戳对比耗时——并行提速要有数据证据
- **验收**：trace 里能看到两个子任务时间重叠
- **笔记**：`notes/2026-12-31-w3d4.md`

## W3-D5（1-1）：可观测性——让 Agent 看得见

- **概念**：trace/span 模型；为什么 print 日志不够（无结构、无关联、无成本）；成本归因（每次会话烧多少钱、烧在哪）
- **动手**：轻量 tracer（JSON 落盘）：每次会话生成一条完整 trace，含每次 LLM 调用（耗时/token/成本）与每次工具调用（耗时/入参摘要/结果摘要）
- **验收**：一次对话 → 一条 trace 文件，能按时间线回放整个决策过程
- **笔记**：`notes/2026-01-01-w3d5.md`

## W3-D6（1-2）：部署上线

- **概念**：Docker 镜像与分层；环境一致性（"我这能跑"的终结）；密钥不进镜像（.env / 环境变量）；进程管理
- **动手**：Dockerfile + docker-compose（minagent 服务 + 前端）；本地跑通
- **公网**：有云服务器 → 直接部署；没有 → 内网穿透（如 cloudflare tunnel）临时公网
- **验收**：**手机访问 URL 和你的 agent 完成一次带 RAG 的对话**
- **笔记**：`notes/2026-01-02-w3d6.md`

## W3-D7（1-3）：收官——串联与回归

- README 更新为三周进化史
- 全链路回归：22 题评估重跑（对比 Week 2 分数）+ MCP 链路 + 多 agent 链路 + trace 链路
- **面试叙事成稿**：`notes/week3-面试叙事.md`——三周故事线 + 每个技术点 → 实验证据索引
- 遗漏修补日

---

## 裁剪预案

7 天吃紧时：D5 并入 D6（tracer 只做 JSON 落盘，不做查看页）；D4 可选做。**底线：D1-D3 + D6。**

## 风险提示

- MCP 协议版本细节以官方 spec + 抓包为准
- D3 是本周新概念密度最高的一天，卡住就把 supervisor 拆成"先硬编码路由，再换 LLM 路由"两步走
