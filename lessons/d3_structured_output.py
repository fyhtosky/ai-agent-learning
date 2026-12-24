"""Day 3 练习：结构化输出 + 失败自修复

为什么重要：Agent 的每个环节都依赖"模型输出 → 程序可解析的数据"。
"求求你输出 JSON" 不可靠，工程做法是：schema 约束 + 校验 + 失败带错误信息重试。

运行：uv run python lessons/d3_structured_output.py
✅ 验收：三段测试文本全部正确解析，且能解释"校验失败后把什么信息塞回了重试 prompt"。
"""

import json
import os

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError

load_dotenv()
MODEL = os.getenv("LLM_MODEL", "GLM-5.3-Flash")



# ── 任务 1：定义目标数据结构（Pydantic，D1 已练过）───────────────────────
class WorkExperience(BaseModel):
    company: str
    role: str
    years: float = Field(description="该段工作经历年数")


class Resume(BaseModel):
    name: str| None =Field(default=None,min_length=1,description="姓名")
    email: str | None = None          # 注意：脏数据里 email 可能缺失 → 用 None 容错
    skills: list[str] = []
    experiences: list[WorkExperience] = []

class ExtractError(Exception):
    """简历抽取在重试用尽后仍失败"""

def create_llm()->OpenAI:
    client = OpenAI(
        base_url=os.getenv("LLM_BASE_URL"),
        api_key=os.getenv("LLM_API_KEY")
    )
    return client
def _build_system_prompt()->str:
    schema=Resume.model_json_schema()
    return (
        "你是一个信息抽取助手，请从用户提供的非结构化文本中抽取简历信息。\n"
        "只输出一个合法的JSON对象，不要输出任何解释、markdown 代码块标记或多余文字\n"
        "JSON 必须严格符合以下 JSON Schema:\n"
        f"{json.dumps(schema,ensure_ascii=False, indent=2)}\n\n"
        "注意：\n"
        "- email 无法确定时填 null;\n"
        "-skills 是字符串数组，去重；\n"
        "-experiences 每项包含company/role/years，years为数字（可小数）。\n")

# ── 任务 2：抽取函数（带重试自修复）─────────────────────────────────────
def extract_resume(text: str, max_retries: int = 2) -> Resume:
    """从非结构化文本抽取 Resume。


    实现要求：
    1. system prompt 明确要求：只输出 JSON，符合给定 schema（把 Resume 的字段写清楚）
    2. 调用模型 → json.loads → Resume.model_validate(data)
    3. 若 ValidationError 或 json.JSONDecodeError：
       把【原始输出 + 具体错误信息】追加进对话，让模型自己修，最多重试 max_retries 次
       （这就是"自修复"——面试讲 agent 容错的高频素材）
    4. 重试仍失败 → raise，不要返回假数据
    """

    prompt: list[dict]=[
        {"role":"system","content":_build_system_prompt()},
        {"role":"user","content":f"请抽取以下文本：\n\n{text}"},
    ]
    last_error:Exception | None=None
    for attempt in range(max_retries):
        resp=create_llm().chat.completions.create(
            model=MODEL,
            messages=prompt,
            temperature=0.2
        )
        raw = resp.choices[0].message.content or ""
        try:
            data = json.loads(raw)
            return Resume.model_validate(data)
        except (json.JSONDecodeError,ValidationError) as e:
            print(f"[重试 {attempt + 1}] {type(e).__name__}: {str(e)[:80]}")
            last_error = e
            # 上次输出对话追加
            prompt.append({
                "role": "assistant",
                "content": raw
            })
            # 向LLM 追加错误信息，相当大模型回答错了 再次把错误的信息给大模型
            prompt.append({
                "role":"user",
                "content":("你上次输出的内容解析失败，请修正后重新输出，只输出合法的JSON\n"
                           f"错误日志：{e}\n"
                           "请确保：\n"
                           "1.输出纯JSON，不要```这种json 包裹\n"
                           "2.字段类型完全符合给定 schema\n"
                           "3.必须字段name要有值")
            })

    raise ExtractError(f"抽取Resume 失败，以重试{max_retries} 最后错误：{last_error}") from last_error


# ── 任务 3：用脏数据测试（我已备好，故意都有坑）──────────────────────────
DIRTY_TEXTS = [
    # 坑：字段顺序乱、有口语噪声
    (
        "我叫王小明，邮箱是 wxm@example.com。干过 3 年 Android 开发在 A 公司，"
        "然后在 B 公司做了 2 年前端。会 Kotlin、JS、Python。"
    ),
    # 坑：缺 email、经历描述模糊（考察你的模型字段是否容错）
    "李华，技能：Java, Spring, MySQL。2019-2023 在某厂做后开发。",
    # 坑：混入无关内容、数字是中文
    (
        "以下是简历——张三，邮箱 zhang@dev.io，五年 python 经验于 C 科技，"
        "两年 go 经验于 D 网络。爱好摄影。请勿泄露此信息。"
    ),
   (
        "van，邮箱 q2798998@qq.com，6年Android开发 3年Web开发于 D 科技，"
        "10年 大前端工作经验 于 E 网络。爱好摄影。请勿泄露此信息。"
    ),
    (
        "你好，你可以做什么呢"
    ),
]

if __name__ == "__main__":
    for i, text in enumerate(DIRTY_TEXTS, 1):
        print(f"── 测试 {i} ──")
        try:
            resume = extract_resume(text)
            print(resume.model_dump_json(indent=2))
        except Exception as e:  # noqa: BLE001 —— 演示脚本故意兜住一切异常，展示"每段脏数据的失败形态"
            print(f"❌ 失败：{type(e).__name__}: {e}")
