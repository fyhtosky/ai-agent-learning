# MiniAgent — 从零手写 → LangGraph 重构 → RAG 知识增强（两周进化史）

> 不借助框架从零手写 Agent 循环，再用 LangGraph 重构，加上 RAG 知识增强和评估体系。
> 目标：**先手写再重构**——既能说清框架每一层在替你做什么，又能拿出一手写的循环对照，
> 这是 Agent 岗面试里最能证明深度的方式。
> **两周全部完成并验证**：Week 1 手写版全链路 ✅ ｜ Week 2 LangGraph 重构 + RAG + 评估 ✅

## 两周进化史

```
Week 1（手写原理）
  D1 FastAPI+SSE → D2 LLM API → D3 自修复 → D4 工具循环
  → D5 registry+客户端 → D6 内置工具+上下文 → D7 终极组装（手写 MiniAgent）

Week 2（框架重构 + 知识增强）
  D8 LangGraph 三种姿势 → D9 checkpointer 持久化 → D10 interrupt 人工审批
  → D11 手写向量库 → D12 RAG 接入 Agent → D13 评估体系 → D14 收官发布
```

## 功能特性

### 核心（Week 1 手写 + Week 2 重构）

- 🔁 **Agent 循环双实现**：纯 Python 手写版（agent.py）+ LangGraph 实验版（lessons/d8）——两种姿势都跑通
- 🔧 **7+1 个工具**：读/写文件、目录探索、Shell 执行（危险拦截+超时强杀）、网页搜索（mock）、**学习笔记检索（RAG）**、重复调用检测
- 📦 **schema 自动生成**：`@registry.tool` 从函数签名 + 类型注解 + docstring 自动生成工具协议
- 🛡️ **防御性执行**：工具错误转为字符串回传给模型（错误 = 环境反馈，模型自修，不杀死循环）
- ✂️ **上下文管理**：token 估算 + 原子组裁剪（tool_calls 与结果永不拆散）+ 超大结果占位降级
- 🔁 **重试 + 部分输出保护**：指数退避；已展示给用户的内容失败后不重试（防重复显示）
- 📡 **SSE 直播**：全过程流式推送，Vue 3 前端实时渲染

### Week 2 新增

- 💾 **checkpointer 持久化**：跨进程恢复记忆（MemorySaver/SqliteSaver）+ thread_id 会话隔离
- ✋ **interrupt 人工审批**：危险操作暂停等人类决策（可编程审批 vs 黑名单硬拦截）
- 🚫 **重复调用检测**：连续 3 次相同 (工具名, 参数) → 注入提醒让模型换策略（防死循环守卫）
- 🔍 **RAG 知识检索**：手写迷你向量库（语义 + 字符 bigram 关键词双路 + RRF 混合）+ 语料策展 + 查询扩展
- 🌐 **双模式 RAG 接入**：agentic（模型自主检索）vs 管线（确定性先检索后生成）
- 📊 **评估体系**：22 题评估集（事实/机制/对比/边界四题型）+ LLM-as-judge 三维度打分 + 检索命中判定
- 🗂️ **报告管理**：历史归档（时间戳改名）+ 最新报告固定路径

## 架构

```
浏览器 (Vue 3 + Vite)
   │  POST /api/chat ── 响应 text/event-stream
   ▼
FastAPI server.py ──asyncio.Queue 桥接──> MiniAgent.run()  (agent.py)
                                            │
                        ┌───────────────────┼───────────────────┐
                        ▼                   ▼                   ▼
              llm_client.gotcha         context.trim         registry.execute
             (流式/重试/增量拼装)      (估算/分组/裁剪/配对)    (schema 自动生成/防御执行)
                        │                   │                   │
                        ▼                   ▼                   ▼
                 GLM API (推理模型)      messages 剧本     builtin 工具 + retrieve_notes(RAG)
                                                             (run_shell 安全拦截)
```

一条用户消息穿过的全部层：**SSE 解析（前端）→ Queue → agent 循环 → trim → gotcha(重试) → 流式拼装 → GLM → tool_calls 分桶 → 翻译回协议 dict → registry 执行 → 结果回填 → 下一轮 → done 帧**。

## 目录结构

```
week1-minagent/
├── frontend/                     # Vue 3 + Vite 前端工程
│   ├── src/
│   │   ├── App.vue               # 组装层
│   │   ├── components/           # ChatLog（事件渲染+自动滚动）/ ChatInput / ToolCard
│   │   └── composables/
│   │       └── useAgentChat.js   # SSE 解析 + 事件分发 + 状态（组合式函数）
│   ├── vite.config.js            # dev 时 /api → 8000 代理
│   └── dist/                     # 构建产物（gitignore，由 FastAPI 托管）
├── minagent/                     # Python 后端
│   ├── agent.py                  # ★ Agent 循环（trim → gotcha → 工具执行 → 回填 → 收尾）
│   ├── llm_client.py             # LLM 客户端（流式/tool_calls 拼装/重试退避/部分输出保护）
│   ├── rag.py                    # ★ RAG 检索模块（语料策展/查询扩展/混合检索/retrieve_notes 工具）
│   ├── tools/
│   │   ├── registry.py           # @tool 装饰器 + schema 自动生成 + 防御性执行
│   │   └── builtin.py            # 内置工具（read/write/list/shell/search/broken_tool 实验）
│   ├── context.py                # token 估算 + 原子组分组 + trim + 配对安全网
│   ├── server.py                 # FastAPI + SSE（asyncio.Queue 桥接）+ 静态托管
│   ├── cli.py                    # 终端 REPL
│   ├── config.py                 # 配置中心（.env 锚定，CWD 无关）
│   └── errors.py                 # 错误语义（可重试/不可重试/循环保护）
├── lessons/                      # D1-D13 每日练习（自包含脚本）
│   ├── d1_fastapi_basics.py      # FastAPI + SSE
│   ├── d2_llm_api.py             # LLM API：调用/流式/usage/成本
│   ├── d3_structured_output.py   # 结构化输出 + 失败自修复
│   ├── d4_tool_calling.py        # 手写 schema + 手写工具循环
│   ├── exp_memory.py             # 实验：LLM 无状态五轮对照证明
│   ├── d8_langgraph_intro.py     # LangGraph 入门（三种姿势）
│   ├── d9_checkpoint.py          # checkpointer 持久化（四场景）
│   ├── d10_interrupt.py          # interrupt 人工审批（四场景）
│   ├── d11_vector_store.py       # 手写向量库（v2 混合检索）
│   ├── d12_rag_modes.py          # RAG 接入 Agent 双模式
│   ├── d13_evaluate.py           # 评估跑批（22 题）
│   └── eval_set.json             # 22 题评估集（四题型 + 标准答案）
├── demo-todo/                    # 终极验收产物（Agent 自主生成的前端 TODO 应用）
├── notes/                        # 学习笔记
│   ├── week1-知识全景.md          # ★ Week 1 知识地图 + 30 道面试自问答
│   ├── week2-知识全景.md          # ★ Week 2 知识地图（LangGraph/RAG/评估）
│   └── 2026-12-XX-dN.md          # 每日笔记（D1-D13）
├── lessons/eval_report.md        # ★ RAG 质量评估报告（D13 产出）
├── .env.example                  # 配置模板（真实 .env 不入库）
├── pyproject.toml / uv.lock
└── README.md
```

## 快速启动

### 前置准备（一次性）

```bash
# 后端依赖（uv）+ 前端依赖（npm）
uv sync
cd frontend && npm install && cd ..

# 配置 API Key（智谱/DeepSeek/Qwen 均可，OpenAI 兼容协议）
cp .env.example .env      # 编辑 .env 填入真实 key
```

### 方式一：生产/演示（单进程）—— 录屏与部署用

```bash
# ① 构建前端（首次或前端有改动时）
cd frontend && npm run build && cd ..

# ② 起后端（自动托管前端构建产物）
uv run uvicorn minagent.server:app --reload

# 浏览器打开 http://127.0.0.1:8000
```

### 方式二：前后端分离开发（热更新）—— 改代码用

```bash
# 终端 1：后端（8000 端口）
uv run uvicorn minagent.server:app

# 终端 2：前端（5173 端口，/api 自动代理到 8000，改代码即时生效）
cd frontend && npm run dev

# 浏览器打开 http://127.0.0.1:5173
```

### 方式三：终端 REPL

```bash
uv run python -m minagent.cli
你> 现在几点了？另外帮我算一下 (128+472)*3
```

### 验证前端改动（不启服务快速检查）

```bash
cd frontend && npm run build     # 构建通过 = 语法/依赖无误
```

## SSE 事件契约

`POST /api/chat`，body `{"message": "..."}`，响应 `text/event-stream`：

| 事件 | data 格式 | 含义 |
|---|---|---|
| `status` | `{"message": "..."}` | 阶段提示（第 N 轮等） |
| `token` | `{"text": "..."}` | 模型文本增量 |
| `tool_call` | `{"name": "...", "arguments": {...}}` | 发起工具调用 |
| `tool_result` | `{"name": "...", "result": "..."}` | 工具执行结果 |
| `error` | `{"message": "..."}` | 出错 |
| `done` | `{}` | 本轮结束 |

另有 `GET /api/health` 健康检查。

## 实现过程（D1-D14，两周）

### Week 1（手写原理）

| 天 | 交付 | 关键产出 |
|---|---|---|
| D1 | FastAPI + SSE 手写 | 流式契约 + `od -c` 字节级调试 |
| D2 | LLM API 实验 + 成本估算 | 推理模型 internals / temp=0 不确定性 |
| D3 | 结构化输出 + 自修复 | schema 约束 + 错误回喂重试 |
| D4 | 手写 Function Calling | schema 结构 / 并行调用兼容 |
| D5 | registry + LLM 客户端 | schema 自动生成 / 分桶拼装 / 指数退避重试 |
| D6 | 内置工具 + 上下文管理 | 安全三层 / 原子组裁剪 / 配对安全网 |
| D7 | 终极组装 + Vue 3 工程 | 三层缝合 / SSE 直播 / 前后端分离 |

📖 Week 1 知识地图见 [`notes/week1-知识全景.md`](notes/week1-知识全景.md)。

### Week 2（LangGraph 重构 + RAG）

| 天 | 交付 | 关键产出 |
|---|---|---|
| D8 | LangGraph 三种姿势 | create_agent / 手写 StateGraph / 概念映射表 |
| D9 | checkpointer 持久化 | 跨进程恢复记忆实证 / thread_id 会话隔离 |
| D10 | interrupt 人工审批 | 节点重跑语义 / 副作用探针 / 重复调用检测 |
| D11 | 手写向量库 | embedding 原理 / 语料策展 / 八查询评估 |
| D12 | RAG 接入 Agent 双模式 | agentic 自主检索实证 / 管线确定性 / 引用溯源 |
| D13 | 评估体系 | 22 题评估集 + LLM-as-judge + **评估体系盲区发现** |
| D14 | 收官发布 | 本 README / 知识地图 / 录屏 / merge |

📖 Week 2 知识地图见 [`notes/week2-知识全景.md`](notes/week2-知识全景.md)。

## ⭐ 评估结果（D13 产出，22 题全量）

| 维度 | 分数 | 判定 |
|---|---|---|
| 忠实度 | 4.91/5 | 零编造（3 题轻微推测扣 1 分） |
| 相关性 | 5.00/5 | 满分 |
| 完整性 | 4.59/5 | 要点覆盖良好 |
| 检索命中率 | 68% (15/22) | 扣除 3 道边界题（判定方法不适用）后实际覆盖良好 |

完整报告见 [`lessons/eval_report.md`](lessons/eval_report.md)（逐题明细含 judge 理由）。

## ⭐ 终极验收（已通过）

在对话界面输入一句话：

```
请在 ./demo-todo 目录创建一个 TODO 应用的骨架：index.html、style.css、app.js，
index.html 要正确引用另外两个文件，app.js 里实现一个 addTodo 函数。
```

Agent 自主完成：**探索目录 → 写入三个文件 → 逐个回读验证 → 汇报结果**，全程无人工干预。
（附带实验：首次运行时 Agent 自主解读任务，交付了一个带测试的 Python TODO 项目——
关于"任务歧义与模型自由度"的完整分析见 `notes/2026-12-15-d3.md` 与知识地图第十节。）

## 面试预警：这个项目会被问什么

### Agent 循环与协议
- 你的 agent 循环伪代码长什么样？（必须脱口而出）
- 流式响应里 tool_calls 是怎么拼装的？（index 分桶、id/name 赋值、arguments 累加）
- 工具执行报错你怎么处理？为什么抛给模型而不是直接失败？
- 上下文超限怎么处理？裁剪时 tool_calls 的成对关系怎么保证？
- 已输出一半的内容失败了，为什么不能重试？（部分输出保护）
- 如果不用框架重写你要多久？（答：一周，然后反手讲你踩过的坑）

### LangGraph 与 RAG
- 手写循环和 LangGraph 的 StateGraph 有什么区别？（编排声明式化/reducer/条件边）
- checkpointer 的价值？跨进程恢复怎么实现的？
- interrupt 和黑名单拦截的区别？（可编程审批 vs 硬拦截）
- resume 后节点怎么执行？（从头重跑→副作用 placement）
- embedding 模型和 LLM 有什么区别？（Encoder vs Decoder/对比学习/RAG 分工）
- RAG 检索不准怎么排查？（语料污染/词汇对齐/混合检索——D11 三课题）
- 语料策展的权衡？（去重 vs 术语载体保留；判定标准=唯一载体）
- agentic RAG 和管线 RAG 怎么选？（自主 vs 确定；生产=混合）
- 怎么评估 RAG 质量？（三维度 LLM-as-judge + 检索命中 + 边界题诚实拒绝判定）
- 评估体系怎么迭代？（跑批→暴露判定方法盲区→分题型 V2）
