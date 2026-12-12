"""MiniAgent 核心：Agent 循环（🔨 由你实现 —— 本项目最重要的一个文件）。

如果你只精读一个 docstring，读这个。整个 Week 1 的知识在这里汇合：
LLM 调用（llm_client）+ 工具系统（tools/）+ 上下文管理（context）+ 错误语义（errors）。

先在笔记里默写一遍伪代码，再动手：

    def run(task):
        messages = [system_prompt, user_task]
        for i in 1..max_iterations:
            check token budget → 超了先 trim
            resp = llm.chat(messages, tools)
            messages.append(assistant_message)          # 别忘了！
            if resp.has_tool_calls:
                for each tool_call:
                    result = registry.execute(name, args_json)
                    on_event("tool_call", ...) / on_event("tool_result", ...)
                    messages.append(tool_result_message)
                continue                                 # 结果回传，进入下一轮
            else:
                on_event("done", ...)
                return resp.content                      # 没有工具调用 = 最终回答
        raise MaxIterationsError

实现要求：
1. async def run(self, task: str, on_event: Callable | None = None) -> str
2. system prompt 自己设计（放这里还是单独 prompt.py 随你），
   必须包含：你是谁、有哪些工具风格的行为准则（如"先探索再行动"、"文件写入前确认目录存在"）、
   完成任务后如何收尾（直接输出最终总结，不要再调工具）。
   这是 prompt 工程 —— 改一句话，agent 行为立刻不同，多做实验记笔记。
3. on_event(event_type: str, data: dict) 事件回调，事件类型与 server.py 契约一致：
   "status" / "token" / "tool_call" / "tool_result" / "error" / "done"
   CLI 和 Web UI 都通过它拿到过程数据 —— 这是可观测性的雏形（W3 会系统学）。
4. 事件要在【动作发生时】发出，不是最后一次性吐出：token 事件直接透传 on_token。
5. 循环保护：max_iterations 用 settings.max_iterations；触发时 raise MaxIterationsError。

💭 思考题（全都是面试真题，写进 notes）：
1. 为什么"模型本轮没有返回 tool_calls"可以作为循环终止条件？什么情况下这个判断会失灵？
2. 模型反复调用同一个工具、参数不变 —— 死循环。你打算怎么检测和打断？
   （提示：记录 (tool_name, arguments) 的历史，连续重复 N 次 → 注入一条 user 消息提醒模型换策略）
3. tool result 应该 append 在循环里逐条回传，还是攒齐一次回传？（协议上两者都合法，想想利弊）
4. 如果两个工具互不依赖，能并发执行吗？（进阶：asyncio.gather，对比串行的耗时差异）
"""

from collections.abc import Callable


class MiniAgent:
    """一个最小但完整的 tool-use agent。"""

    def __init__(self) -> None:
        # 🔨 初始化你需要的组件：llm client、registry（记得触发 builtin 注册）、
        # messages 历史（跨 run 保留 = 多轮对话；每轮 run 之内是循环）
        raise NotImplementedError("Week 1 D7 的主战场")

    async def run(self, task: str, on_event: Callable | None = None) -> str:
        raise NotImplementedError("照 docstring 里的伪代码实现")
