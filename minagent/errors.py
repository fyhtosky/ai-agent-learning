"""错误类型定义（已完成，先读懂再写代码）。

错误分两种语义，设计 agent 时必须区分：

1. 「可反馈给模型」的错误 —— 工具执行失败、参数解析失败。
   这类错误【不抛出、不中断】，转成字符串作为 tool result 回传给模型，
   让模型自己调整策略重试。这是 agent 容错的核心思想：把错误当作环境反馈。

2. 「应中断任务」的错误 —— 超过最大循环数、上下文彻底溢出且无法裁剪。
   这类错误向上抛出，由调用方（CLI / server）决定怎么向用户呈现。
"""


class AgentError(Exception):
    """MiniAgent 所有自定义错误的基类。"""


class MaxIterationsError(AgentError):
    """agent 循环超过 max_iterations 仍未给出最终回答。"""


class ContextOverflowError(AgentError):
    """上下文裁剪后仍然超限（例如单条消息就超过预算）。"""


class ToolNotFoundError(AgentError):
    """模型试图调用一个不存在的工具。属于第 1 类：作为 tool result 回传给模型。"""
