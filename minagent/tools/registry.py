"""工具注册器（🔨 由你实现，规格见下）。

这是 agent 工程里最优雅的一段设计：Python 函数 + 类型注解 + docstring，
自动变成模型能理解的 JSON Schema，还能被自动执行。D4 你手写过 schema，
今天让这一切自动化——写完你会真正理解 function calling 协议。

参考：
  - inspect 标准库: https://docs.python.org/zh-cn/3/library/inspect.html
  - JSON Schema 入门: https://json-schema.org/understanding-json-schema
"""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict            # JSON Schema 对象，如 {"type": "object", "properties": {...}, "required": [...]}
    func: Callable


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    # 🔨 任务 1：tool 装饰器
    #   @registry.tool 装饰一个普通函数，自动：
    #   - 取函数名作为 name
    #   - 取 docstring 第一段作为 description（没有 docstring 就抛错——逼自己写文档）
    #   - 从签名 + 类型注解生成 parameters JSON Schema：
    #       str→"string"  int→"integer"  float→"number"  bool→"boolean"
    #       list[X]→{"type":"array","items":...}  dict→"object"
    #       带默认值的参数不进 required；没有注解的参数抛错（逼自己写类型注解）
    #   - 存入 self._tools 并原样返回函数（装饰器不能破坏原函数）
    #   提示：inspect.signature(fn).parameters 每个 p 有 .name/.annotation/.default

    def tool(self, fn: Callable) -> Callable:
        raise NotImplementedError("任务 1：实现 tool 装饰器")

    # 🔨 任务 2：to_openai_schemas() -> list[dict]
    #   把所有已注册工具转成 OpenAI tools 参数格式：
    #   [{"type": "function", "function": {"name","description","parameters"}}]

    # 🔨 任务 3：async def execute(name: str, arguments: str) -> str
    #   统一执行入口。规格：
    #   - name 不存在 → 返回 "ERROR: 未知工具 {name}，可用工具: [列表]"
    #     （回忆 errors.py 第 1 类语义：不抛出，作为反馈回传给模型）
    #   - arguments 是 JSON 字符串：解析失败 → 返回 "ERROR: 参数不是合法 JSON: ..."
    #   - 参数名不对/缺参数（TypeError/KeyError）→ 返回 "ERROR: 参数错误: ..."
    #   - 函数正常执行 → str(result) 返回（dict/list 用 json.dumps 保证可读）
    #   - 函数抛异常 → 捕获 → 返回 "ERROR: 执行失败: {异常信息}"
    #   💭 思考题：所有错误都转成字符串回传，坏处是什么？（提示：模型可能反复重试同一种错）
