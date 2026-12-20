"""FastAPI 服务（✅ 参考实现）：把 MiniAgent 暴露为 SSE 接口 + 静态聊天页。

接口契约（前端 static/index.html 按此实现，不要改契约）：

    POST /api/chat   body: {"message": "..."}
    响应 text/event-stream，事件（每个事件以空行结尾）：

        event: status\ndata: {"message": "..."}\n\n
        event: token\ndata: {"text": "..."}\n\n
        event: tool_call\ndata: {"name": "...", "arguments": {...}}\n\n
        event: tool_result\ndata: {"name": "...", "result": "..."}\n\n
        event: error\ndata: {"message": "..."}\n\n
        event: done\ndata: {}\n\n

    GET /api/health → {"status": "ok"}

核心机制（asyncio.Queue 桥接）：
  agent.run() 在独立 task 里跑，事件通过 on_event 回调【推】进 queue；
  SSE 生成器从 queue 里【拉】事件，格式化成 SSE 帧 yield 给浏览器。
  推/拉两侧天然解耦：agent 只管发事件，不管谁在听。

错误处理：run_agent 里 try/except → 任何异常都转成 error + done 两个事件，
  保证前端一定能收到结束帧（否则 UI 永远转圈）。

已知限制（思考题，写进笔记）：
  - 全局单例 agent 的 messages 跨请求共享 → 并发请求会互相串话。
    单用户演示没问题；生产要改为每会话一个 agent（session 管理是 W2 话题）。

启动：uv run uvicorn minagent.server:app --reload
"""
import asyncio
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from minagent.agent import MiniAgent
from minagent.errors import MaxIterationsError

app = FastAPI(title="MiniAgent")

# 全局单例 agent：messages 跨请求保留 = 浏览器里多轮对话
agent = MiniAgent()

# ✅ D4 的 CWD 锚定模式在这里复用：静态目录锚定到文件位置，
# 从任何目录启动 uvicorn 都能找到聊天页（否则浏览器 404）
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


class ChatRequest(BaseModel):
    message: str


def _sse(event: str, data: dict) -> str:
    """把 (事件名, 数据) 格式化成一帧 SSE 文本。

    帧格式三要素：event 行 + data 行 + 空行（空行是事件分隔符，缺了前端收不到）。
    json.dumps 负责把 dict 变成 data 行要求的 JSON 字符串。
    """
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/api/chat")
async def chat(req: ChatRequest) -> StreamingResponse:
    queue: asyncio.Queue = asyncio.Queue()

    def on_event(event_type: str, data: dict) -> None:
        # agent 侧的推：事件发生时同步入队。
        # put_nowait（不等待）——这里生产者和消费者在同一个事件循环里，
        # put 进去的元素会由 event_stream 协程异步取走，不会真的堆积。
        queue.put_nowait((event_type, data))

    async def run_agent() -> None:
        """agent 跑在独立 task 里；任何异常都转成 error + done 两个事件。"""
        try:
            await agent.run(req.message, on_event=on_event)
        except MaxIterationsError as e:
            queue.put_nowait(("error", {"message": f"达到最大轮数：{e}"}))
            queue.put_nowait(("done", {}))
        except Exception as e:  # noqa: BLE001 —— 兜底一切：前端必须收到结束帧
            queue.put_nowait(("error", {"message": f"{type(e).__name__}: {e}"}))
            queue.put_nowait(("done", {}))

    # agent 作为独立 task 启动（不等它跑完——HTTP 响应要立刻开始流式输出）
    task = asyncio.create_task(run_agent())

    async def event_stream():
        """SSE 生成器：从 queue 拉事件 → 格式化 → yield 给浏览器。done 事件 = 流结束。"""
        try:
            while True:
                event_type, data = await queue.get()    # 阻塞等下一个事件（agent 推进来才醒）
                yield _sse(event_type, data)
                if event_type == "done":
                    break                               # 收到结束帧 → 流结束
        finally:
            # 浏览器中途关页面 / 断开时，生成器被强制关闭（GeneratorExit）
            # → 取消还在跑的 agent task，防止"没人听还在干活"的资源泄漏
            task.cancel()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        # no-cache：禁缓存；X-Accel-Buffering=no：告诉 nginx 别缓冲（D1 笔记里的"假流式"坑）
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ✅ 静态页挂在最后：/api/* 路由优先匹配，其余路径落到聊天页
# 前端构建产物托管（生产形态）：npm run build 后由 FastAPI 直接服务
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="static")
else:
    print("⚠️ 前端尚未构建：cd frontend && npm install && npm run build"
          "（开发期也可用 npm run dev，Vite 会把 /api 代理到本服务）")
