"""LLM 调用封装层（🔨 由你实现，规格见下）。

为什么要封装一层，而不是在 agent 里直接调 SDK？
  - 统一处理流式增量拼装（最脏的活，封在这里 agent.py 保持干净）
  - 统一收集 usage（token 统计、成本核算）
  - 将来换服务商 / 加重试逻辑，只改这一处

参考文档：
  - OpenAI Python SDK 流式: https://platform.openai.com/docs/api-reference/streaming
  - 工具调用消息结构:       https://platform.openai.com/docs/guides/function-calling
"""

from dataclasses import dataclass, field


@dataclass
class ToolCall:
    """模型发起的一次工具调用（流式增量拼装后的完整版）。"""
    id: str
    name: str
    arguments: str          # 注意：是 JSON 字符串，由调用方决定何时解析


@dataclass
class LLMResponse:
    """一轮 LLM 响应的完整结果。"""
    content: str | None = None          # 模型的文字输出（可能为 None，比如只想调工具时）
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def has_tool_calls(self) -> bool:
        return len(self.tool_calls) > 0


# 🔨 任务 1：create_client()
#   用 minagent.config.settings 创建并返回 openai.OpenAI 实例（base_url + api_key）。
#   key 为空时抛出明确错误，提示"先 cp .env.example .env 并填 key"。


# 🔨 任务 2：async def chat(messages, tools=None, on_token=None) -> LLMResponse
#   核心：流式调用 + 增量拼装。规格：
#   - client.chat.completions.create(..., stream=True)，其中 tools 直接传 schema 列表
#   - 逐 chunk 累积两种东西：
#       a) delta.content  → 文本增量（每拿到一段就调 on_token(text) 回调，供 UI 流式显示）
#       b) delta.tool_calls → 这是本项目第一个大坑：
#          tool_calls 是【分片到达】的：每个分片带 index，可能是新工具的开始（有 id/name），
#          也只是某已有工具 arguments 的后续片段。
#          正确拼法：按 index 分桶，id/name 有值就设置，arguments 一直 += 拼接。
#          调试技巧：先把每个原始 chunk 的 delta.tool_calls 打印出来看一眼再写拼装逻辑。
#   - 最后一个 chunk 可能带 usage（DeepSeek 需要 stream_options={"include_usage": True}），
#     记入 LLMResponse 的 token 字段；拿不到就置 0（在笔记里说明原因）。
#   - 返回 LLMResponse。
#
# 💭 思考题（写进 notes）：
#   1. 为什么 arguments 要等流结束后才能 json.loads？
#   2. on_token 回调放在这个封装层合适吗？有没有更解耦的设计（对比 JS 里的 EventEmitter/协程 yield）？


# 🔨 任务 3（可选加分）：失败重试
#   网络错误 / 429 限流时指数退避重试 2 次（提示：openai.APITransportError 或捕获通用异常 + asyncio.sleep）。
