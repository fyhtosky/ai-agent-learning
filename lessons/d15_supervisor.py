"""W3-D3: Multi-agent Supervisor——路由与专家分离。

架构：START -> supervisor -(条件边)-> research/coder -> 回 supervisor -> ... -> FINISH -> END
三决策：LLM 路由（结构化输出）/ 专家只回总结（上下文隔离，决策 B）/ messages+next 双字段状态（无 reducer）
角色类比：Dubbo——supervisor 是注册中心+智能路由，专家节点是 Provider，messages 是共享传话区。
"""

from __future__ import annotations  # 允许类型注解引用稍后定义的名字

import json  # supervisor 的结构化输出解析：raw 文本 -> dict
import sys  # sys.stderr：路由轨迹/日志的出口（本脚本的 stdout 可能被重定向）
from pathlib import Path  # 定位仓库根：lessons/ 脚本直接运行时 sys.path 里没有仓库根
from typing import Literal, TypedDict  # Literal=路由枚举约束；TypedDict=LangGraph 状态的结构声明

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # lessons 的上一级 = 仓库根
# ⚠️ 只写注释不写这两行 = 第二天重犯（python lessons/xxx.py 时 sys.path[0] 是 lessons/，import minagent 必炸）

import asyncio  # main_async 里所有问题跑在同一个事件循环（模块级 OpenAI 单例绑死首循环——坑 1）

from langgraph.graph import END, START, StateGraph  # 图的三件套：状态图 / 起点哨兵 / 终点哨兵
from pydantic import BaseModel  # Route 路由模型：schema 生成 + model_validate 校验
from pydantic_core import (
    ValidationError,
)  # model_validate 失败抛的就是它（pydantic v2 拆出的核心包）

import minagent.rag  # 副作用导入：rag.py 被 import 时把 retrieve_notes 登记进本进程的 registry（勿删！）
import minagent.tools.builtin  # noqa: F401 —— 副作用导入：内置 8 工具登记（勿删！缺了 registry 出厂即空）
from minagent.llm_client import (
    gotcha,
)  # 你带重试的调用入口（D1 手艺）：吃 OpenAI dict，吐 LLMResponse
from minagent.tools.registry import registry  # 工具花名册：专家从这里领 schema、经它执行工具


# ---------------状态----------------
class AgentState(TypedDict):
    messages: list  # 传话区：用户问题 + 各专家总结。普通 list 不加 reducer——
    #                 节点返回"完整新列表"（后写覆盖），元素全程是 OpenAI dict（与 gotcha 对齐，
    #                 若用 add_messages 会被转成框架 Message 对象，手写客户端序列化必炸——坑 2）
    next: str  # 调度信号：supervisor 写入，条件边读取，取值 research/coder/FINISH


# ---------------路由模型----------------
class Route(BaseModel):
    """supervisor 的结构化输出。"""

    next: Literal["research", "coder", "FINISH"]  # Literal 枚举约束：LLM 只能三选一，没得跑
    reason: str  # 强迫它写理由：路由质量更高，且你调试也能看到它的心思


# ---------- 专家登记表（唯一事实源：supervisor 的 prompt 从这里生成，别手抄两份） ----------
EXPERTS = {
    "research": {
        # 人设：术业专攻 + 纪律（先探索再动手）+ 输出自包含（决策 B 的代价：
        # 总结=接力棒，只说"我查完了"会让后续专家拿到空接力棒）
        "system": "你是学习笔记检索专家。只使用 retrieve_notes 工具检索作者的 Agent 学习笔记。"
        "最终回复必须自包含：结论 + 关键出处/原文片段，不许只说'我查完了'。",
        "tools": ["retrieve_notes"],  # 只领自己名下的工具（选择题效应：工具越少选错概率越低）
    },
    "coder": {
        "system": "你是代码执行专家。可用 read_file / write_file / list_dir / run_shell。"
        "先探索再动手（写文件前先 list_dir）。最终回复必须自包含：做了什么 + 结果。",
        "tools": ["read_file", "write_file", "list_dir", "run_shell"],
    },
}


def _tools_schemas(names: list[str]) -> list[dict]:
    """从 registry 取指定工具的 OpenAI 风格 schema（过滤），供 LLM 调用。"""
    want = set(names)  # 转集合：成员判断 O(1)
    # 全量 schema 里过滤出本专家名下的——工具子集 = 上下文账本的最小化（拆专家动机之一）
    return [s for s in registry.to_openai_schemas() if s["function"]["name"] in want]


# ---------- 节点 ----------


async def supervisor_node(state: AgentState) -> dict:
    """调度员节点：读 messages（用户问题 + 已有总结）-> LLM 结构化输出 Route -> 写 {"next": ...}。
    自己绝不回答问题——它只读"传话区"，输出"调度信号"，一个字的分析都不落进黑板。
    """
    # ① 名单从 EXPERTS 生成（唯一事实源：加专家只改 EXPERTS，prompt 自动跟上）
    lines = []
    for k, v in EXPERTS.items():
        lines.append(
            f"- {k}: {v['system']}"
        )  # 名单里放完整 system：省事但偏长；可加 desc 短描述省 token
    roster = "\n".join(lines)
    schema = (
        Route.model_json_schema()
    )  # D3 老配方：把 Pydantic 模型的 schema 嵌进 prompt，让模型照着输出
    system = (
        "你是多智能体系统的调度员，只负责路由，绝不亲自回答问题。\n"
        f"可用专家：\n{roster}\n"
        # FINISH 判据写进 prompt：不给标准，supervisor 就会无限派活（防线之一，外面还有 recursion_limit）
        "规则：用户问题已被充分回答 → FINISH；"
        "需要检索学习笔记 → research；需要读写文件/执行命令 → coder。\n"
        f"只输出符合此 schema 的 JSON，不要多余文字：\n{json.dumps(schema, ensure_ascii=False)}"
    )
    # 私有上下文 = [调度员人设] + 黑板传话区（用户问题 + 各专家总结）——它见不到任何中间过程（决策 B）
    context = [{"role": "system", "content": system}] + list(state["messages"])
    # ② D3 配方：调用 -> json.loads -> model_validate；失败重问一次
    resp = await gotcha(context)  # supervisor 不带 tools——它只动嘴不动手（派活的没有工具）
    try:
        route = Route.model_validate(
            json.loads(resp.content)
        )  # 文本 -> dict -> Route 实例（校验+取属性）
    except (json.JSONDecodeError, ValidationError):
        # 非法输出重问一次（主动方的验收特权）；仍失败就让它炸——看见比掩盖好（笔记卡点：生产可降级 FINISH）
        retry = await gotcha(
            context + [{"role": "user", "content": "你上次输出不是合法 JSON，请只输出 JSON"}]
        )
        route = Route.model_validate(json.loads(retry.content))

    # 路由轨迹打 stderr：验收就看它——四问 8 跳，每跳带理由（轨迹是终审的证词）
    print(f"[supervisor] -> {route.next}  ({route.reason})", file=sys.stderr)
    return {"next": route.next}  # 只写调度信号，不碰 messages（读写权责表的纪律）


def make_expert_node(name: str):
    """工厂：返回该专家的节点函数（闭包捕获人设 + 工具清单——晚绑定的正确解法）。

    为什么用工厂：闭包捕获的是"变量"不是"值"。循环里直接定义会让所有闭包
    共享循环变量、全指向最后一个名字（对照 JS 的 var i + 监听器）；工厂让每次
    调用创建新作用域，cfg 被"锁"进当次返回的 expert_node 里。
    """
    cfg = EXPERTS[name]  # 该专家的人设与工具清单，随闭包一起被捕获

    async def expert_node(state: AgentState) -> dict:
        """私有迷你循环（Week 1 手写循环的缩微版）：
        私有上下文 = [本专家 system] + state.messages（共享传话区 = 它的外部记忆）
        循环：gotcha(tools=自己的子集) → 有 tool_calls 就本地执行回填 → 直到无 tool_calls
        返回 {"messages": 旧黑板 + [最终总结]}——中间过程烂在节点里，黑板上只留结论（决策 B）
        """
        # 私有上下文：人设排第一（OpenAI 惯例）+ 防御性拷贝共享黑板（绝不原地改 state）
        context = [{"role": "system", "content": cfg["system"]}] + list(state["messages"])
        tools = _tools_schemas(cfg["tools"])  # 只领自己名下的 schema
        allowed = set(cfg["tools"])  # 权限门集合：越权工具直接拒绝（门在专家层，不在 registry 层）
        for _ in range(
            8
        ):  # 迷你循环上限：防专家自己转圈（supervisor 有 recursion_limit，专家有这把尺）
            resp = await gotcha(
                context, tools=tools
            )  # ⚠️ 必须带 tools=tools：不带则 LLM 永远不发起工具调用
            if not resp.tool_calls:
                # 不再需要工具 = 想出最终答案。⭐ 决策 B 落地点：旧黑板 + 一条新总结（全程 dict），
                # 中间过程（工具原始输出、反复试错）只活在 context 里，随节点销毁
                return {
                    "messages": state["messages"] + [{"role": "assistant", "content": resp.content}]
                }
            # 翻译动作（Week 1 手艺）：assistant + tool_calls 回填私有上下文，形成协议要求的配对链
            context.append(
                {
                    "role": "assistant",
                    "content": resp.content or "",  # 有时模型边调工具边说话；没有就空串占位
                    "tool_calls": [
                        {
                            "id": t.id,  # 调用 id——和后面 tool 消息的 tool_call_id 配对（API 硬约束）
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

        # 循环兜底：8 轮还没出总结，把失败本身作为总结上黑板（诚实汇报，让 supervisor 能判断）
        return {
            "messages": state["messages"]
            + [{"role": "assistant", "content": "达到循环上限，未能得出最终结论"}]
        }

    return expert_node  # 工厂交货：一个锁定了 cfg 的专家节点


def _build_graph():
    """组图：START -> supervisor -(条件边)-> research/coder -> 回 supervisor -> ... -> FINISH -> END。
    专家干完必须回调度台——下一跳由 supervisor 决定（handoff 语义）。"""
    graph = StateGraph(AgentState)  # 用今天的双字段状态建图
    graph.add_node("supervisor", supervisor_node)  # 调度员节点
    graph.add_node("research", make_expert_node("research"))  # 工厂各造一个专家节点
    graph.add_node("coder", make_expert_node("coder"))
    graph.add_edge(START, "supervisor")  # 入口永远是调度台：第一跳也是路由
    graph.add_conditional_edges(
        "supervisor",  # 从 supervisor 出发的三岔口
        lambda s: s["next"],  # 读调度信号决定去哪
        {"research": "research", "coder": "coder", "FINISH": END},  # 映射表：FINISH 直达终点
    )
    graph.add_edge("research", "supervisor")  # 专家干完回调度台（handoff 循环的关键边）
    graph.add_edge("coder", "supervisor")
    app = graph.compile()  # 编译成可执行图
    return app


async def run_one(question: str) -> None:
    """跑一个问题：初始状态只放用户问题，图自己完成 路由->执行->汇报->终审 全流程。"""
    state = {"messages": [{"role": "user", "content": question}]}  # 黑板的初始内容：一条用户消息
    app = _build_graph()
    # recursion_limit：supervisor 无限派活的最后防线（D12 的 GraphRecursionError 老朋友）
    result = await app.ainvoke(state, config={"recursion_limit": 25})
    # dict 世界访问方式：messages 元素是 dict，取内容用 ["content"]（坑 3 的教训）
    print(f"\n[最终回答] {result['messages'][-1]['content']}", file=sys.stderr)


# ---------- 自测 ----------


async def main_async() -> None:
    """所有问题跑在同一个事件循环里——llm_client 的 OpenAI 客户端是模块级单例，
    绑定在首次 asyncio.run 创建的循环上；每问各开一个循环会触发 'Event loop is closed'（坑 1）。"""
    questions = [
        "帮我查一下笔记里关于上下文裁剪的内容",  # 期望 research
        "在 /tmp 写一个 hello.txt，内容写 hello",  # 期望 coder
        "先查笔记里 RRF 是什么，再把解释写到 /tmp/rrf.txt",  # 期望 research -> coder 接力（压轴）
        "随便看看",  # 模糊问题：观察创造性路由
    ]
    for q in questions:
        print(f"\n{'=' * 20} 问题：{q}", file=sys.stderr)
        await run_one(q)  # 同一循环内逐问执行（坑 1 的修法）


def main() -> None:
    asyncio.run(main_async())  # 整个脚本唯一的一次 asyncio.run（单例客户端绑定在这个循环上）


if __name__ == "__main__":
    main()
