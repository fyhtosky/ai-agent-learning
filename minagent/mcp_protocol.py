"""MCP 共享协议层（W3-D2 从 server 抽取）—— server 和 client 共用的"帧"收发代码。

为什么只有一份：协议是对称中立的，帧格式对两边必须是同一个意思——这是"标准"的定义。
为什么函数带 stream 参数（依赖注入）：
  - server 调用时传 sys.stdin / sys.stdout（自己的标准流，一辈子只有一对）
  - client 调用时传 proc.stdin / proc.stdout（子进程的两根管道，方向和 server 相反）
"""

import json  # 只干一件事：JSON 字符串 <-> dict 的互转（消息的编码/解码）
import sys  # 只为在 except 分支里把日志写到 stderr——调试信息严禁进 stdout（那是协议流）


class JsonRpcError(Exception):
    """JSON-RPC 协议级错误的统一异常类型。

    全项目只能有这一份定义（同名类 != 同一个类，两份定义会让 except 接不住）。
    """

    def __init__(self, code: int, message: str, req_id=None):
        self.code = (
            code  # JSON-RPC 标准错误码：-32700 解析失败 / -32601 方法不存在 / -32602 参数无效...
        )
        self.message = message  # 人能读懂的一句话描述
        self.req_id = req_id  # 出错请求的 id；解析失败拿不到 id 时为 None（应答里 id 写成 null）
        super().__init__(message)  # 把 message 交给父类：traceback 里显示人话而不是对象地址


def write_message(stream, msg: dict):
    """把一条 dict 编码成"一行 JSON"写进流——全项目唯一的出帧方式。

    契约：紧凑单行 + \\n 结尾 + flush（不 flush 对端会一直干等缓冲区）。
    """
    try:
        # json.dumps 三件套：
        #   ensure_ascii=False        -> 中文原样输出（默认会把中文转成 \\uXXXX，人没法读）
        #   separators=(",", ":")     -> 去掉默认的 ", " / ": " 空格，输出最紧凑形态
        # + "\\n"                    -> 补帧边界：一行 = 一条消息，接收方靠 readline 按 \\n 切
        # ⚠️ 永远不要加 indent=2：indent 会插入真实换行，把一条消息劈成多行，协议当场碎裂
        json_str = json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n"
        stream.write(json_str)  # 字符串写进流（server 场景=stdout；client 场景=子进程的 stdin）
        stream.flush()  # 立即冲刷缓冲区：流是块缓冲的，不 flush 数据躺在内存里，对端一直收不到
    except Exception as e:  # noqa: BLE001 —— 协议边界：写失败转日志不杀进程
        print(f"failed to send message: {e}", file=sys.stderr)  # 日志走 stderr，别污染协议流
        # raise JsonRpcError(-32700, f"failed to send message: {e}")
        # ↑ 备选策略：改为抛错。语义存疑（-32700 是"解析错误"，写失败用它算说方言），保留旧语义=记日志继续


def read_message(stream) -> dict | None:
    """从流里读一条消息（readline 按 \\n 切帧）并解码成 dict。

    契约：EOF（对端关闭/读到底）返回 None；空行跳过；坏 JSON 抛 JsonRpcError(-32700)。
    """
    while True:
        line = stream.readline()  # 读一行（含行尾 \\n）；流已关闭/读到底时返回空字符串 ""
        if line == "":
            return None  # EOF：对端不再有数据。server 主循环借此干净收场；client 借此发现"对端已死"
        line = line.strip()  # 去掉行尾 \\n 和首尾空白（多余的空白不属于消息内容）
        if not line:
            continue  # 空行不是消息（比如传输中夹带的连续换行），跳过继续读下一行
        try:
            msg = json.loads(line)  # 一行 JSON 文本 -> dict（消息解码）
            return msg  # 成功拿到一条完整消息，交还调用方去分发
        except json.decoder.JSONDecodeError as e:
            # 这行不是合法 JSON = 协议级错误（保留码 -32700 Parse error：消息根本没法解析）
            raise JsonRpcError(-32700, f"failed to decode message: {e}")
