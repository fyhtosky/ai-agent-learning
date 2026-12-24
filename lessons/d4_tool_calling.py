"""Day 4 练习：Function Calling 手写版 —— 这就是 agent 循环的预演！

今天手写的东西，就是 D5-D7 `minagent/agent.py` 要工程化的核心。
今天允许"糙"，但每一步必须自己敲、自己 debug，明天封装时才不会懵。

运行：uv run python lessons/d4_tool_calling.py
✅ 验收：输入"现在几点了？另外帮我算一下 (128+472)*3，再读一下 README.md 第一行"，
   模型能连续调用 3 个工具后给出最终回答——全程你只调用了 LLM 和工具，没有硬编码流程。
"""

import json
import os
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(base_url=os.getenv("LLM_BASE_URL"), api_key=os.getenv("LLM_API_KEY"))
MODEL = os.getenv("LLM_MODEL", "GLM-5.3-Flash")
#项目根路径
PROJECT_ROOT = Path(__file__).resolve().parent.parent
# ══ 第一部分：工具的"执行端"（真实函数，已提供）══════════════════════════

def get_current_time() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def calculator(expression: str) -> str:
    # 只允许数字和四则运算符，安全 eval（生产不要这样做，这里练习够用）
    allowed = set("0123456789+-*/(). ")
    if not set(expression) <= allowed:
        return "ERROR: 非法字符"
    return str(eval(expression))

def read_file(path: str) -> str:
    p = Path(path)
    if not p.is_absolute():  # 相对路径 → 锚定到项目根
        p = PROJECT_ROOT / p
    if not p.exists():
        return f"ERROR: 文件不存在: {path}"
    return p.read_text(encoding="utf-8")[:500]  # 截断，防上下文爆炸

TOOL_FUNCS = {"get_current_time": get_current_time, "calculator": calculator, "read_file": read_file}

class MaxIterationsError(Exception):
    """任务在预算轮数内未完成"""
# ══ 第二部分：工具的"声明端"（schema —— 由你手写）════════════════════════

TOOL_SCHEMAS = [
    #  照着 OpenAI function calling 格式，为上面 3 个函数各写一个 schema：
    # {"type": "function", "function": {"name": ..., "description": ..., "parameters": {...JSON Schema...}}}
    # 写的时候思考：description 给谁看的？parameter 的 description 影响模型什么行为？
    # 文档：https://platform.openai.com/docs/guides/function-calling
    {
        "type": "function",
        "function": {
             "name": "get_current_time",
             "strict": True,
             "description": "获取当前时间.",
             "parameters": {
             },
        }

    },
     {
        "type": "function",
        "function":{
            "name": "calculator",
            "strict": True,
            "description": "计算数学公式结果.",
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "数学计算，数字和四则运算",
                    },
                },
                "required": ["expression"],
                "additionalProperties": False,
            },
        }

    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "strict": True,
            "description": "直接读路径，返回对应的文档内容.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "这是个文档名，需要找到这个文档，返回真实的路径",
                    },
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        }
    },
]

# ══ 第三部分：工具循环（★ 今天的主角 ★）════════════════════════════════

def run_agent_task(user_message: str, max_iterations: int = 8) -> str:
    """把 user_message 交给模型 + 工具，返回最终文字回答。

    伪代码（照着实现，别跳步）：
        messages = [{"role": "system", ...}, {"role": "user", ...}]
        loop 最多 max_iterations 次:
            resp = client.chat.completions.create(messages, tools=TOOL_SCHEMAS)
            msg = resp.choices[0].message
            messages.append(msg)                       # assistant 消息必须入列！
            if msg.tool_calls:                         # 模型要调工具
                for tc in msg.tool_calls:
                    args = json.loads(tc.function.arguments)   # 注意是 JSON 字符串
                    result = TOOL_FUNCS[tc.function.name](**args)
                    print(f"  🔧 {tc.function.name}({args}) → {result[:80]}")   # 观察用
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
                continue                               # 带着结果继续循环
            return msg.content                         # 没有工具调用 = 最终回答
        return "达到最大循环次数仍未完成"
    """
    prompts = [{"role": "system", "content": "你是一个可调用外部工具的通用任务助手。遇到当前时间问题时调用时间工具；"
                                              "遇到算术问题时精确计算；遇到文件内容问题时调用文件读取工具。"
                                              "若工具不可用或权限不足，明确说明无法获取，不要编造。回答要简洁、准确"},
                 {"role": "user", "content": user_message}]
    for index in range(max_iterations):
        print(f"── 第 {index + 1} 轮 ──")
        for m in prompts:
          print(f"上下文：{m}")
        resp = client.chat.completions.create(model=MODEL, messages=prompts, tools=TOOL_SCHEMAS)
        msg = resp.choices[0].message
        prompts.append(msg)
        if msg.tool_calls:
            for tc in msg.tool_calls:
                args = json.loads(tc.function.arguments)
                result = TOOL_FUNCS[tc.function.name](**args)
                print(f"  🔧 {tc.function.name}({args}) → {result[:80]}")
                prompts.append({"role": "tool", "tool_call_id": tc.id, "content": result})
            continue
        return msg.content
    raise MaxIterationsError(f"达到最大循环次数（{max_iterations}）仍未完成")


if __name__ == "__main__":
    if not TOOL_SCHEMAS:
        print("先完成第二部分的 TOOL_SCHEMAS！")
    else:
        print(run_agent_task(
            "现在几点了？另外帮我算一下 (128+472)*3，再读一下 README.md 的第一行并告诉我它写了什么。"
        ))
