"""Day 2 练习：LLM API 基础

准备工作：
    1. 去 https://platform.deepseek.com 注册并创建 API Key（或用 Qwen/GLM）
    2. cp .env.example .env 并填入 key
    3. uv run python lessons/d2_llm_api.py

今天的核心概念（每个都要能讲清楚）：
    - messages：对话历史列表，role 分 system / user / assistant / tool
    - token：模型的计费与上下文单位，中文 1 字 ≈ 0.6~1 token
    - temperature：采样随机性。0 = 尽量确定（工具调用场景常用），2 = 天马行空
    - stream：逐 token 返回，Agent 产品的体验基础
"""

import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # 从项目根目录的 .env 读配置

client = OpenAI(
    base_url=os.getenv("LLM_BASE_URL"),
    api_key=os.getenv("LLM_API_KEY"),
)
MODEL = os.getenv("LLM_MODEL", "GLM-5.3-Flash")


# ── 任务 1：基本调用 ────────────────────────────────────────────────────
def task1_basic_call():
    # TODO: 用 client.chat.completions.create 发一次对话：
    #   system: "你是一位简洁的编程助教"
    #   user:   "用三句话解释什么是 LLM 的上下文窗口"
    # 打印回复文本、model 名，以及 resp.usage 里的 token 数
    # 创建聊天完成请求
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": "你是一位简洁的编程助教。"
            },
            {
                "role": "user",
                "content": "用三句话解释什么是 LLM 的上下文窗口"
            }
        ],
        temperature=0.6
    )
    content = response.choices[0].message.content
    print(content)
    print("model:", response.model)
    use = response.usage
    # 总tokens 数
    total_tokens = getattr(use, "total_tokens", None)
    if total_tokens:
        print(f"总 tokens:{total_tokens}")
    # 输入tokens 数
    prompt_tokens = getattr(use, "prompt_tokens", 0) or 0
    print(f"输入 tokens:{prompt_tokens}")
    # 输出tokens 数
    completion_tokens = getattr(use, "completion_tokens", 0) or 0
    print(f"输出 tokens:{completion_tokens}")



# ── 任务 2：流式输出 ────────────────────────────────────────────────────
def task2_streaming():
    # TODO: 同样的对话，加 stream=True，用 for chunk in resp: 循环
    #   print(chunk.choices[0].delta.content or "", end="", flush=True)
    # 观察和任务 1 的体验差异
    # 思考：流式模式下 usage 在哪个 chunk 里？（提示：部分服务商需要 stream_options={"include_usage": True}）
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": "你是一位简洁的编程助教。"
            },
            {
                "role": "user",
                "content": "用三句话解释什么是 LLM 的上下文窗口"
            }
        ],
        temperature=0.6,
        stream=True,
        stream_options={"include_usage": True}
    )
    is_thinking = False  # 标记当前是否是思考阶段
    result = ""
    for chunk in resp:
        if chunk.choices:
            d = chunk.choices[0].delta
            content = d.content or ""
            reasoning_content = getattr(d, "reasoning_content", None)
            result += content
            if reasoning_content:  # 思考分片
                if not is_thinking:
                    print("🤔 ", end="")
                    is_thinking = True
                print(reasoning_content, end="")
            if content and is_thinking:  # 正文分片
                print("\n")
                is_thinking = False
            print(content, end="", flush=True)
        if chunk.usage:
            print("\n")
            print("chunk.usage统计:", chunk.usage)

            # 思考：方法1和方法2 返回的数据结构不同 1  返回的结构类似 json格式chatCompletion 取值是chunk.choices[0].message.content 2 返回的Stream 取值 chunk.choices[0].delta.content 。chunk.choices[0].delta 是增量流，输出过程需要累积 chunk.usage是统计快照
            # choices 和 usage 是同一个 chunk 对象上的两个独立字段 ；发现chunk.choices有值时 chunk.usage为none
            # LLM 思考过程 输出的字段值是reasoning_content，可以理解 llm 输入prompt  开始推理思考 思考结束后 对应的输出在delta.content 字段值
    print("\n")
    print("最后结果：", result)


# ── 任务 3：参数实验（动手改，别只看）────────────────────────────────────
def task3_temperature_experiment():
    # TODO: 同一个 prompt（让它"给一个变量命名"），分别用 temperature=0 / 0.7 / 1.5 各调 2 次
    # 把 6 个结果记到笔记里，回答：什么场景该用低 temperature？什么场景高？
    prompt = [
        {
            "role": "system",
            "content": "你是一位简洁的编程助教。"
        },
        {
            "role": "user",
            "content": "用三句话解释什么是 LLM 的上下文窗口"
        }
    ]
    rep1 = client.chat.completions.create(
        model=MODEL,
        messages=prompt,
        temperature=0
    )
    print("--- temperature=0 ---")
    print(rep1)
    rep2 = client.chat.completions.create(
        model=MODEL,
        messages=prompt,
        temperature=0.7
    )
    print("--- temperature=0.7 ---")
    print(rep2)
    rep3 = client.chat.completions.create(
        model=MODEL,
        messages=prompt,
        temperature=1.5
    )
    print("--- temperature=1.5 ---")
    print(rep3)

# GLM-5.3-Flash 官方单价（元 / 百万 tokens）
PRICE_INPUT_PER_M = 0.8          # 未命中缓存的输入
PRICE_OUTPUT_PER_M = 2.8         # 输出（含 reasoning_tokens）
PRICE_CACHE_HIT_PER_M = 0.23     # 缓存命中输入
def estimate_cost(usage):
    if usage is None:
        return 0
    # ---------- 输入侧 ----------
    prompt_tokens=getattr(usage, "prompt_tokens",0) or 0
    # 缓存命中 tokens（可能不存在于某些返回中）
    prompt_tokens_details = getattr(usage, "prompt_tokens_details",None)
    cached_tokens=( getattr(prompt_tokens_details, "cached_tokens",0) or 0
        if prompt_tokens_details is not None
        else 0)

    # 未命中缓存的输入 = 总输入 - 缓存命中
    uncached_tokens=max(prompt_tokens - cached_tokens,0)
    # ---------- 输出侧 ----------
    # reasoning_tokens 已包含在 completion_tokens 中，不再额外加
    completion_tokens=getattr(usage, "completion_tokens",0) or 0

    # ---------- 费用 ----------
    input_cost = uncached_tokens * PRICE_INPUT_PER_M / 1_000_000
    cache_cost = cached_tokens * PRICE_CACHE_HIT_PER_M / 1_000_000
    output_cost = completion_tokens * PRICE_OUTPUT_PER_M / 1_000_000
    total = input_cost + cache_cost + output_cost
    return round(total, 6)
# ── 任务 4：成本意识（工程师素养，面试聊到成本优化时的底气）────────────────
def task4_cost_estimate():
    # TODO: 查你所用模型的每百万 token 单价（官网 pricing 页），
    #   写一个函数 estimate_cost(usage) → 人民币金额，
    #   对任务 1 的调用打印：本次花费 ≈ ¥0.000xx（保留到小数点后 6 位）
    # 创建聊天完成请求
    result = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": "你是一位简洁的编程助教。"
            },
            {
                "role": "user",
                "content": "用三句话解释什么是 LLM 的上下文窗口"
            }
        ],
        temperature=0.6
    )
    price = estimate_cost(result.usage)
    print(f"本次花费：¥{price}")


if __name__ == "__main__":
    import sys
    n = sys.argv[1] if len(sys.argv)>1 else ""
    tasks={
         "1": task1_basic_call,
         "2": task2_streaming,
         "3": task3_temperature_experiment,
         "4": task4_cost_estimate,
     }
    fn = tasks.get(n)
    if fn:
     fn()
    else:
         print("用法: python lessons/d2_llm_api.py <任务号 1-4>")

