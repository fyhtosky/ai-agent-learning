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
MODEL = os.getenv("LLM_MODEL", "deepseek-chat")


# ── 任务 1：基本调用 ────────────────────────────────────────────────────
def task1_basic_call():
    # TODO: 用 client.chat.completions.create 发一次对话：
    #   system: "你是一位简洁的编程助教"
    #   user:   "用三句话解释什么是 LLM 的上下文窗口"
    # 打印回复文本、model 名，以及 resp.usage 里的 token 数
    ...


# ── 任务 2：流式输出 ────────────────────────────────────────────────────
def task2_streaming():
    # TODO: 同样的对话，加 stream=True，用 for chunk in resp: 循环
    #   print(chunk.choices[0].delta.content or "", end="", flush=True)
    # 观察和任务 1 的体验差异
    # 思考：流式模式下 usage 在哪个 chunk 里？（提示：部分服务商需要 stream_options={"include_usage": True}）
    ...


# ── 任务 3：参数实验（动手改，别只看）────────────────────────────────────
def task3_temperature_experiment():
    # TODO: 同一个 prompt（让它"给一个变量命名"），分别用 temperature=0 / 0.7 / 1.5 各调 2 次
    # 把 6 个结果记到笔记里，回答：什么场景该用低 temperature？什么场景高？
    ...


# ── 任务 4：成本意识（工程师素养，面试聊到成本优化时的底气）────────────────
def task4_cost_estimate():
    # TODO: 查你所用模型的每百万 token 单价（官网 pricing 页），
    #   写一个函数 estimate_cost(usage) → 人民币金额，
    #   对任务 1 的调用打印：本次花费 ≈ ¥0.000xx（保留到小数点后 6 位）
    ...


if __name__ == "__main__":
    print("── 任务 1 ──")
    task1_basic_call()
    print("\n── 任务 2 ──")
    task2_streaming()
    print("\n── 任务 3/4 在函数里自行运行并记录到 notes ──")
