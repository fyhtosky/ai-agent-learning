"""终端 REPL（🔨 由你实现）—— 最终验收就在这里跑。

启动：uv run python -m minagent.cli

实现要求：
1. asyncio.run(main()) 启动
2. 循环：input() 读一行任务 → agent.run(task, on_event=print_event)
3. print_event：按事件类型打印，人能看懂的那种：
     status     → 🤔 {message}
     tool_call  → 🔧 {name}({arguments})
     tool_result→ ↳ {result 的前 120 字符}
     token      → 直接 print(end="")（流式打字效果）
     error      → ❌ {message}
     done       → 换行 + 分隔线
   注意 token 事件不打换行，其他事件要先补换行（自己调试排版）。
4. 输入 exit / quit / Ctrl+C 退出；单轮任务抛 MaxIterationsError 时友好提示而不是崩栈。

验收命令示例（README 里的 TODO 骨架任务）跑通后，把全过程截图/录屏 —— 简历素材。
"""

import asyncio
from minagent.agent import MiniAgent
from minagent.errors import MaxIterationsError
_mid_stream = False   # 模块级：上一个事件是否为 token（流式打字中）
def print_event(event_type: str, data: dict) -> None:
    """按 docstring 的格式把事件翻译成人能看的输出（TODO: 你来填格式化逻辑）"""
    global _mid_stream
    if event_type == "status":
       print(f" 🤔 {data.get('message','') } ")
       _mid_stream = False
       return
    if event_type == "tool_call":
        print(f"🔧 {data.get('name')}({data.get('arguments')}", end="")
        _mid_stream = False
        return
    if event_type == "tool_result":
        print(f"{str(data.get('result', ''))[:120]}")
        _mid_stream = False
        return
    if event_type == "token":
        print(data.get("text", ""), end="", flush=True)  # 流式：不换行 + 立即刷新
        _mid_stream = True
        return  # token 分支到此为止
    if event_type == "error":
        print(f"❌ {data.get('message', '')}")
        _mid_stream = False
        return
    if event_type == "done":
        print(f" ✅ {data.get('message', '')} + -------")
        _mid_stream = False
        return
    if _mid_stream:  # 从流式切出来. → 先补换行
        print()
        _mid_stream = False
    ...
async def main() -> None:
    agent = MiniAgent()
    print("MiniAgent 就绪（exit/quit 退出）")
    while True:
        try:
            task = input("\n你> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not task or task.lower() in ("exit", "quit"):
            break
        try:
            await agent.run(task, on_event=print_event)
        except MaxIterationsError as e:
            print(f"⚠️ {e}")


if __name__ == "__main__":
    asyncio.run(main())
