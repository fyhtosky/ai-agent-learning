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

import atexit
import sys  # agent.py 现在没有它，print(..., file=sys.stderr) 要用
from collections.abc import Callable

import minagent.rag
import minagent.tools.builtin  # noqa: F401 —— 副作用导入：触发 5 个工具注册（勿删！）
from minagent.config import settings
from minagent.context import trim
from minagent.errors import MaxIterationsError
from minagent.llm_client import gotcha  # ← 带重试的调用入口，别导入裸的 chat
from minagent.mcp_client import MCPClient
from minagent.tools.registry import registry

system_prompt = (
    "你是一个能调用工具的助手，擅长先调研再动手；"
    "先探索再行动：写文件前先确认目录存在；不确定路径先列目录,"
    "当任务完成时，直接输出最终总结。"
)


class MiniAgent:
    """一个最小但完整的 tool-use agent。"""

    def __init__(self) -> None:
        # 🔨 初始化你需要的组件：llm client、registry（记得触发 builtin 注册）、
        # messages 历史（跨 run 保留 = 多轮对话；每轮 run 之内是循环）
        # MCP 动态接入（W3-D2）：拉起 server 子进程，远程工具注册进 registry
        self.mcp = MCPClient(
            [sys.executable, "-m", "minagent.mcp_server"]
        )  # 用当前解释器启动 server 子进程
        atexit.register(self.close_mcp)  # 任何退出路径自动收尸，防僵尸子进程
        # ⚠️ 必须在 try 外无条件注册——曾经缩进进 except：只有失败路径才注册收尸，成功路径漏成孤儿
        try:
            self.mcp.connect()  # 三步舞：拉进程 + initialize 握手 + tools/list 服务发现
            n = (
                self.mcp.register_remote_tools()
            )  # 远程工具翻译注册（本地优先：重名跳过，新面孔入库）
            print(
                f"[mcp] 已接入 {n} 个远程工具", file=sys.stderr
            )  # 日志走 stderr（server.py 场景 stdout 是 SSE 流）
        except Exception as e:  # noqa: BLE001 —— MCP 是增强包不是生命线，挂了降级不陪葬
            print(
                f"[mcp] 接入失败，仅用本地工具继续：{e}", file=sys.stderr
            )  # 8 个本地工具仍在，只丢远程独有工具
            self.mcp = None  # 断开标记：之后 close_mcp 走卫兵，空操作
        self.message: list[dict] = []  # 对话历史（跨 run 保留 = 多轮对话；每轮 run 之内是工具循环）
        self.message.append(
            {"role": "system", "content": system_prompt}
        )  # 人设永远是第一条（trim 的 head 保护区）
        self._recent_calls: list[
            tuple[str, str]
        ] = []  # 重复调用检测：最近 3 次相同 (工具名, 参数) 判重

    def close_mcp(self) -> None:
        # atexit 回调：进程退出时无条件被调。卫兵防"__init__ 半路炸了、mcp 还没赋值"的场景
        if getattr(self, "mcp", None):  # mcp 存在（且非 None）才需要收
            self.mcp.close()  # 三级收尸：关管道 -> wait(5) -> terminate -> kill
            self.mcp = None  # 收完置空，防重复收尸

    def emit(
        self, event_type: str, data: dict, on_event: Callable | None = None
    ) -> None:  # 同步回调转发：契约 = (事件名字符串, 数据字典)
        if on_event:
            on_event(event_type, data)

    async def _execute_tool_calls(
        self, tool_calls, on_event: Callable | None = None
    ) -> None:  # 方法：self 隐式传入
        if tool_calls:
            for t in tool_calls:
                self.emit("tool_call", {"name": t.name, "arguments": t.arguments}, on_event)
                result = await registry.execute(t.name, t.arguments)
                self._recent_calls.append((t.name, t.arguments))
                self.emit("tool_result", {"name": t.name, "result": result}, on_event)
                self.message.append({"role": "tool", "tool_call_id": t.id, "content": result})
                # 重复调用检测：最近 3 次 (工具名, 参数) 完全相同 → 注入提醒让模型换策略
                # （必须在 tool 消息回填【之后】注入提醒，否则 user 消息会切断配对）
                repeat_limit = 3
                if (
                    len(self._recent_calls) >= repeat_limit
                    and len(set(self._recent_calls[-repeat_limit:])) == 1
                ):
                    self.message.append(
                        {
                            "role": "user",
                            "content": (
                                "⚠️ 系统提示：你已经连续 3 次调用完全相同的工具和参数，"
                                "结果不会改变。请分析无效的原因，换一种方法或参数完成任务。"
                            ),
                        }
                    )
                    self._recent_calls.clear()

    async def run(self, task: str, on_event: Callable | None = None) -> str:
        self.message.append({"role": "user", "content": task})

        for rou in range(settings.max_iterations):
            self.emit("status", {"message": f"第{rou}轮"}, on_event)
            self.message = trim(self.message)  # 开始之前上下文预压缩
            response = await gotcha(
                self.message,
                tools=registry.to_openai_schemas(),
                on_token=lambda text: self.emit("token", {"text": text}, on_event),
            )
            self.message.append(
                {
                    "role": "assistant",
                    "content": response.content,
                    "tool_calls": [
                        {
                            "id": t.id,
                            "type": "function",
                            "function": {"name": t.name, "arguments": t.arguments},
                        }
                        for t in response.tool_calls
                    ],
                }
            )
            if response.has_tool_calls:
                await self._execute_tool_calls(response.tool_calls, on_event)
            else:
                content = response.content or "(模型没有返回内容)"
                self.emit("done", {"message": content}, on_event)
                return content

        raise MaxIterationsError(f"达到最大循环次数（{settings.max_iterations}）仍未完成")
