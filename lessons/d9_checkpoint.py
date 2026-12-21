"""Day 9 练习：checkpointer 持久化——重启不丢记忆（Week 1 手写版永远做不到的事）

概念：checkpointer = 给图外挂"存档系统"；thread_id = 存档槽位。
- MemorySaver：存内存 → 同进程多会话可用，进程重启全丢
- SqliteSaver：存 SQLite 文件 → 跨进程、跨重启

运行：
    uv run python lessons/d9_checkpoint.py                # 内存档三场景
    uv run python lessons/d9_checkpoint.py disk-write     # SqliteSaver 写入记忆
    uv run python lessons/d9_checkpoint.py disk-read      # 重新运行：读回记忆（跨进程验证）

✅ 验收：四个场景全过（见下）
"""

import os
import sqlite3
import sys
from pathlib import Path

from langchain_core.messages import HumanMessage

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 项目根（lessons 引导惯例）

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, MessagesState, StateGraph

load_dotenv()

llm = ChatOpenAI(
    model=os.getenv("LLM_MODEL", "GLM-5.3-Flash"),
    api_key=os.getenv("LLM_API_KEY"),
    base_url=os.getenv("LLM_BASE_URL"),
    temperature=0.3,
)

DB_PATH = str(Path(__file__).resolve().parent.parent / "checkpoint.db")


# ── 基础图：单节点线性图（专注记忆，不带工具）─────────────────────────────
def build_graph(checkpointer):
    """checkpointer 是唯一变量：传 MemorySaver 或 SqliteSaver"""
    builder = StateGraph(MessagesState)
    builder.add_node(
        "chat",
        lambda state: {"messages": [llm.invoke(state["messages"])]},
    )
    builder.add_edge(START, "chat")
    builder.add_edge("chat", END)
    return builder.compile(checkpointer=checkpointer)


# 两个"存档槽位"
CONFIG_A = {"configurable": {"thread_id": "conversation-a"}}
CONFIG_B = {"configurable": {"thread_id": "conversation-b"}}


# ── 场景 ①：同槽位连聊两轮 → 第二轮记得第一轮 ─────────────────────────────
def demo_same_thread() -> None:
    graph = build_graph(MemorySaver())
    # TODO 1: 第一轮——告诉模型一个暗号（如"记住暗号：西瓜霜"），CONFIG_A
    # TODO 2: 第二轮——问"暗号是什么？"，仍用 CONFIG_A
    # 断言/观察：回答里包含"西瓜霜"
    graph.invoke(
        {"messages": [HumanMessage("记住暗号：西瓜霜")]},
        config=CONFIG_A, )
    result=graph.invoke({"messages": [HumanMessage("暗号是什么?")]},
        config=CONFIG_A,)
    print("── ② demo_same_thread ──")
    for m in result["messages"]:
        print(f"  [{m.type}] {str(m.content)}")
    assert "西瓜霜" in result["messages"][-1].content
    print()


# ── 场景 ②：换槽位 → 完全失忆（会话隔离）──────────────────────────────────
def demo_thread_isolation() -> None:
    graph = build_graph(MemorySaver())
    # TODO 3: 先在 CONFIG_A 里说暗号，再用 CONFIG_B 问"暗号是什么"
    # 观察对比：① 同槽位 vs ② 异槽位的回答差异——thread_id 就是隔离边界
    graph.invoke(
        {"messages": [HumanMessage("记住暗号：大皮球")]},
        config=CONFIG_A, )
    result = graph.invoke(
        {"messages": [HumanMessage("暗号是什么?")]},
        config=CONFIG_B, )
    print("── ② demo_thread_isolation ──")
    for m in result["messages"]:
        print(f"  [{m.type}] {str(m.content)}")
    # 预期：异槽位 = 失忆，回答里【不应】出现大皮球
    assert "大皮球" not in result["messages"][-1].content
    print()


# ── 场景 ③：get_state——读档界面 ─────────────────────────────────────────
def demo_get_state() -> None:
    graph = build_graph(MemorySaver())
    # TODO 4: 先聊一轮，然后 snapshot = graph.get_state(CONFIG_A)
    # 观察：snapshot.values["messages"] 有几条？snapshot.config / next / metadata 里有什么？
    graph.invoke(
        {"messages": [HumanMessage("记住暗号：西瓜霜")]},
        config=CONFIG_A, )
    graph.invoke(
        {"messages": [HumanMessage("暗号是什么?")]},
        config=CONFIG_A, )
    graph.invoke(
        {"messages": [HumanMessage("暗号是什么?")]},
        config=CONFIG_B, )
    snapshot=graph.get_state(CONFIG_A)

    print("── ③ demo_get_state ──")
    for m in snapshot.values["messages"]:
        print(f"  [{m.type}] {str(m.content)}")
    # -demo_get_state中snapshot.values["messages"]
    # 有4条数据
    # config的值：{
    #     'configurable': {
    #         'thread_id': 'conversation-a',
    #         'checkpoint_ns': '',
    #         'checkpoint_id': '1f1fd1ce-6a78-6142-8004-6cbccf071862'
    #     }
    # }
    # next：{}
    # metadata: {'source': 'loop', 'step': 4, 'parents': {}}
    print()


# ── 场景 ④：SqliteSaver 跨进程持久化（两遍运行）────────────────────────────
def demo_sqlite(mode: str) -> None:
    saver = SqliteSaver(sqlite3.connect(DB_PATH, check_same_thread=False))
    graph = build_graph(saver)
    config = {"configurable": {"thread_id": "disk"}}
    if mode == "disk-write":
        # TODO 5: 往 thread_id="disk" 写入一条记忆（如"记住暗号：西瓜霜"）
        graph.invoke(
            {"messages": [HumanMessage("记住暗号：西瓜霜")]},
            config=config,
        )
        print("已写入 checkpoint.db，请运行 disk-read 验证跨进程恢复")
    elif mode == "disk-read":
        # TODO 6: 用同一 thread_id 问"暗号是什么"——新进程必须能答上来
        result = graph.invoke(
            {"messages": [HumanMessage("暗号是什么?")]},
            config=config,
        )
        print("── ④ demo_sqlite ──")
        for m in result["messages"]:
            print(f"  [{m.type}] {str(m.content)}")
        print("（读回模式：实现后在这里打印模型的回答）")
    else:
        print(f"未知模式: {mode}（用 disk-write / disk-read）")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "memory"
    if mode == "memory":
        demo_same_thread()
        demo_thread_isolation()
        demo_get_state()
    elif mode == "disk-write":
        demo_sqlite("disk-write")
    elif mode == "disk-read":
        demo_sqlite("disk-read")
    else:
        print(__doc__)
