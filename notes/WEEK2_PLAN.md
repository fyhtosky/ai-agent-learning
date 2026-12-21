# Week 2 计划：MiniAgent-LG —— LangGraph 重构 + RAG 知识增强

> 叙事主线："我先用纯 Python 手写了一遍 agent 循环，然后用 LangGraph 重构——
> 所以我能说清框架的每一层在替我做什么。"
> 分支：`week2` ｜ 节奏：与 Week 1 相同（每日可验证交付）

---

## 手写 vs LangGraph 概念映射（教学主线，每天对着学）

| 你手写的（Week 1） | LangGraph 的等价物 | 框架替你做了什么 |
|---|---|---|
| 手写 for 循环 + if 分支 | StateGraph 节点 + 条件边 | 流程编排声明式化 |
| messages list 手动 append | MessagesState + add_messages reducer | 状态合并自动化 |
| gotcha 重试封装 | **保留自研**（亮点不换，嵌进自定义节点） | —— |
| registry.execute | ToolNode | 工具执行的错误处理/并发 |
| MaxIterationsError | recursion_limit | 内置循环保护 |
| 手写事件回调 on_event | stream_mode（values/messages/updates） | 标准化流式协议 |
| ❌ 没有（重启全丢） | **checkpointer**（MemorySaver→SqliteSaver） | 断点恢复 + 多会话 |
| ❌ 没有（写文件直接执行） | **interrupt()** | 人工审批 human-in-the-loop |
| ❌ 没有 | **RAG**（检索增强） | 知识检索 |
| ❌ 没有 | **评估**（LLM-as-judge） | 质量量化 |

---

## 每日计划

### D8：LangGraph 入门——把循环翻译成图
- 装 `langchain-openai`，跑官方 hello-world 图（10 分钟找到感觉）
- 先试 `create_react_agent`（框架现成的 ReAct agent）——对照它替你做了什么
- 再手写 StateGraph 版：agent 节点（调 LLM）→ 条件边 → tools 节点 → END
- system prompt 迁移；对比手写版 vs 图版的行为一致性
- **验收**：`lg_agent.py` 跑通"现在几点了？"，轨迹与 Week 1 手写版一致

### D9：checkpointer 持久化 + 多会话
- MemorySaver + thread_id：同一会话记忆延续
- SqliteSaver：重启进程后对话恢复（Week 1 手写版做不到的）
- **验收**：跨进程重启后说"继续刚才的话题"，模型记得

### D10：human-in-the-loop
- interrupt()：write_file / run_shell 执行前暂停 → 人工批准/拒绝/修改 → resume
- **验收**：Agent 想执行 `rm -rf` 时被人工拦截的完整演示

### D11：RAG 上——手写迷你向量库 + 文档摄取
- 语料：**自己的 notes/**（7 篇笔记 + 知识全景——"问自己的学习笔记"最有意义）
- 分块策略（固定/递归/语义，实验对比）
- 手写向量库：embedding（智谱 embedding API）+ numpy 余弦相似度 + top-k 暴力检索
- **验收**：查"trim 的铁三角是什么"，能从笔记中检索回正确段落

### D12：RAG 下——接入 Agent（两种模式对比）
- 模式 A：检索作为 Agent 的一个工具（agentic RAG——模型自己决定何时检索）
- 模式 B：固定管线（先检索后生成，检索结果直接注入 prompt）
- 两种都实现，对比适用场景；引用溯源（回答标注来源笔记）
- 换工业向量库：Chroma（bcrypt<5 锁版本）或 InMemoryVectorStore
- **验收**："我 Week 1 的 emitted 设计解决什么问题？" → 带出处引用的正确回答

### D13：评估体系
- RAG 质量：忠实度/相关性（LLM-as-judge）+ 检索命中率
- Agent 轨迹评估：工具调用序列是否符合预期
- **验收**：一份带数字的评估报告（≥20 个测试问题）

### D14：收尾
- README 更新（LangGraph 版 + RAG 架构图）
- Week 2 知识地图 + 录屏 + commit/merge

---

## 依赖与环境备忘

- ✅ `langgraph` 已装（StateGraph/MessagesState/MemorySaver 验证通过）
- ⏸️ `chromadb` 暂缓：bcrypt 5.1 在本机（Intel Mac + Py3.10）无预编译 wheel，Rust 源码编译失败
  → D11 先手写 numpy 向量库，D12 换 Chroma 时 `uv add "chromadb" "bcrypt<5"` 锁版本
- ⏳ D8 需要：`uv add langchain-openai`（LangGraph 官方路径用 ChatOpenAI 最顺）

## 纪律（延续 Week 1）

每日自测 → commit → 笔记；模块文件先写自测再验收；AI 解释概念可以、代写核心实现不可以。
