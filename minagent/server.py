"""FastAPI 服务（🔨 由你实现）：把 MiniAgent 暴露为 SSE 接口 + 静态聊天页。

接口契约（前端 static/index.html 已按此实现，不要改契约）：

    POST /api/chat   body: {"message": "..."}
    响应 text/event-stream，事件（注意每个事件以空行结尾）：

        event: status\ndata: {"message": "..."}\n\n
        event: token\ndata: {"text": "..."}\n\n
        event: tool_call\ndata: {"name": "...", "arguments": {...}}\n\n
        event: tool_result\ndata: {"name": "...", "result": "..."}\n\n
        event: error\ndata: {"message": "..."}\n\n
        event: done\ndata: {}\n\n

    GET /api/health → {"status": "ok"}

实现思路（提示，不是答案）：
  - agent 的 run() 是 async 的，on_event 回调发生在"另一条执行线"上；
    SSE generator 需要按事件顺序消费它们 —— 经典解法是 asyncio.Queue：
        1. 创建 queue
        2. 定义 on_event = lambda t, d: queue.put_nowait((t, d))
        3. asyncio.create_task(agent.run(message, on_event=on_event))
        4. generator 里循环 await queue.get()，把 (t, d) 格式化成 SSE 文本 yield 出去
        5. agent 结束时它会发出 "done"，generator 收到后 yield 完最后一帧就 return
  - D1 你练过 StreamingResponse 和 SSE 格式，这里是它们的实战。
  - 错误处理：agent.run 抛异常时，task 里 try/except → 往 queue 放 ("error", {...})
    和 ("done", {})，保证前端一定能收到结束帧（否则 UI 永远转圈）。

启动：uv run uvicorn minagent.server:app --reload
"""


from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

app = FastAPI(title="MiniAgent")

# ✅ 已完成：请求模型（契约的一部分）
class ChatRequest(BaseModel):
    message: str


# ✅ 已完成：健康检查
@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


# 🔨 任务：实现 POST /api/chat（按 docstring 的思路）
@app.post("/api/chat")
async def chat(req: ChatRequest) -> StreamingResponse:
    raise NotImplementedError("任务：SSE 流式接口")


# ✅ 已完成：托管聊天页（放在最后注册，避免抢走 /api 路由）
app.mount("/", StaticFiles(directory="minagent/static", html=True), name="static")
