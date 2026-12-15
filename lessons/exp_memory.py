import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(base_url=os.getenv("LLM_BASE_URL"), api_key=os.getenv("LLM_API_KEY"))
MODEL = os.getenv("LLM_MODEL", "GLM-5.3-Flash")
def chat(messages: list[dict]) -> str:
    """封装一次调用：发送 messages 剧本，返回模型台词"""
    resp = client.chat.completions.create(
        model=MODEL, messages=messages, temperature=0, max_tokens=2000,
    )
    usage = resp.usage
    print(f"   [本轮 prompt_tokens={usage.prompt_tokens}]")   # 观察：历史越长，输入越贵
    return resp.choices[0].message.content

SYSTEM = "你是记忆测试助手。"

if __name__ == "__main__":
    # ── 第 1 轮：让模型想一个数字 ──
    msgs1 = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": "随机想一个 1~100 的整数，只回复这个数字本身。"},
    ]
    reply1 = chat(msgs1)
    print("第1轮 模型想的数字:", reply1)

    # ── 第 2 轮：全新对话（不带任何历史）→ 预期：失忆/瞎编 ──
    print(
        "\n第2轮 无历史追问:", chat([
            {
                "role": "user",
                "content": f"你刚才想的数字是 多少？只需要回复数字。"
            },
        ])
    )

    # ── 第 3 轮：带完整历史（user + assistant 都喂回去）→ 预期：记得 ──
    print(
        "\n第3轮 带完整历史:", chat([
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": "随机想一个 1~100 的整数，只回复这个数字本身。"},
            {"role": "assistant", "content": reply1},  # ★ 关键行：喂它自己的话
            {"role": "user", "content": "你刚才想的数字是多少？只回复数字。"},
        ])
    )

    # ── 第 4a 轮：只有指令、没有答案（丢掉 assistant 回复）→ 预期：说不出数字 ──
    print(
        "\n第4a轮 只有指令没有答案:", chat([
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": "随机想一个 1~100 的整数，只回复这个数字本身。"},
            {"role": "user", "content": "你刚才想的数字是多少？只回复数字。"},
        ])
    )

    # ── 第 4b 轮：只有答案、没有指令（丢掉原始 user 消息）→ 预期：记得！──
    print(
        "\n第4b轮 只有答案没有指令:", chat([
            {"role": "system", "content": SYSTEM},
            {"role": "assistant", "content": reply1},
            {"role": "user", "content": "你刚才想的数字是多少？只回复数字。"},
        ])
    )