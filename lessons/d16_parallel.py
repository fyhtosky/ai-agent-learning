"""W3-D4: 并行子任务——Send API 动态派发 + operator.add 合并。

架构：START -> planner(拆任务判依赖) -(Send×N)-> worker(×N 并行) -> merge(汇合) -> END
红线：并行写共享字段必须有 reducer——两分支同时返回普通 list 会抛 InvalidUpdateError
判据：后一个子任务的输入依赖前一个的输出 = 必须串行；无数据依赖才能并行
"""

from __future__ import annotations

import json
import operator  # operator.add：subtask_results 字段的 reducer——list 拼接语义
import sys
import time  # 时间戳：并行生效的铁证（两路时间重叠）
from pathlib import Path
from typing import Annotated, Literal, TypedDict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # lessons 的上一级 = 仓库根

import asyncio

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send  # 动态派发：条件边返回 Send(node, 私有切片) 列表 = N 路并行
from pydantic import BaseModel
from pydantic_core import ValidationError

import minagent.rag
import minagent.tools.builtin  # noqa: F401 —— 副作用导入：内置工具注册（勿删！）
from minagent.llm_client import gotcha  # 带重试的调用入口
from minagent.tools.registry import registry  # 工具花名册：worker 从这里领 schema、经它执行

# ---------------专家登记表（D3 的 EXPERTS 原样复用）---------------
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


# ---------------状态---------------
class AgentState(TypedDict):
    original_question: str  # 原始问题：每个 Send 切片里都要带（子任务描述的语义锚）
    subtasks: list  # planner 写：[{task, expert}]；dispatch 读。单写者，普通 list 即可
    # ⭐ reducer 拼接语义：N 个并行 worker 各交一份 {task, summary, start, end}，框架负责拼成完整列表
    # 并行写没有 reducer = InvalidUpdateError（今天的红线）
    subtask_results: Annotated[list, operator.add]
    final: str  # merge 写：合成答案


# ---------------planner 的拆题模型---------------
class Subtask(BaseModel):
    """一个独立的子任务。"""

    task: str  # 子任务描述（自包含：脱离原问题也能看懂要干什么）
    expert: Literal["research", "coder"]  # 该用哪个专家


class Plan(BaseModel):
    """拆题规则（写进 planner prompt）：
    - 只拆**相互独立**（无数据依赖）的子任务，1~3 个
    - 检测到依赖链（后一步要用前一步的产出）时，只保留第一步作为唯一子任务
      ——依赖场景是 D3 接力模式的辖区，今天不硬拆
    """

    subtasks: list[Subtask]


# ---------------节点---------------


def _tools_schemas(names: list[str]) -> list[dict]:
    """从 registry 取指定工具的 OpenAI 风格 schema（过滤），供 LLM 调用。"""
    want = set(names)  # 转集合：成员判断 O(1)
    # 全量 schema 里过滤出本专家名下的——工具子集 = 上下文账本的最小化（拆专家动机之一）
    return [s for s in registry.to_openai_schemas() if s["function"]["name"] in want]


async def planner_node(state: AgentState) -> dict:
    """读原问题 -> LLM 拆题（Plan）-> 写 {"subtasks": [...]}。
    D3 配方照抄：schema 嵌入 prompt -> gotcha -> json.loads -> model_validate -> 失败重问。
    """
    # TODO ① schema = Plan.model_json_schema()，prompt = 拆题规则 + 用户原问题
    # TODO ② resp = await gotcha(context)；plan = Plan.model_validate(json.loads(resp.content))
    # TODO ③ 失败重问一次（参考 D3 supervisor 的写法）
    # TODO ④ 打印拆题结果到 stderr：[planner] 拆出 N 个子任务：...
    # TODO ⑤ return {"subtasks": [{"task": s.task, "expert": s.expert} for s in plan.subtasks]}
    schema = Plan.model_json_schema()
    system = (
        "你是问题分析大师，需要你基于用户的提问拆解成独立的工单， 派发给对应的工单执行者。"
        f"要求输出规则符合schema 的 JSON，不要多余文字：\n{json.dumps(schema, ensure_ascii=False)}"
    )
    # 问题组装
    prompt = [
        {"role": "system", "content": system},
        {"role": "user", "content": state["original_question"]},
    ]
    resp = await gotcha(prompt)
    try:
        plan = Plan.model_validate(json.loads(resp.content))
    except (json.JSONDecodeError, ValidationError):
        retry = await gotcha(
            prompt + [{"role": "user", "content": "你上次输出不是合法 JSON，请只输出 JSON"}]
        )
        plan = Plan.model_validate(json.loads(retry.content))

    print(f"[subtasks] -> {plan.subtasks} ", file=sys.stderr)
    return {"subtasks": [s.model_dump() for s in plan.subtasks]}


async def worker_node(slice: dict) -> dict:
    """迷你专家循环（D3 expert_node 的变体，两处不同）：
    ① 输入不是共享 State，是 Send 的私有切片 {task, expert, original_question}
    ② 返回 {"subtask_results": [一份]}——reducer 负责拼接，每分支只交自己那一份（拼全量=越权）
    """
    cfg = EXPERTS[slice["expert"]]
    start = time.monotonic()  # ⏱ 入场打卡（monotonic 测时长不怕系统对时）

    # TODO ① 私有上下文：[人设] + [一条 user 消息：原始问题 + 本工单]
    # TODO ② tools = _tools_schemas(cfg["tools"])；allowed = set(cfg["tools"])
    # TODO ③ 迷你循环（上限 8）：gotcha(context, tools=tools)
    #        - 无 tool_calls -> summary = resp.content，break
    #        - 有 -> 翻译回填 + registry.execute + 配对（D3 expert_node 照搬）
    # TODO ④ end = time.monotonic()（出场打卡）
    # TODO ⑤ return {"subtask_results": [{"task": slice["task"], "summary": summary,
    #              "start": start, "end": end}]}

    # 人设必须用专家自己的（research/coder 的纪律不能丢），补一句并行工单的语境
    system = (
        cfg["system"] + "\n你只负责完成分配给你的这一个子任务，完成后输出该子任务的自包含结论。"
    )
    context = [
        {"role": "system", "content": system},
        {"role": "user", "content": slice["original_question"] + "\n" + slice["task"]},
    ]
    tools = _tools_schemas(cfg["tools"])
    allowed = set(cfg["tools"])
    for _ in range(8):
        summary = None  # 每轮重置：真总结只在"无 tool_calls"时诞生；工具结果用独立变量，防止污染
        resp = await gotcha(context, tools=tools)
        if not resp.tool_calls:
            summary = resp.content
            break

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
        for t in resp.tool_calls:  # 逐个执行工具（支持模型一次并行要多个）
            if t.name not in allowed:
                # 越权 = 反馈给模型让它换，不是崩（错误=环境反馈的老哲学，在专家层延续）
                content = f"工具 {t.name} 不在本专家权限内"
            else:
                # registry.execute：唯一执行入口——自带查重/JSON 解析/async 分发/错误转字符串全套防御
                content = await registry.execute(t.name, t.arguments)
            context.append(
                {
                    "role": "tool",
                    "tool_call_id": t.id,  # 与 assistant 的 tool_calls[i].id 配对，缺了下次请求 400
                    "content": content,  # 工具结果（含错误文本）——只进私有 context，永不上黑板
                }
            )
    end = time.monotonic()
    if summary is None:  # 循环耗尽也没得出总结：诚实标记，不拿工具输出冒充（D3 的兜底纪律）
        summary = "达到循环上限，未能得出该子任务的最终结论"
    return {
        "subtask_results": [{"task": slice["task"], "summary": summary, "start": start, "end": end}]
    }


def dispatch(state: AgentState) -> list:
    """条件边：不返回节点名，返回 Send 列表——每条 Send = (目标节点, 私有切片)。

    N 条 Send = worker 的 N 个并行实例，同一 superstep 同时执行（并行本体）。
    """
    return [
        Send(
            "worker",
            {
                "task": st["task"],  # 工单
                "expert": st["expert"],  # 人设 + 工具子集的钥匙
                "original_question": state["original_question"],  # 语义锚
            },
        )
        for st in state["subtasks"]
    ]


async def merge_node(state: AgentState) -> dict:
    """汇合点：走到这里时，LangGraph 已保证所有并行分支跑完（join 语义内建），
    subtask_results 已被 reducer 拼成完整列表。"""
    results = state["subtask_results"]
    ques = state["original_question"]

    # ⭐ 并行证据（今天的核心实验交付）：各 worker 起止时间 + 重叠判定
    starts = [r["start"] for r in results]
    ends = [r["end"] for r in results]
    for r in results:
        print(f"[merge] worker[{r['task']}] {r['start']:.2f}s ~ {r['end']:.2f}s", file=sys.stderr)
    if len(results) > 1:
        # 重叠判据：最晚的开工时间早于最早的收工时间 = 两路确实同时在场
        if max(starts) < min(ends):
            print("[merge] ⚡ 时间重叠 -> 并行生效", file=sys.stderr)
        else:
            print("[merge] 时间不重叠 -> 实际是串行执行的", file=sys.stderr)
    else:
        print("[merge] 单任务派发，无并行可比（依赖链场景的正常行为）", file=sys.stderr)

    content = []
    for result in results:
        print(f"[result] -> {result} ", file=sys.stderr)
        content.append(f"问题:{result['task']}答案：{result['summary']}")
    system = "你是一名“总编辑型研究整合专家”。你的唯一任务是：把多个子任务的结果整合成针对原问题的完整回答。"
    prompt = [
        {"role": "system", "content": system},
        {"role": "user", "content": ques + "\n" + "\n".join(content)},
    ]
    resp = await gotcha(prompt)
    return {"final": resp.content}


# ---------------组图---------------


def _build_graph():
    graph = StateGraph(AgentState)
    graph.add_node("planner", planner_node)
    graph.add_node("worker", worker_node)
    graph.add_node("merge", merge_node)
    graph.add_edge(START, "planner")
    # Send 自带目标节点，条件边无需映射表
    graph.add_conditional_edges("planner", dispatch)
    # ⭐ join 语义：N 个 worker 实例全部完成后，merge 才执行一次
    graph.add_edge("worker", "merge")
    graph.add_edge("merge", END)
    return graph.compile()


# ---------------自测：三问---------------


async def main_async() -> None:
    """单事件循环老规矩（模块级 OpenAI 单例绑定首循环，坑 1）。"""
    app = _build_graph()  # 图建一次，三问复用
    questions = [
        # 期望：2x research 并行，时间重叠
        "对比笔记里 RRF 和原子组裁剪各自的思路",
        # 期望：research + coder 不同专家并行
        "查笔记里 RRF 是什么，同时在 /tmp 写 parallel_test.txt 内容写 ok",
        # 期望：单子任务（依赖链不硬拆 -> 自然串行）
        "查 RRF 是什么，然后把解释写到 /tmp/rrf.txt",
    ]
    for q in questions:
        print(f"\n{'=' * 20} 问题：{q}", file=sys.stderr)
        state = {"original_question": q}
        result = await app.ainvoke(state, config={"recursion_limit": 25})
        print(f"\n[最终回答] {result['final']}", file=sys.stderr)


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
