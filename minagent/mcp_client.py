"""MCP Client（W3-D2）：拉起 server 子进程，动态发现工具并注册进 registry。

角色类比：Dubbo 的 Consumer——tools/list 是服务发现，tools/call 是 RPC 调用，
注册进 registry 的闭包就是 consumer stub。对 agent 完全透明。
"""

from __future__ import annotations  # 允许类型注解引用"稍后才定义/导入"的类型（Popen | None 写法）

import contextlib  # 提供 suppress：故意忽略异常的标准库成语（收尸时关管道用，替代裸 except-pass）
import subprocess  # Popen：拉起子进程并接管它的标准流（类比 Java ProcessBuilder / Node spawn）
import sys  # sys.executable=当前解释器路径；sys.stderr=日志出口；sys.argv=命令行参数

# 帧层从共享协议模块导入——协议是对称的，收发代码全项目只有一份（今天抽取的成果）
from minagent.mcp_protocol import JsonRpcError, read_message, write_message
from minagent.tools.registry import registry  # agent 的工具花名册（全局单例）：远程工具要登记到这里


class MCPClient:
    # 本客户端讲哪个版本的 MCP 协议（必须与我们的 server 实现一致）
    PROTOCOL_VERSION = "2024-11-05"

    def __init__(self, server_cmd: list[str]):
        """契约：只存命令和字段初始化（proc=None, next_id=1），不启动任何进程。"""
        self.server_cmd = server_cmd  # 记住"怎么启动 server"（connect 时才真正执行）
        self.proc: subprocess.Popen | None = None  # 子进程句柄；connect 之前不存在（None=未连接）
        self.next_id = 1  # JSON-RPC 请求 id 计数器：每条请求唯一递增，应答靠它和请求配对
        self.protocol_version: str | None = (
            None  # 握手成功后记录 server 认可的版本（None=还没握手）
        )

    def _next_id(self) -> int:
        """取当前 id 并自增——"先取再加"，保证每条请求拿到唯一递增编号。"""
        i = self.next_id  # 先取出当前值（这一条请求用）
        self.next_id += 1  # 计数器 +1（留给下一条请求）
        return i  # 返回本条请求的编号

    def _send_msg(self, msg: dict) -> None:
        """说话：把一条请求写进子进程的 stdin（它的 stdin = 我的嘴）。"""
        if self.proc is None:
            raise RuntimeError("尚未 connect()，管道不存在")  # 没连接就发话 = 使用错误，早炸早知道
        write_message(self.proc.stdin, msg)  # 帧层编码 + 写入 + flush；stdin 是"子进程的输入"

    def read_msg(self) -> dict:
        """听话：从子进程的 stdout 读一条应答（它的 stdout = 我的耳）。"""
        if self.proc is None:
            raise RuntimeError("尚未 connect()，管道不存在")  # 同上：未连接先报人话错误
        msg = read_message(self.proc.stdout)  # 帧层按行读 + 解码；对端死了会返回 None
        if msg is None:
            # EOF = 子进程已经退出（死因去 stderr 找——stderr 是继承的，死亡报告直达终端）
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
        # ① 拉起子进程。stdin/stdout 接成管道（协议通道）；text=True 管道按文本读写（协议层全是 str）
        #    stderr 不传 = 继承父进程：既躲开"PIPE 不读 → 缓冲写满 → 卡死"的经典坑，
        #    又让子进程的崩溃堆栈直接出现在终端（EOF 双尸案里靠它看到 server 的死因）
        self.proc = subprocess.Popen(
            self.server_cmd,
            stdin=subprocess.PIPE,  # 接管子进程的标准输入（我写它读）
            stdout=subprocess.PIPE,  # 接管子进程的标准输出（它写我读）
            text=True,  # 管道按"文本"模式工作（读写 str 而不是 bytes，和协议层对齐）
        )
        req_id = self._next_id()  # 给握手请求编号（第 1 号）
        self._send_msg(
            {
                "jsonrpc": "2.0",  # 信封字段：协议版本戳
                "id": req_id,  # 配对凭证——应答必须原样带回
                "method": "initialize",  # 方法名：握手
                "params": {
                    "protocolVersion": self.PROTOCOL_VERSION,  # 我支持的最高版本（协商的起点）
                    "capabilities": {},  # 客户端家底：本 client 无附加能力声明（工具型 server 也不看它）
                    "clientInfo": {
                        "name": "minagent-client",
                        "version": "1.0.0",
                    },  # 我的身份，供 server 日志/展示
                },
            }
        )
        resp = self.read_msg()  # 阻塞等握手应答（此时管道里应该正好是它——串行协议的保证）
        resp_json = resp.get("result")  # 取出 result（成功应答的业务载荷）
        if not resp_json or not resp_json.get("protocolVersion"):
            # 没拿到 result、或 server 没报版本 → 握手不合格，主动方有权直接判负
            raise JsonRpcError(-32663, "protocolVersion is none or result no response")
        self.protocol_version = resp_json.get(
            "protocolVersion"
        )  # 记下 server 认可的版本，供后续核对
        self._send_msg({"jsonrpc": "2.0", "method": "notifications/initialized"})
        # ③ 告诉 server"我准备好了"。无 id 的通知 = server 不应答 → 写完不读（读了会读到下一条消息的头）

    def list_tools(self) -> list[dict]:
        """写 tools/list（id 自增）→ 读应答 → 核对 id → 返回 result.tools。"""
        req_id = self._next_id()  # 服务发现请求的编号
        self._send_msg(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/list",  # 方法名：列出 server 的全部工具
            }
        )
        resp = self.read_msg()  # 等应答
        resp_id = resp.get("id")  # ① 核对配对：应答的 id 必须等于我发出去的
        if not resp_id or resp_id != req_id:
            raise JsonRpcError(
                -32663, "id is none or result no response"
            )  # 不配对 = 串线/丢包，判负
        if not resp or not resp.get("result"):  # ② 核对载荷：必须带 result
            raise JsonRpcError(-32663, "tools/list is none or result no response")
        resp_json = resp.get("result")
        if not resp_json:
            raise JsonRpcError(-32663, "tools/list is none or result no response")
        return resp_json.get("tools")  # 返回工具数组（每项含 name/description/inputSchema）

    def call_tool(self, name: str, arguments: dict) -> str:
        """写 tools/call（id 自增）→ 读应答 → 核对 id
        → 返回 result.content[0].text。
        （isError 恒 false 是昨日 known gap，先原样返回 text，D2 笔记记着）
        """
        req_id = self._next_id()  # RPC 调用的编号
        self._send_msg(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",  # 方法名：调用工具
                "params": {"name": name, "arguments": arguments},  # 点名 + 传参
            }
        )
        resp = self.read_msg()  # 等执行结果（注意：此刻整个 client 是阻塞的——串行协议下的简化）
        result = resp.get("result")  # 取业务载荷
        if not result:
            # 没有 result = 协议层 error（如 -32602 工具不存在）——把错误上抛，调用方决定怎么处理
            raise JsonRpcError(-32603, "tools/call 没有返回 result")
        content = result["content"][0][
            "text"
        ]  # dict 只认方括号（Python 与 JS 的分界）：取第一个文本块
        return content

    # ---------- 动态注册 ----------

    def _make_proxy(self, name: str):
        """造一个话务员闭包（consumer stub）。
        契约：async def proxy(**kwargs) → call_tool(name, kwargs) 的结果。
        签名依据：registry.execute 里 `await func(**arguments)`（你读过的源码）。
        TODO: 闭包要捕获 name——想想为什么不能在循环里直接定义而不包一层工厂。
        """

        async def proxy(
            **kwargs,
        ):  # 签名收 **kwargs：registry.execute 会把参数 dict 解包成关键字实参
            return self.call_tool(name, kwargs)  # 转发调用：kwargs 重新装回 dict，发给子进程真执行

        return proxy  # 返回闭包。必须经工厂包一层：闭包捕获的是"变量"不是"值"（晚绑定），
        # 循环里直接定义会让所有闭包共享循环变量、全指向最后一个名字——工厂让 name 锁进当次作用域

    def register_remote_tools(self) -> int:
        """list_tools → 逐个翻译注册：
        - inputSchema → parameters（MCP 平铺 → registry 直接吃这个字段）
        - func = self._make_proxy(name)
        - registry.register(...) 返回 False = 本地已有 → 决策4：跳过 + stderr 警告
        返回成功注册数。
        """
        tools = self.list_tools()  # 第一步：服务发现——拿到 server 的全部工具清单
        registered = 0  # 成功注册计数（重名的不算）
        for tool in tools:
            name = tool.get("name")  # 工具名（registry 的主键）
            description = tool.get("description")  # 给 LLM 看的使用说明，原样搬运
            parameters = tool.get("inputSchema")  # ⚠️ 翻译点：MCP 字段名是 inputSchema，
            # registry 的 Tool.parameters 吃的正好是 JSON Schema 本体——名字不同、内容同源
            proxy = self._make_proxy(name)  # 给这个工具造专属话务员（工厂闭包，锁住 name）
            ok = registry.register(name, description, parameters, proxy)  # 登记进花名册
            # register 返回 False = 本地已有同名（决策4：本地优先，远程让位）
            if not ok:
                print(
                    f"[mcpClient] skip remote tool {name}", file=sys.stderr
                )  # 警告但不报错——是策略不是故障
                continue  # 跳过这个工具，处理下一个
            registered += 1  # 只有真正新注册的才计数（放 if 外面——曾经因缩进放错，计数恒 0）
        return registered

    def close(self) -> None:
        """关 stdin/stdout 管道 → proc.wait() 收尸（防僵尸）。"""
        if self.proc is None:
            return  # 没连接过，无事可做
        with contextlib.suppress(Exception):  # 故意忽略关闭失败：收尸阶段管道可能已坏，无事可做
            self.proc.stdin.close()  # 关"我写它读"的管子 → server 的 readline 读到 EOF → 它自己收场
        with contextlib.suppress(Exception):
            self.proc.stdout.close()  # 关"它写我读"的管子（server 已死就无所谓了）
        try:
            self.proc.wait(timeout=5)  # 等子进程退出，最多等 5 秒（正常情况下 stdin EOF 后它秒退）
        except subprocess.TimeoutExpired:
            self.proc.terminate()  # 5 秒还不走：发 SIGTERM 温和劝退
            try:
                self.proc.wait(timeout=2)  # 再给 2 秒
            except subprocess.TimeoutExpired:
                self.proc.kill()  # 还不走：SIGKILL 强杀（三级收尸：等→劝→杀）
        self.proc = None  # 清空句柄（close 之后对象回到"未连接"状态）

    # ---------- 自测（L2 探针） ----------


def selftest() -> None:
    """连自己项目的 server：connect → register_remote_tools → call_tool("server_time")
    → 全走 stderr 打印（可 indent）。验收点：注册数 = 1（8 个重名跳过 + server_time 新增）。"""
    import minagent.rag
    import minagent.tools.builtin  # noqa: F401 —— 副作用导入（勿删！缺了它本地 registry 是空的）

    print("[selftest] starting MCP client", file=sys.stderr)
    client = MCPClient(
        [sys.executable, "-m", "minagent.mcp_server"]
    )  # 用当前解释器拉起我们的 server
    try:
        client.connect()  # 三步舞：拉进程 + 握手 + 通知
        print(
            f"[selftest] connected, protocol={client.protocol_version}", file=sys.stderr
        )  # 记录协商结果

        n = client.register_remote_tools()  # 服务发现 + 动态注册（8 重名跳过 + server_time 新增）
        print(f"[selftest] registered remote tools: {n}", file=sys.stderr)
        if n != 1:
            print(
                f"[selftest] WARN: expected 1 new tool, got {n}", file=sys.stderr
            )  # 偏离预期就提醒

        result = client.call_tool("server_time", {})  # 端到端：通过代理调用一个 server 独有的工具
        print(f"[selftest] server_time -> {result}", file=sys.stderr)
    finally:
        client.close()  # 无论成败都收尸（finally 保证；不留僵尸子进程）


if __name__ == "__main__":
    if "--selftest" in sys.argv:  # 带参 = 自测模式（L2 探针）
        selftest()
    else:
        print(
            "用法: python -m minagent.mcp_client --selftest", file=sys.stderr
        )  # 裸跑 = 提示用法（MCP 模式下 client 不独立运行）
