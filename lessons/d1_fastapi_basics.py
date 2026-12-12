"""Day 1 练习：FastAPI 基础 + SSE 流式

先跟官方教程（约 2 小时，写得极好）：https://fastapi.tiangolo.com/zh/tutorial/
对照你已会的知识：FastAPI ≈ Spring MVC / Express，Pydantic ≈ Bean Validation / zod

完成任务后运行验证：
    uv run python lessons/d1_fastapi_basics.py
    curl http://127.0.0.1:8000/ping
    curl -X POST http://127.0.0.1:8000/echo -H 'Content-Type: application/json' -d '{"text": "hi", "repeat": 3}'
    curl -N http://127.0.0.1:8000/count          # -N 关闭缓冲，观察 SSE 逐条到达

✅ 验收：三条 curl 全部符合预期，且你能说清 SSE 和普通 JSON 响应的区别。
"""
import asyncio
from datetime import datetime, timezone
from urllib.parse import quote

import httpx
from fastapi import FastAPI, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

app = FastAPI(title="D1 练习")


# ── 任务 1：最简单的 GET ────────────────────────────────────────────────
# TODO: 实现 GET /ping，返回 {"pong": true, "time": "<当前 ISO 时间>"}
# 提示：datetime.now().isoformat()
@app.get("/ping")
async def ping():
    return {"pong": True,"time":datetime.now(timezone.utc).isoformat()}

# ── 任务 2：Pydantic 请求模型（体会自动校验）────────────────────────────
class EchoRequest(BaseModel):
    text: str = Field(min_length=1, description="要重复的文本")
    repeat: int = Field(default=1, ge=1, le=10, description="重复次数")


# TODO: 实现 POST /echo，返回 {"text": "<text 重复 repeat 次>"}
# 验证校验生效：repeat 传 0 或 100，观察 FastAPI 自动返回的 422 错误体长什么样
@app.post("/echo")
async def echo(request: EchoRequest):
    return {"text": request.text * request.repeat}


# ── 任务 3：async + 外部调用（对照 JS 的 async/await，语法几乎一样）──────
# TODO: 实现 GET /weather?city=xxx，用 httpx.AsyncClient 请求
#       https://wttr.in/{city}?format=j1 （公开天气接口，无需 key）
#       返回 JSON：{"city": ..., "temp_c": <当前温度数字>}
# 要求：网络异常时返回 {"city": ..., "error": "..."} 而不是 500
# 提示：async with httpx.AsyncClient() as client: await client.get(url)
WEATHER_URL="https://wttr.in"
@app.get("/weather")
async def weather(city: str=Query(...,min_length=1,description="城市名，如beijing/北京")):
    url = f"{WEATHER_URL}/{quote(city,safe='')}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url,params={"format":"j1"})
            response.raise_for_status()
            data = response.json()
            temp_c  =float(data["current_condition"][0]["temp_C"])
            return {"city":city,"temp_c":int(temp_c) if temp_c.is_integer() else temp_c,}
    except httpx.HTTPStatusError as err:
        return {"city":city,"error":str(err)}
    except httpx.TransportError as err:
        return {"city": city, "error": str(err)}
    except (KeyError,IndexError,ValueError,TypeError) as err:
        return {"city":city,"error":str(err)}



# ── 任务 4：SSE 流式（MiniAgent server.py 的核心技术，务必搞懂）──────────
async def number_stream():
    """每秒产生一个数字，共 5 个。SSE 格式 = 'event: xxx\\ndata: xxx\\n\\n'"""
    for i in range(5):
        # TODO: 按 SSE 格式 yield 数据（注意结尾的空行 \n\n 是事件分隔符，必须有）
        yield f"data:这是数据{i}\n\n"
        await asyncio.sleep(1)


# TODO: 实现 GET /count，用 StreamingResponse 返回 number_stream()，
#       media_type 必须是 "text/event-stream"

@app.get("/count")
async def count():
    return StreamingResponse(number_stream(),media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
