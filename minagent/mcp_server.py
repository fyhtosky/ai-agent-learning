"""MCP Server（W3-D1）：把 minagent 工具注册表暴露为 MCP 服务。

传输：stdio —— stdin 读一行 JSON、stdout 写一行 JSON。
纪律：消息永远紧凑单行 json.dumps（无 indent）；调试日志走 stderr。
"""

import asyncio  # 每条 tools/call 都可能执行异步工具：用 asyncio.run 一问一答地真跑
import json  # JSON 编解码：应答帧组装、arguments 字符串化
import sys  # sys.stdin/stdout：协议流的入口和出口（server 一辈子只有这一对）
from datetime import datetime, timezone  # server_time 工具的依赖：取当前 UTC 时间

import minagent.rag  # 副作用导入：rag.py 被 import 时把 retrieve_notes 注册进 registry（勿删！）
import minagent.tools.builtin  # noqa: F401 —— 副作用导入：触发 builtin 工具注册（勿删！没有它 registry 出厂即空）
from minagent import mcp_protocol  # 共享协议层（W3-D2 抽取）：帧的收发，server/client 各传自己的流
from minagent.mcp_protocol import JsonRpcError  # 共享异常词汇表：坏 JSON 的 -32700 靠它接住转应答
from minagent.tools.registry import registry  # 工具花名册——server 对外暴露的就是它


@registry.tool  # Week 1 的装饰器：本模块被 import 时把 server_time 登记进 registry——仅 server 进程可见
def server_time() -> datetime:
    """返回当时服务器时间"""  # docstring 必写：装饰器靠它生成 description，缺失直接拒绝注册

    return datetime.now(
        timezone.utc
    ).isoformat()  # UTC 时间 + ISO 8601 格式（跨时区无歧义的字符串）


class MCPServer:
    def __init__(self):
        self.initialized = False

    def _error(self, req: dict, code: int, message: str) -> dict:
        return {
            "jsonrpc": req.get("jsonrpc", "2.0"),
            "id": req.get("id"),
            "error": {"code": code, "message": message},
        }

    def write_message(self, msg: dict):
        """序列化并写出一条响应
        契约：紧凑单行+\\n 结尾+flush(不flush 客户端会一直干等)"""
        # 帧层已抽取到共享协议模块——server 只负责把自己的 stdout 递过去（依赖注入）
        # 对端是 client：它从自己的 proc.stdout 读到的，就是我们写进 sys.stdout 的这一行
        mcp_protocol.write_message(sys.stdout, msg)

    def read_message(self) -> dict | None:
        """从stdin 读一行并解析
        契约：EOF返回None (主循环据此收场)；"""
        # 同上：把 stdin 递给共享帧层；返回 None = 客户端关闭了管道 = 主循环 break 干净收场
        return mcp_protocol.read_message(sys.stdin)

    def handle_tools_list(self, req: dict) -> dict:
        """解析ToolRegistry 注册的tools
        格式：OpenAI 风格 {"type":"function","function":{"name","description","parameters"}} → 拆出内层，
        变成 MCP 的 {"name","description","inputSchema"}"""

        if not self.initialized:
            return self._error(req, -32002, "Server not initialized")
        tools = []
        for tool in registry.to_openai_schemas():
            fn = tool.get("function")
            tools.append(
                {
                    "name": fn.get("name"),
                    "description": fn.get("description"),
                    "inputSchema": fn.get("parameters"),
                }
            )
        return {
            "jsonrpc": req.get("jsonrpc", "2.0"),
            "id": req.get("id"),
            "result": {"tools": tools},
        }

    async def handle_tools_call(self, req: dict) -> dict:
        if not self.initialized:
            return self._error(req, -32002, "Server not initialized")
        params = req.get("params") or {}
        name = params.get("name")
        isError = False
        if not name:
            return self._error(req, -32602, "Parameter name is required")
        tool = registry._tools.get(name)
        if tool is None:
            return self._error(req, -32602, "Tool not found")
        arguments = params.get("arguments")
        if arguments is None:
            arguments_str = "{}"
        elif isinstance(arguments, str):
            arguments_str = arguments
        else:
            arguments_str = json.dumps(arguments, ensure_ascii=False)
        try:
            tool_result = await registry.execute(name, arguments_str)
        except Exception as e:  # noqa: BLE001 —— 协议边界：工具异常不可穷举，必须转成响应而非杀进程
            tool_result = f"failed to execute tool: {e}"
            isError = True
        return {
            "jsonrpc": req.get("jsonrpc", "2.0"),
            "id": req.get("id"),
            "result": {
                "content": [{"type": "text", "text": tool_result}],
                "isError": isError,
            },
        }

    def handle_initialize(self, req: dict) -> dict:
        """握手应答
        契约：jsonrpc/id 原样回显；"""
        params = req.get("params") or {}
        client_protocol = params.get("protocolVersion")
        self.initialized = True
        return {
            "jsonrpc": req.get("jsonrpc", "2.0"),
            "id": req.get("id"),
            "result": {
                "protocolVersion": client_protocol or "2024-11-05",
                "capabilities": {
                    "tools": {},
                },
                "serverInfo": {
                    "name": "minagent",
                    "version": "1.0.0",
                },
            },
        }


def main() -> None:
    """消息循环：读 → 按 method 分发 → 写响应 → EOF 退出。"""
    # 强制 stdin/stdout 使用 UTF-8，避免平台默认编码把中文搞乱
    server = MCPServer()
    while True:
        try:
            msg = server.read_message()
        except JsonRpcError as e:
            server.write_message(
                {
                    "jsonrpc": "2.0",
                    "id": e.req_id,  # 解析失败时拿不到 id → 回 null
                    "error": {"code": e.code, "message": e.message},
                }
            )
            continue
        if msg is None:
            break
        method = msg.get("method")
        if "id" not in msg:
            continue
        message_id = msg["id"]
        if method == "initialize":
            server.write_message(server.handle_initialize(msg))
        elif method == "tools/list":
            server.write_message(server.handle_tools_list(msg))
        elif method == "tools/call":
            server.write_message(asyncio.run(server.handle_tools_call(msg)))
        else:
            server.write_message(
                {
                    "jsonrpc": "2.0",
                    "id": message_id,
                    "error": {
                        "code": -32601,
                        "message": f"Method not found: {method}",
                    },
                }
            )


def selftest() -> None:
    """不走 stdio，直接喂假消息验证处理逻辑。输出全走 stderr（可随意 indent）。"""
    server = MCPServer()
    fake = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2024-11-05"},
    }
    resp = server.handle_initialize(fake)
    print(json.dumps(resp, indent=2), file=sys.stderr)  # 非协议流，indent 随便用


if __name__ == "__main__":
    # selftest()
    main()
