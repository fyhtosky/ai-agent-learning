"""LLM 调用封装层（🔨 由你实现，规格见下）。

为什么要封装一层，而不是在 agent 里直接调 SDK？
  - 统一处理流式增量拼装（最脏的活，封在这里 agent.py 保持干净）
  - 统一收集 usage（token 统计、成本核算）
  - 将来换服务商 / 加重试逻辑，只改这一处

参考文档：
  - OpenAI Python SDK 流式: https://platform.openai.com/docs/api-reference/streaming
  - 工具调用消息结构:       https://platform.openai.com/docs/guides/function-calling
"""
import asyncio  # gotcha() 的指数退避 sleep 用（勿删：ruff 曾误判未使用）
from dataclasses import dataclass, field

import openai
from openai import AsyncOpenAI

from minagent.config import settings  # 配置统一入口：不再散落 os.getenv

_client: openai.AsyncOpenAI | None = None
MODEL = settings.llm_model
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
class LLMConfigError(Exception):
    """LLM 配置缺失/非法（如 .env 里没填 key）"""
class NonRetryableError(Exception):
    """已产生部分输出后失败 —— 不应重试，否则会重复显示给用户"""


_RETRYABLE_ERRORS = (
    openai.APIConnectionError,   # 网络断开 / 超时（APITimeoutError 是它的子类）
    openai.RateLimitError,       # HTTP 429
)

def create_client() -> AsyncOpenAI:
    """惰性创建并复用全局客户端；配置统一来自 minagent.config.settings"""
    global _client
    if _client is None:                                 # 连接池复用：整个进程只建一次
        if not settings.llm_base_url:
            raise LLMConfigError("未检测到 LLM_BASE_URL，先 cp .env.example .env 并填地址")
        if not settings.llm_api_key:
            raise LLMConfigError("未检测到 LLM_API_KEY，先 cp .env.example .env 并填 key")
        _client = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
        )
    return _client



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

async def chat(messages, tools=None, on_token=None)->LLMResponse:
    client=create_client()
    params: dict = {
        "model": MODEL,
        "messages": messages,
        "temperature": 0.6,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if tools:
        params["tools"] = tools
    emitted=False
    try:
        stream = await client.chat.completions.create(**params)
        content_parts: list[str] = []
        # tool_call 分桶：index -> {"id": ..., "name": ..., "arguments": ...}
        tool_buckets: dict[int, dict] = {}
        prompt_tokens = 0
        completion_tokens = 0
        async for chunk in stream:
           # 解析本次消耗的tokens
          if getattr(chunk, "usage", None):
             # 输出侧tokens
             prompt_tokens = getattr(chunk.usage, "prompt_tokens", 0) or 0
             # 输出侧tokens
             completion_tokens = getattr(chunk.usage, "completion_tokens", 0) or 0
          if not chunk.choices:
             continue
          delta = chunk.choices[0].delta
          # 文本增量
          if delta.content:
              content_parts.append(delta.content)
              if on_token:
                 on_token(delta.content)
                 emitted = True   # 已真实展示给用户 → 中途断流不可重试（否则重复显示）。注意：必须在 on_token 真正调用后才置位，on_token=None 时重试无风险
          # tool_calls 增量合并
          if getattr(delta, "tool_calls", None):
              for tc in delta.tool_calls:
                  idx = tc.index
                  bucket = tool_buckets.setdefault(
                      idx,
                      {"id": "", "name": "", "arguments": ""}, )
                  if getattr(tc, "id", None):
                      bucket["id"] = tc.id
                  if getattr(tc, "function", None):
                      if getattr(tc.function, "name", None):
                          bucket["name"] = tc.function.name
                      if getattr(tc.function, "arguments", None):
                          bucket["arguments"] += tc.function.arguments  # 碎片必须累加，不能覆盖
        tool_calls: list[ToolCall] = []
        for idx in sorted(tool_buckets):
          b = tool_buckets[idx]
          tool_calls.append(ToolCall(**b))

        return LLMResponse(
              content="".join(content_parts) or None,
              tool_calls=tool_calls,
              prompt_tokens=prompt_tokens,
              completion_tokens=completion_tokens,)
    except _RETRYABLE_ERRORS as e:
        if emitted:
            raise NonRetryableError(str(e)) from e
        raise

# 🔨 任务 3（可选加分）：失败重试
#   网络错误 / 429 限流时指数退避重试 2 次（提示：openai.APITransportError 或捕获通用异常 + asyncio.sleep）。

async def gotcha(messages, tools=None, on_token=None,retries=2,delay=1.0)->LLMResponse:
    last_exception:Exception = None
    for attempt in range(retries+1):
        try:
            return await chat(messages, tools=tools, on_token=on_token)
        except NonRetryableError:
            raise
        except _RETRYABLE_ERRORS as e:
            last_exception=e
            if attempt==retries:
                break
            times = delay * (2**attempt)
            print(f"[retry] 第 {attempt + 1} 次失败 {type(e).__name__}: {e}"
                  f" -> {times:.1f}s 后重试", flush=True)
            await asyncio.sleep(times)
    assert last_exception is not None
    raise last_exception



async def _self_test():
    """断言自测：三条通道（纯文本 / usage / tool_calls 拼装）逐条验证"""
    import json
    from datetime import datetime

    from minagent.tools.registry import registry

    # 自测工具（函数体不重要——本测试只验证"模型是否正确发起调用"，不执行工具）
    @registry.tool
    def get_current_time() -> str:
        """获取当前的日期和时间。"""
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @registry.tool
    def calculator(expression: str) -> str:
        """计算数学表达式，返回结果。expression 越长，分片越多，越能考验累加逻辑。"""
        return "0"

    # ── 用例 1：无 tools → 纯文本回答，不应误报 tool_calls ──
    r1 = await gotcha(messages=[{"role": "user", "content": "用一句话介绍自己"}])
    assert r1.content, "用例1失败：content 为空"
    assert not r1.tool_calls, f"用例1失败：没传工具却产生了调用 {r1.tool_calls}"
    assert r1.prompt_tokens > 0, "用例1失败：usage 未采集"
    print("✅ 用例1（纯文本）：content/usage 正常，无误报 tool_calls")

    # ── 用例 2：带 tools + 需要工具的问题 → 必须产生合法 tool_calls ──
    #    故意用长表达式：arguments JSON 足够长，必然跨多个分片，专测 += 累加
    r2 = await gotcha(
        messages=[{"role": "user", "content": "现在几点了？另外帮我算一下 (128+472)*3+999*7"}],
        tools=registry.to_openai_schemas(),
    )
    assert r2.tool_calls, "用例2失败：传了 tools 却没有产生 tool_calls"
    names = [t.name for t in r2.tool_calls]
    assert set(names) <= {"get_current_time", "calculator"}, f"用例2失败：未知工具 {names}"
    for t in r2.tool_calls:
        json.loads(t.arguments)  # 每个参数必须能解析——验证碎片累加的客观判据
    print(f"✅ 用例2（并行工具调用）：{names}，arguments 全部为合法 JSON")
    if len(set(names)) < 2:
        print(f"⚠️ 模型本轮只调用了 {set(names)}（LLM 有随机性，重跑观察，不算失败）")

    # ── 用例 3：on_token 回调 ──
    seen: list[str] = []
    await gotcha(
        messages=[{"role": "user", "content": "数到三，用中文：一二三"}],
        on_token=seen.append,   # list.append 当收集器
    )
    assert seen, "用例3失败：on_token 从未被调用"
    print(f"✅ 用例3（on_token 回调）：收到 {len(seen)} 个文本增量")

    print("\n🎉 自测全部通过")


if __name__ == "__main__":
    import asyncio
    asyncio.run(_self_test())    # 默认：断言自测
