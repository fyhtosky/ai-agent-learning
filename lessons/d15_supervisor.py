from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Literal, TypedDict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # lessons 的上一级 = 仓库根

import asyncio

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel
from pydantic_core import ValidationError

import minagent.rag
import minagent.tools.builtin  # noqa: F401 —— 副作用导入：内置工具注册（勿删！）
from minagent.llm_client import gotcha  # 你带重试的调用入口（D1 手艺）
from minagent.tools.registry import registry  # 工具花名册：专家从这里领工具


# ---------------状态----------------
class AgentState(TypedDict):
    messages: list
    next: str


# ---------------路由模型----------------
class Route(BaseModel):
    """supervisor 的结构化输出。"""

    next: Literal["research", "coder", "FINISH"]  # Literal三层约束
    reason: str  # 强迫它写理由：路由质量更高，且你调试也能看到它的心思


# ---------- 专家登记表（唯一事实源：supervisor 的 prompt 从这里生成，别手抄两份） ----------


EXPERTS = {
    "research": {
        "system": "你是学习笔记检索专家。只使用 retrieve_notes 工具检索作者的 Agent 学习笔记。"
        "最终回复必须自包含：结论 + 关键出处/原文片段，不许只说'我查完了'。",
        "tools": ["retrieve_notes"],
    },
    "coder": {
        "system": "你是代码执行专家。可用 read_file / write_file / list_dir / run_shell。"
        "先探索再动手（写文件前先 list_dir）。最终回复必须自包含：做了什么 + 结果。",
        "tools": ["read_file", "write_file", "list_dir", "run_shell"],
    },
}


def _tools_schemas(names: list[str]) -> list[dict]:
    """从 registry 取指定工具的 OpenAI 风格 schema（过滤），供 LLM 调用。"""
    want = set(names)
    return [s for s in registry.to_openai_schemas() if s["function"]["name"] in want]


# ---------- 节点 ----------


async def supervisor_node(state: AgentState) -> dict:
    """读 messages（用户问题 + 已有总结）→ LLM 结构化输出 Route → 写 {"next": ...}
    自己绝不回答问题，只派活。
    TODO: ① prompt = 路由指令 + 专家名单（从 EXPERTS 生成）+ messages 内容
         ② gotcha 调用（低温度、强制 JSON，用你 D3 的结构化输出手艺）
         ③ 解析 Route；next 不合法 → 重问一次；仍失败 → 兜底 FINISH（说得出理由）
    """
    # ① 名单从 EXPERTS 生成（先给每个专家加一句简短 desc，别手抄两份）

    lines = []
    for k, v in EXPERTS.items():
        lines.append(f"- {k}: {v['system']}")
    roster = "\n".join(lines)
    schema = Route.model_json_schema()  # D3 老配方：schema 嵌进 prompt，让模型照着输出
    system = (
        "你是多智能体系统的调度员，只负责路由，绝不亲自回答问题。\n"
        f"可用专家：\n{roster}\n"
        "规则：用户问题已被充分回答 → FINISH；"
        "需要检索学习笔记 → research；需要读写文件/执行命令 → coder。\n"
        f"只输出符合此 schema 的 JSON，不要多余文字：\n{json.dumps(schema, ensure_ascii=False)}"
    )
    context = [{"role": "system", "content": system}] + list(state["messages"])
    # ② D3 配方：调用 → json.loads → model_validate；失败重问一次
    resp = await gotcha(context)  # supervisor 不带 tools——它只动嘴不动手
    try:
        route = Route.model_validate(json.loads(resp.content))
    except (json.JSONDecodeError, ValidationError):
        retry = await gotcha(
            context + [{"role": "user", "content": "你上次输出不是合法 JSON，请只输出 JSON"}]
        )
        route = Route.model_validate(json.loads(retry.content))  # 仍失败就让它炸——看见比掩盖好

    print(f"[supervisor] -> {route.next}  ({route.reason})", file=sys.stderr)  # 路由轨迹，验收要看
    return {"next": route.next}


def make_expert_node(name: str):
    """工厂：返回该专家的节点函数（闭包捕获人设 + 工具清单——晚绑定的正确解法）。"""
    cfg = EXPERTS[name]

    async def expert_node(state: AgentState) -> dict:
        """私有迷你循环（Week 1 手写循环的缩微版）：
        私有上下文 = [本专家 system] + state.messages（共享传话区 = 它的外部记忆）
        循环：gotcha(tools=自己的子集) → 有 tool_calls 就本地执行回填 → 直到无 tool_calls
        返回 {"messages": [最终总结]}——中间过程烂在节点里，黑板上只留结论（决策 B）
        """
        context = [{"role": "system", "content": cfg["system"]}] + list(state["messages"])
        tools = _tools_schemas(cfg["tools"])
        allowed = set(cfg["tools"])
        allowed.add("server_time")
        for _ in range(8):
            resp = await gotcha(context, tools=tools)
            if not resp.tool_calls:
                return {
                    "messages": state["messages"] + [{"role": "assistant", "content": resp.content}]
                }
            context.append(
                {
                    "role": "assistant",
                    "content": resp.content or "",
                    "tool_calls": [
                        {
                            "id": t.id,
                            "type": "function",
                            "function": {"name": t.name, "arguments": t.arguments},
                        }
                        for t in resp.tool_calls
                    ],
                }
            )
            for t in resp.tool_calls:  # 逐个执行工具
                if t.name not in allowed:
                    content = f"工具 {t.name} 不在本专家权限内"  # 越权 = 反馈给模型，不是崩
                else:
                    content = await registry.execute(t.name, t.arguments)  # registry 已含全部分防御
                context.append({
                    "role": "tool",
                    "tool_call_id": t.id,
                    "content": content,
                })  # id 配对回填

        return {
            "messages": state["messages"]
            + [{"role": "assistant", "content": "达到循环上限，未能得出最终结论"}]
        }

    return expert_node


def _build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("research", make_expert_node("research"))
    graph.add_node("coder", make_expert_node("coder"))
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor", lambda s: s["next"], {"research": "research", "coder": "coder", "FINISH": END}
    )
    graph.add_edge("research", "supervisor")
    graph.add_edge("coder", "supervisor")
    app = graph.compile()
    return app


async def run_one(question: str) -> None:
    state = {"messages": [{"role": "user", "content": question}]}
    app = _build_graph()
    result = await app.ainvoke(state, config={"recursion_limit": 25})  # 死循环防线（D12 老朋友）
    print(f"\n[最终回答] {result['messages'][-1]['content']}", file=sys.stderr)


# ---------- 自测 ----------


async def main_async() -> None:
    """所有问题跑在同一个事件循环里——llm_client 的 OpenAI 客户端是模块级单例，
    绑定在首次 asyncio.run 创建的循环上；每问各开一个循环会触发 'Event loop is closed'。"""
    questions = [
        "帮我查一下笔记里关于上下文裁剪的内容",
        "在 /tmp 写一个 hello.txt，内容写 hello",
        "先查笔记里 RRF 是什么，再把解释写到 /tmp/rrf.txt",
        "随便看看",
    ]
    for q in questions:
        print(f"\n{'=' * 20} 问题：{q}", file=sys.stderr)
        await run_one(q)


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
