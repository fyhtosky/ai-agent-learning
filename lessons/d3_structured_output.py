"""Day 3 练习：结构化输出 + 失败自修复

为什么重要：Agent 的每个环节都依赖"模型输出 → 程序可解析的数据"。
"求求你输出 JSON" 不可靠，工程做法是：schema 约束 + 校验 + 失败带错误信息重试。

运行：uv run python lessons/d3_structured_output.py
✅ 验收：三段测试文本全部正确解析，且能解释"校验失败后把什么信息塞回了重试 prompt"。
"""

import os

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, Field

load_dotenv()
client = OpenAI(base_url=os.getenv("LLM_BASE_URL"), api_key=os.getenv("LLM_API_KEY"))
MODEL = os.getenv("LLM_MODEL", "deepseek-chat")


# ── 任务 1：定义目标数据结构（Pydantic，D1 已练过）───────────────────────
class WorkExperience(BaseModel):
    company: str
    role: str
    years: float = Field(description="该段工作经历年数")


class Resume(BaseModel):
    name: str
    email: str | None = None          # 注意：脏数据里 email 可能缺失 → 用 None 容错
    skills: list[str] = []
    experiences: list[WorkExperience] = []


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
    raise NotImplementedError("任务 2：由你实现")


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
]

if __name__ == "__main__":
    for i, text in enumerate(DIRTY_TEXTS, 1):
        print(f"── 测试 {i} ──")
        try:
            resume = extract_resume(text)
            print(resume.model_dump_json(indent=2))
        except Exception as e:  # noqa: BLE001 —— 演示脚本故意兜住一切异常，展示"每段脏数据的失败形态"
            print(f"❌ 失败：{type(e).__name__}: {e}")
