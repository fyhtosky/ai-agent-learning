"""Day 8 练习：LangGraph 入门——先感受框架的标准路径

今天的路线：
    ① ChatOpenAI 接 GLM（本文件，已写好——直接跑）
    ② create_react_agent：框架的现成 Agent（对照 Week 1 手写循环）
    ③ 手写 StateGraph 版（验证通过后迁入 minagent/lg_agent.py）

运行：uv run python lessons/d8_langgraph_intro.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 项目根，必须在 minagent 导入之前

from typing import Annotated, TypedDict

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

load_dotenv()  # 从项目根 .env 读配置

from minagent.config import settings

llm = ChatOpenAI(
    model=os.getenv("LLM_MODEL", "GLM-5.3-Flash"),
    api_key=os.getenv("LLM_API_KEY"),
    base_url=os.getenv("LLM_BASE_URL"),      # ChatOpenAI 兼容任意 OpenAI 协议端点
    temperature=0.3,
)
#项目根路径
PROJECT_ROOT = Path(__file__).resolve().parent.parent

class AgentState(TypedDict):
    """约定返回的数据格式 dict:{{"messages": [...]}} add_messages 按消息 id 去重合并、追加新消息"""
    messages: Annotated[list,add_messages]
# ── ① 基本调用 + 观察消息结构 ──────────────────────────────────────────
def step1_basic_invoke() -> None:
    """第一次 invoke：返回的不再是 dict，而是 AIMessage 对象——观察它的结构"""
    msg = llm.invoke("用一句话介绍 LangGraph")
    print("── ① ChatOpenAI 基本调用 ──")
    print("content:", msg.content)
    # GLM 是推理模型：思考过程在 additional_kwargs.reasoning_content（D2 知识的 LangChain 版）
    reasoning = msg.additional_kwargs.get("reasoning_content")
    print("reasoning（思考前 60 字）:", (reasoning or "(无)")[:60])
    print("response_metadata 的 model:", msg.response_metadata.get("model_name", "?"))
    print()


# ── ② create_react_agent——框架的现成 Agent（对照 Week 1 手写循环）──
# 写完思考（写进笔记）：
#   Week 1 你手写 60 行循环跑通了"现在几点了？"，这里几行就跑通——
#   框架替你做了什么？（提示：工具执行的错误处理/循环保护/消息管理/终止条件）
def step2_create_react_agent() -> None:
    from datetime import datetime

    from langchain_core.tools import tool

    @tool
    def now() -> str:
        """获取当前的日期和时间。"""
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    @tool
    def read_file(path: str) -> str:
        """"读取指定文件的内容"""
        p = Path(path)
        if not p.is_absolute():  # 相对路径 → 锚定到项目根
            p = PROJECT_ROOT / p
        if not p.exists():
            return f"ERROR: 文件不存在: {path}"
        try:
            content = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return "ERROR: 不是纯文本文件（可能是二进制）"

        if len(content) > settings.file_read_limit:
            return content[
                :settings.file_read_limit
            ] + "\n[内容已截断]"  # 截断，防上下文爆炸
        return content  # 截断，防上下文爆炸
    agent = create_agent(llm, tools=[now, read_file])
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "现在几点了？,查看一下README.md 文档"}]},
    )
    print("── ② create_react_agent ──")
    for m in result["messages"]:
        print(f"  [{m.type}] {str(m.content)[:settings.file_read_limit]}")
    print()


# ── ③④ 手写 StateGraph 版 + 对照验收 ─────────────────────────────
# 验证通过后迁入 minagent/lg_agent.py（正式版），本文件保持"实验场"定位。
# 骨架在 kickoff 消息里：AgentState / call_llm / should_continue / 条件边 / ToolNode
def step3_state_graph()->None:
    from datetime import datetime

    from langchain_core.tools import tool
    #tool 注解的作用 把普通函数编程Tool 对象（模型可调用的工具）
    # 自动化处理： 函数名 → 工具名；docstring → description；类型注解 → 参数 schema

    @tool
    def now() -> str:
        """获取当前的日期和时间。"""
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @tool
    def read_file(path: str) -> str:
        """"读取指定文件的内容"""
        p = Path(path)
        if not p.is_absolute():  # 相对路径 → 锚定到项目根
            p = PROJECT_ROOT / p
        if not p.exists():
            return f"ERROR: 文件不存在: {path}"
        try:
            content = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return "ERROR: 不是纯文本文件（可能是二进制）"

        if len(content) > settings.file_read_limit:
            return content[
                :settings.file_read_limit
            ] + "\n[内容已截断]"  # 截断，防上下文爆炸
        return content  # 截断，防上下文爆炸

    # 把工具的schema 绑定给模型-告诉模型 这些工具可调用,返回一个新的LLM 对象包含调用工具的结果
    llm_with_tools = llm.bind_tools([now, read_file])
    def call_llm(state:AgentState):
        response=llm_with_tools.invoke(state["messages"])
        return {"messages": [response]}

    def should_continue(state:AgentState):
        last =state["messages"][-1]
        if getattr(last,"tool_calls",None):
            return "tools"
        return "end"
    #创建图构造器
    builder=StateGraph(AgentState)
    builder.add_node("call_llm", call_llm)
    #ToolNode 作用是 收到带 tool_calls 的消息 → 自动执行对应工具 → 自动生成 ToolMessage 回填
    builder.add_node("tools", ToolNode([now,read_file]))
    builder.add_edge(START,"call_llm")
    builder.add_conditional_edges("call_llm",should_continue,{"tools":"tools","end":END})
    builder.add_edge("tools","call_llm")
    graph=builder.compile()#将收集好的节点编译成可执行图 才可以执行invoke
    #图开始流转：call_llm → 条件拦截 → tools → call_llm → … → END
    result=graph.invoke( {"messages": [{"role": "user", "content": "现在几点了？,查看一下README.md 文档"}]})
    print("── ② step3_state_graph ──")
    for m in result["messages"]:
        print(f"  [{m.type}] {str(m.content)[:settings.file_read_limit]}")
    print()


if __name__ == "__main__":
    step1_basic_invoke()
    # TODO: 完成 step2 后取消注释
    step2_create_react_agent()
    step3_state_graph()
