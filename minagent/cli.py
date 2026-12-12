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


async def main() -> None:
    # 🔨 你来实现
    raise NotImplementedError("CLI REPL")


if __name__ == "__main__":
    asyncio.run(main())
