import json
import sys


class JsonRpcError(Exception):
    def __init__(self, code: int, message: str, req_id=None):
        self.code = code
        self.message = message
        self.req_id = req_id
        super().__init__(message)


def write_message(stream, msg: dict):
    """序列化并写出一条响应
    契约：紧凑但行+\\n 结尾+flush(不flush 客户端会一直干等)"""
    try:
        json_str = json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n"
        stream.write(json_str)
        stream.flush()
    except Exception as e:  # noqa: BLE001 —— 协议边界：工具异常不可穷举，必须转成响应而非杀进程
        print(f"failed to send message: {e}", file=sys.stderr)
        # raise JsonRpcError(-32700, f"failed to send message: {e}")


def read_message(stream) -> dict | None:
    """从stdin 读一行并解析
    契约：EOF返回None (主循环据此收场)；"""
    while True:
        line = stream.readline()
        if line == "":
            return None
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            return msg
        except json.decoder.JSONDecodeError as e:
            raise JsonRpcError(-32700, f"failed to decode message: {e}")
