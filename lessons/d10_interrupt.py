"""Day 10 练习：interrupt() 人工审批——human-in-the-loop

与 Week 1 run_shell 黑名单拦截的对比：
    黑名单拦截 = 硬拦截（命中即死，不可协商）
    interrupt   = 可编程审批（暂停 → 人类决策 → 带着决策继续）

机制：
    节点内调用 interrupt(问题数据) → 图【暂停】并把问题抛给外部
    外部用 Command(resume=决策值) + 【同一个 thread_id】恢复 → interrupt() 的返回值 = 决策值

⚠️ 全天最大的陷阱（实测验证）：
    resume 后节点会【从头重新执行】——interrupt 之前的代码会再跑一遍！
    所以副作用（写文件/发请求/计数器）必须放在 interrupt 之后。
    本练习用"副作用计数器"让你亲眼看到这个重跑行为。

运行：uv run python lessons/d10_interrupt.py
✅ 验收：四项全过（见下）
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 项目根（lessons 引导惯例）

from typing import Annotated  # noqa: E402

import operator  # noqa: E402
import typing  # noqa: E402

from langgraph.checkpoint.memory import MemorySaver  # noqa: E402
from langgraph.graph import StateGraph, START, END  # noqa: E402
from langgraph.types import Command, interrupt  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv()


# 自定义 reducer：log 用 operator.add 累加。
# D8 的 add_messages 是框架预置版 reducer；这里手写一个最简版，
# 理解核心机制：【同名字段】的合并规则由 reducer 决定——add = 列表拼接，不写 = 覆盖
class State(typing.TypedDict):
    command: str
    log: Annotated[list[str], operator.add]   # 每个节点返回的 log 片段会被【拼接】而不是覆盖


# 副作用计数器：验证"resume 后节点从头重跑"的关键道具
SIDE_EFFECTS = {"exec_count": 0}


def risky_action(state: State) -> dict:
    """执行一个（模拟的）危险操作——执行前需要人工审批"""
    command = state["command"]

    # ⚠️ 副作用探针：观察它在 resume 后会不会再跑一次（陷阱验证）
    SIDE_EFFECTS["exec_count"] += 1
    print(f"  [副作用探针] risky_action 第 {SIDE_EFFECTS['exec_count']} 次进入")

    #  调用 interrupt() 暂停图，把审批问题抛给人类
    #   问题数据自定（如 {"question": "是否执行该命令？", "command": command}）
    #   interrupt() 的返回值 = 人类恢复时传入的决策（Command(resume=...)）
    question={"question": "是否执行该命令？", "command": command}
    decision=interrupt(question)

    # 根据 decision 分支（注意：这些代码在 resume 后才会执行）
    if decision is True:
        return {"log": [f"✅ 已批准并执行: {command}"]}
    return {"log": [f"🚫 已被人工拒绝: {command}"]}


def build_graph(checkpointer):
    builder = StateGraph(State)
    builder.add_node("risky_action", risky_action)
    builder.add_edge(START, "risky_action")
    builder.add_edge("risky_action", END)
    return builder.compile(checkpointer=checkpointer)


def _print_snapshot(graph, config) -> None:
    """打印快照：重点观察 next——中断时它【非空】，显示待执行的节点"""
    snap = graph.get_state(config)
    print(f"  [快照] next={snap.next} | step={snap.metadata.get('step')}")


def main() -> None:
    graph = build_graph(MemorySaver())
    config = {"configurable": {"thread_id": "approval-demo"}}

    print("── 场景 ①：发起危险操作 → 图暂停在审批节点 ──")
    result = graph.invoke({"command": "git push --force origin main"}, config=config)
    print(result["__interrupt__"])
    #  观察 result 里的 __interrupt__ 字段（中断信息就在这里）
    #         再调用 _print_snapshot(graph, config)——对照 D9：完整结束时 next 为空，
    #         中断时 next 非空（伏笔兑现）
    _print_snapshot(graph, config)

    print("\n── 场景 ②：人工拒绝（resume=False）──")
    #  用 Command(resume=False) + 【同一个 config】恢复
    #   观察两点：① 副作用探针是否又执行了一次（从头重跑的证据）
    #            ② log 里是"已被人工拒绝"
    result = graph.invoke(Command(resume=False), config=config)
    _print_snapshot(graph, config)
    print("  log:", result["log"])

    print("\n── 场景 ③：换新槽位，人工批准（resume=True）──")
    config_b = {"configurable": {"thread_id": "approval-demo-2"}}
    graph.invoke({"command": "git push --force origin main"}, config=config_b)
    #  Command(resume=True) 批准 → log 里是"已批准并执行"
    result = graph.invoke(Command(resume=True), config=config_b)
    _print_snapshot(graph, config)
    print("  log:", result["log"])

    print("\n── 验收清单 ──")
    print("① 中断时 snapshot.next 非空且指向 risky_action")
    print("② 拒绝路径：log = 已被人工拒绝")
    print("③ 批准路径：log = 已批准并执行")
    print("④ 副作用探针计数 > 中断次数（节点从头重跑的实证）→ 写进笔记！")
    print(f"   （当前探针计数: {SIDE_EFFECTS['exec_count']}）")


if __name__ == "__main__":
    main()
