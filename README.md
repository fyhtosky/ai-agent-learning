# MiniAgent — Week 1 项目：从零手写一个 Agent（不使用任何框架）

> 这是求职作品集的项目①。目标：**不借助 LangChain/LangGraph，纯手写 agent 循环**，
> 彻底搞懂"框架到底帮你做了什么"——这是 Agent 岗面试的第一道分水岭。

## ⚠️ 学习红线

**AI 可以帮你：解释概念、审查你写完的代码、陪你 debug。**
**AI 不可以：直接生成 `minagent/` 包里的核心实现**（agent 循环、工具注册、上下文管理）。
每个 stub 文件的 docstring 是你的实现任务书，写完让 AI review，比让它代写收获大 10 倍。

## 环境准备（Day 1 上午完成）

```bash
# 1. 安装依赖（uv 已装好的前提下）
cd week1-minagent
uv sync

# 2. 配置 API Key
cp .env.example .env     # 然后编辑 .env，填入真实 key（去 platform.deepseek.com 申请）

# 3. 初始化 git（第一次做）
git init && git add -A
git commit -m "chore: week1 scaffold"

# 如果 uv 不可用的兜底方案：
python3 -m venv .venv && .venv/bin/pip install fastapi uvicorn "openai" pydantic pydantic-settings python-dotenv httpx
```

## 目录结构

```
week1-minagent/
├── lessons/                  # D1-D4 每日练习（自包含脚本，互相独立）
│   ├── d1_fastapi_basics.py     # FastAPI + SSE 练习
│   ├── d2_llm_api.py            # LLM API：调用/流式/usage
│   ├── d3_structured_output.py  # 结构化输出 + 失败自修复
│   └── d4_tool_calling.py       # 手写 schema + 手写工具循环（agent.py 的预演）
├── minagent/                 # 项目①本体（D5-D7 实现）
│   ├── config.py                # ✅ 已完成：读 .env 的配置
│   ├── errors.py                # ✅ 已完成：错误类型（先读，理解每类错误的语义）
│   ├── llm_client.py            # 🔨 你来实现：LLM 调用封装（流式 + tool_calls 拼装）
│   ├── context.py               # 🔨 你来实现：token 预算与历史裁剪
│   ├── agent.py                 # 🔨 你来实现：★核心★ agent 循环
│   ├── tools/
│   │   ├── registry.py          # 🔨 你来实现：@tool 装饰器 + schema 自动生成
│   │   └── builtin.py           # 🔨 你来实现：内置工具集
│   ├── server.py                # 🔨 你来实现：FastAPI + SSE（契约已定）
│   ├── cli.py                   # 🔨 你来实现：终端 REPL
│   └── static/index.html        # ✅ 已可用：极简聊天 UI（按契约调 SSE 接口）
├── notes/                    # 学习笔记（每天一篇，W4 改造成博客）
└── pyproject.toml
```

标记说明：✅ 已完成可直接用 ｜ 🔨 docstring 里有实现规格，由你完成

## 每日任务清单

| 天 | 任务 | 验收 |
|---|---|---|
| D1 | 跟 FastAPI 官方教程 + 完成 `lessons/d1_fastapi_basics.py` | curl 能调通 3 个接口 |
| D2 | 完成 `lessons/d2_llm_api.py` | 流式输出 + 打印 token 成本 |
| D3 | 完成 `lessons/d3_structured_output.py` | 3 段脏数据全部正确解析 |
| D4 | 完成 `lessons/d4_tool_calling.py` | 手写工具循环跑通多步任务 |
| D5 | `llm_client.py` + `tools/registry.py` | 单测通过 |
| D6 | `tools/builtin.py` + `context.py` | 每个工具在 REPL 里验证过 |
| D7 | `agent.py` + `cli.py` + `server.py` | ⭐ 最终验收（见下） |

**每天收工**：`git add -A && git commit -m "day N: xxx"`，写一篇 `notes/` 笔记。

## ⭐ 项目①最终验收标准（D7）

在终端运行 `uv run python -m minagent.cli`，输入一句话：

```
请在 ./demo-todo 目录创建一个 TODO 应用的骨架：index.html、style.css、app.js，
index.html 要正确引用另外两个文件，app.js 里实现一个 addTodo 函数。
```

要求：**一次输入，全程无人工干预**，Agent 自主完成多轮 工具调用 → 结果反馈 → 下一步决策。
然后 `uv run uvicorn minagent.server:app --reload` 打开 http://127.0.0.1:8000 ，
在网页上看到流式的「思考 → 工具调用 → 结果 → 回答」全过程。

## 前后端契约（server.py 实现目标，前端已按此实现）

`POST /api/chat`，body `{"message": "..."}`，响应 `text/event-stream`：

| 事件 | data 格式 | 含义 |
|---|---|---|
| `status` | `{"message": "..."}` | 阶段提示（开始思考等） |
| `token` | `{"text": "..."}` | 模型文本增量 |
| `tool_call` | `{"name": "...", "arguments": {...}}` | 发起工具调用 |
| `tool_result` | `{"name": "...", "result": "..."}` | 工具执行结果 |
| `error` | `{"message": "..."}` | 出错 |
| `done` | `{}` | 本轮结束 |

另有 `GET /api/health` 返回 `{"status": "ok"}`。

## 常用命令

```bash
uv run python lessons/d2_llm_api.py                # 跑某天练习
uv run python -m minagent.cli                      # 终端 REPL
uv run uvicorn minagent.server:app --reload        # 起服务（含聊天 UI）
uv run pytest                                      # 跑测试
uv run ruff check .                                # 代码检查
```

## 面试预警：这个项目会被问什么

- 你的 agent 循环伪代码长什么样？（必须脱口而出）
- 流式响应里 tool_calls 是怎么拼起来的？（增量 delta 拼装）
- 工具执行报错你怎么处理？为什么抛给模型而不是直接失败？
- 上下文超限怎么处理？裁剪时要注意什么？
- 如果不用框架重写你要多久？（答：一周，然后反手讲你踩过的坑）
