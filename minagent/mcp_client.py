from __future__ import annotations

import contextlib
import subprocess
import sys

from minagent.mcp_protocol import JsonRpcError, read_message, write_message
from minagent.tools.registry import registry


class MCPClient:
    PROTOCOL_VERSION = "2024-11-05"

    def __init__(self, server_cmd: list[str]):
        """契约：只存命令和字段初始化（proc=None, next_id=1），不启动任何进程。"""
        self.server_cmd = server_cmd
        self.proc: subprocess.Popen | None = None
        self.next_id = 1
        self.protocol_version: str | None = None

    def _next_id(self) -> int:
        i = self.next_id
        self.next_id += 1
        return i

    def _send_msg(self, msg: dict) -> None:
        if self.proc is None:
            raise RuntimeError("尚未 connect()，管道不存在")
        write_message(self.proc.stdin, msg)

    def read_msg(self) -> dict:
        if self.proc is None:
            raise RuntimeError("尚未 connect()，管道不存在")
        msg = read_message(self.proc.stdout)
        if msg is None:
            raise RuntimeError("server 已退出且无应答——去 stderr 找它的死亡报告")
        return msg

    # ---------- 协议三动作 ----------

    def connect(self) -> None:
        """三步舞：
        ① Popen(server_cmd, stdin=PIPE, stdout=PIPE, text=True)
           —— 决策1：stderr 不传参 = 继承父进程，子进程日志直打终端
        ② 写 initialize（id 自增）→ 读应答
           —— 决策2：核对 id 配对 + protocolVersion 非空，不合格就 raise
        ③ 写 notifications/initialized —— 无 id 的通知，写完不读
        """
        self.proc = subprocess.Popen(
            self.server_cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        req_id = self._next_id()
        self._send_msg(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "initialize",
                "params": {
                    "protocolVersion": self.PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "minagent-client", "version": "1.0.0"},
                },
            }
        )
        resp = self.read_msg()
        resp_json = resp.get("result")
        if not resp_json or not resp_json.get("protocolVersion"):
            raise JsonRpcError(-32663, "protocolVersion is none or result no response")
        self.protocol_version = resp_json.get("protocolVersion")
        self._send_msg({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def list_tools(self) -> list[dict]:
        """写 tools/list（id 自增）→ 读应答 → 核对 id → 返回 result.tools。"""
        req_id = self._next_id()
        self._send_msg(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/list",
            }
        )
        resp = self.read_msg()
        resp_id = resp.get("id")
        if not resp_id or resp_id != req_id:
            raise JsonRpcError(-32663, "id is none or result no response")
        if not resp or not resp.get("result"):
            raise JsonRpcError(-32663, "tools/list is none or result no response")
        resp_json = resp.get("result")
        if not resp_json:
            raise JsonRpcError(-32663, "tools/list is none or result no response")
        return resp_json.get("tools")

    def call_tool(self, name: str, arguments: dict) -> str:
        """写 tools/call（id 自增）→ 读应答 → 核对 id
        → 返回 result.content[0].text。
        （isError 恒 false 是昨日 known gap，先原样返回 text，D2 笔记记着）
        """
        req_id = self._next_id()
        self._send_msg(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        )
        resp = self.read_msg()
        result = resp.get("result")
        if not result:
            raise JsonRpcError(-32603, "tools/call 没有返回 result")
        content = result["content"][0]["text"]  # 全程方括号
        return content

    # ---------- 动态注册 ----------

    def _make_proxy(self, name: str):
        """造一个话务员闭包（consumer stub）。
        契约：async def proxy(**kwargs) → call_tool(name, kwargs) 的结果。
        签名依据：registry.execute 里 `await func(**arguments)`（你读过的源码）。
        TODO: 闭包要捕获 name——想想为什么不能在循环里直接定义而不包一层工厂。
        """

        async def proxy(**kwargs):
            return self.call_tool(name, kwargs)

        return proxy

    def register_remote_tools(self) -> int:
        """list_tools → 逐个翻译注册：
        - inputSchema → parameters（MCP 平铺 → registry 直接吃这个字段）
        - func = self._make_proxy(name)
        - registry.register(...) 返回 False = 本地已有 → 决策4：跳过 + stderr 警告
        返回成功注册数。
        """
        tools = self.list_tools()
        registered = 0
        for tool in tools:
            name = tool.get("name")
            description = tool.get("description")
            parameters = tool.get("inputSchema")
            proxy = self._make_proxy(name)
            ok = registry.register(name, description, parameters, proxy)
            if not ok:
                print(f"[mcpClient] skip remote tool {name}", file=sys.stderr)
                continue
            registered += 1

        return registered

    def close(self) -> None:
        """关 stdin/stdout 管道 → proc.wait() 收尸（防僵尸）。"""
        if self.proc is None:
            return
        with contextlib.suppress(Exception):
            self.proc.stdin.close()
        with contextlib.suppress(Exception):
            self.proc.stdout.close()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    # ---------- 自测（L2 探针） ----------


def selftest() -> None:
    """连自己项目的 server：connect → register_remote_tools → call_tool("server_time")
    → 全走 stderr 打印（可 indent）。验收点：注册数 = 1（8 个重名跳过 + server_time 新增）。"""
    import minagent.rag
    import minagent.tools.builtin  # noqa: F401 —— 模拟 agent 环境（勿删）

    print("[selftest] starting MCP client", file=sys.stderr)
    client = MCPClient([sys.executable, "-m", "minagent.mcp_server"])
    try:
        client.connect()
        print(f"[selftest] connected, protocol={client.protocol_version}", file=sys.stderr)

        n = client.register_remote_tools()
        print(f"[selftest] registered remote tools: {n}", file=sys.stderr)
        if n != 1:
            print(f"[selftest] WARN: expected 1 new tool, got {n}", file=sys.stderr)

        result = client.call_tool("server_time", {})
        print(f"[selftest] server_time -> {result}", file=sys.stderr)
    finally:
        client.close()
    print("[selftest] done", file=sys.stderr)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        print("用法: python -m minagent.mcp_client --selftest", file=sys.stderr)
