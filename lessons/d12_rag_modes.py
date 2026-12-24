"""Day 12 练习：RAG 接入 Agent——两种模式对比 + 引用溯源

模式 A（agentic RAG）：retrieve_notes 已注册为工具 → Agent 自主决定何时检索
模式 B（管线 RAG）：StateGraph——retrieve 节点 → generate 节点（确定性流程）

对比维度：
    ① 模型会不会自主检索？（A 看模型决策；B 必然检索）
    ② 回答质量与引用标注
    ③ token 消耗对比

前置：minagent/rag.py 已提供 retrieve_notes 工具（agent.py 补一行
     import minagent.rag 即可在模式 A 中使用）。

运行：uv run python lessons/d12_rag_modes.py [a|b|both]
✅ 验收：两种模式都能回答"emitted 设计解决什么问题？"且带出处引用
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 项目根（lessons 引导惯例——必须在 minagent 导入之前）

import os
from typing import TypedDict

from dotenv import load_dotenv

from minagent.rag import search_notes

load_dotenv()

QUESTION = "emitted 设计解决什么问题？它是怎么实现的？"
SHOW_REFERENCE = "\n\n（回答末尾请列出你参考了哪些资料来源）"


# ── 模式 A：agentic RAG（retrieve 是工具，模型自主决定）──────────────────
async def mode_a() -> None:
    from minagent.agent import MiniAgent

    agent = MiniAgent()
    print("── 模式 A：agentic（模型自主决定是否检索）──")
    result = await agent.run(QUESTION + SHOW_REFERENCE)
    print("最终回答:", (result or "")[:500])

class RAGState(TypedDict):
    question: str
    contexts: list[dict]
    answer: str


# ── 模式 B：管线 RAG（先检索后生成，确定性流程）──────────────────────────
async def mode_b() -> None:
    from langchain_openai import ChatOpenAI
    from langgraph.graph import END, START, StateGraph

    llm = ChatOpenAI(
        model=os.getenv("LLM_MODEL", "GLM-5.3-Flash"),
        api_key=os.getenv("LLM_API_KEY"),
        base_url=os.getenv("LLM_BASE_URL"),
        temperature=0.3,
    )

    # TODO 1: 定义 RAGState（TypedDict）：question / contexts / answer
    # TODO 2: retrieve 节点——确定性检索（必查）
    #   提示：from minagent.rag import search_notes
    #   返回 {"contexts": [...]}（检索结果列表）
    # TODO 3: generate 节点——把检索结果注入 prompt 让 LLM 回答，要求标注来源
    #   提示：llm.invoke(构造好的 prompt) → {"answer": ...}
    # TODO 4: StateGraph 串成线性管线（retrieve → generate → END）并 invoke

    print("── 模式 B：管线 RAG(先检索后生成，确定性流程）──")
    def retrieve(state: RAGState):
        results=search_notes(state["question"])
        return {"contexts": results}
    def generate(state: RAGState):
        results=state["contexts"]
        # 把检索结果格式化成带编号和来源的上下文块
        context_text = "\n\n".join(
            f"[{i + 1}] 来源：{c.get('source', '未知')}\n{c.get('text', c)}"
                for i, c in enumerate(results)
        )
        prompt = (
            "请基于以下资料回答问题，并用 [编号] 标注来源。"
            "资料不足时明确说明，不要编造。\n\n"
            f"资料：\n{context_text}\n\n"
            f"问题：{state['question']}\n\n答案："
        )
        answer = llm.invoke(prompt)
        if hasattr(answer, "content"):
            answer = answer.content
        return {"answer": answer}
    builder = StateGraph(RAGState)
    builder.add_node("retrieve", retrieve)
    builder.add_node("generate", generate)
    builder.add_edge(START, "retrieve")
    builder.add_edge("retrieve", "generate")
    builder.add_edge("generate", END)
    graph=builder.compile()
    result=graph.invoke({"question": QUESTION})
    print(result["answer"])


async def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "both"
    if mode in ("a", "both"):
        await mode_a()
    if mode in ("b", "both"):
        print("mode_b\n\n")
        await mode_b()


if __name__ == "__main__":
    import sys

    asyncio.run(main())
