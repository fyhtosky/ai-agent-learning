# MiniAgent — 从零手写的 Tool-Use Agent（无框架）

> 不借助 LangChain/LangGraph，纯手写实现 agent 循环、工具系统、上下文管理与流式交互。
> 目标：彻底搞懂"框架到底帮你做了什么"——这是 Agent 岗面试的第一道分水岭。
> **Week 1 已完成并全量验证**：多轮工具调用、并行执行、上下文裁剪、重试与部分输出保护、SSE 直播。

## 功能特性

- 🔧 **7 个工具**：读/写文件、目录探索、Shell 执行（危险命令拦截 + 超时强杀）、网页搜索（mock）、危险检测
- 🔁 **Agent 循环**：多轮"调用工具 → 结果回填 → 再决策"，直到模型自主收尾；轮数保护 + 重复调用检测
- 📦 **schema 自动生成**：`@registry.tool` 装饰器从函数签名 + 类型注解 + docstring 自动生成工具协议
- 🛡️ **防御性执行**：工具的任何错误转为字符串回传给模型（错误 = 环境反馈，模型自修，不杀死循环）
- ✂️ **上下文管理**：token 估算 + 原子组裁剪（tool_calls 与结果成对，永不拆散）+ 超大结果占位降级
- 🔁 **重试机制**：网络/429 指数退避；**部分输出保护**（已展示给用户的内容失败后不重试，防重复显示）
- 📡 **SSE 直播**：思考/工具调用/结果/回答全过程流式推送，Vue 3 前端实时渲染
- 🧪 **可验证**：每个模块自带断言自测；失败路径用测试替身确定性触发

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
                 GLM API (推理模型)      messages 剧本        builtin 五工具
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
│   ├── tools/
│   │   ├── registry.py           # @tool 装饰器 + schema 自动生成 + 防御性执行
│   │   └── builtin.py            # 5 个内置工具（read/write/list/shell/search）
│   ├── context.py                # token 估算 + 原子组分组 + trim + 配对安全网
│   ├── server.py                 # FastAPI + SSE（asyncio.Queue 桥接）+ 静态托管
│   ├── cli.py                    # 终端 REPL
│   ├── config.py                 # 配置中心（.env 锚定，CWD 无关）
│   └── errors.py                 # 错误语义（可重试/不可重试/循环保护）
├── lessons/                      # D1-D4 每日练习（自包含脚本）
│   ├── d1_fastapi_basics.py      # FastAPI + SSE
│   ├── d2_llm_api.py             # LLM API：调用/流式/usage/成本
│   ├── d3_structured_output.py   # 结构化输出 + 失败自修复
│   ├── d4_tool_calling.py        # 手写 schema + 手写工具循环
│   └── exp_memory.py             # 实验：LLM 无状态五轮对照证明
├── demo-todo/                    # 终极验收产物（Agent 自主生成的前端 TODO 应用）
├── notes/                        # 7 篇学习笔记
│   └── week1-知识全景.md          # ★ 全周知识地图 + 30 道面试自问答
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

## 实现过程（D1-D7）

| 天 | 交付 | 关键产出 |
|---|---|---|
| D1 | FastAPI + SSE 手写 | 流式契约 + `od -c` 字节级调试 |
| D2 | LLM API 实验 + 成本估算 | 推理模型 internals / temp=0 不确定性 |
| D3 | 结构化输出 + 自修复 | schema 约束 + 错误回喂重试 |
| D4 | 手写 Function Calling | schema 结构 / 并行调用兼容 |
| D5 | registry + LLM 客户端 | schema 自动生成 / 分桶拼装 / 指数退避重试 |
| D6 | 内置工具 + 上下文管理 | 安全三层 / 原子组裁剪 / 配对安全网 |
| D7 | 终极组装 + Vue 3 工程 | 三层缝合 / SSE 直播 / 前后端分离 |

📖 完整知识地图（含 30 道面试自问答）见 [`notes/week1-知识全景.md`](notes/week1-知识全景.md)。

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

- 你的 agent 循环伪代码长什么样？（必须脱口而出）
- 流式响应里 tool_calls 是怎么拼装的？（index 分桶、id/name 赋值、arguments 累加）
- 工具执行报错你怎么处理？为什么抛给模型而不是直接失败？
- 上下文超限怎么处理？裁剪时 tool_calls 的成对关系怎么保证？
- 已输出一半的内容失败了，为什么不能重试？（部分输出保护）
- 如果不用框架重写你要多久？（答：一周，然后反手讲你踩过的坑）
