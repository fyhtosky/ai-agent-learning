"""工具注册器（🔨 由你实现，规格见下）。

这是 agent 工程里最优雅的一段设计：Python 函数 + 类型注解 + docstring，
自动变成模型能理解的 JSON Schema，还能被自动执行。D4 你手写过 schema，
今天让这一切自动化——写完你会真正理解 function calling 协议。

参考：
  - inspect 标准库: https://docs.python.org/zh-cn/3/library/inspect.html
  - JSON Schema 入门: https://json-schema.org/understanding-json-schema
"""

import inspect
import json
import types
from collections.abc import Callable
from dataclasses import dataclass
from inspect import Parameter
from typing import Union, get_args, get_origin

TYPE_MAP = {str: "string", int: "integer", float: "number", bool: "boolean"}


# 根据注解解析为schema 数据结构
def python_type_to_schema(annotation):
    # ── 0. Union 处理（必须放最前面，优先于一切）──────────
    origin = get_origin(annotation)
    if origin is Union or origin is types.UnionType:
        args = get_args(annotation)
        # 过滤掉 NoneType（注意是 type(None)，不是 None 字面量）
        non_none = [a for a in args if a is not type(None)]
        # X | None  → 就当 X 处理（"可选"由"有默认值 → 不进 required"表达）
        if len(non_none) == 1:
            return python_type_to_schema(non_none[0])
        # str | int 这种真联合 → 用 anyOf
        return {"anyOf": [python_type_to_schema(a) for a in non_none]}
    # 基础数据类型
    if annotation in TYPE_MAP:
        return {"type": TYPE_MAP[annotation]}
    # dict
    if annotation is dict:
        return {"type": "object"}
    # list[X]泛型
    if origin is list:
        args = get_args(annotation)
        item_schema = python_type_to_schema(args[0]) if args else {}
        return {"type": "array", "items": item_schema}
    # 裸list
    if annotation is list:
        return {"type": "array"}
    raise TypeError(f"Unsupported type annotation: {annotation}")


@dataclass
class Tool:
    name: str
    description: str
    parameters: (
        dict  # JSON Schema 对象，如 {"type": "object", "properties": {...}, "required": [...]}
    )
    func: Callable


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    @staticmethod
    def _extract_description(fn: Callable, name: str) -> str:
        doc = inspect.getdoc(fn)
        if not doc:
            raise ValueError(f"Tool '{name}' 缺少 docstring")
            # 按空行切段，取第一段
        first_para = doc.split("\n\n")[0].strip()
        # 第一段可能有多行，拼成一句（用空格连接更自然）
        return " ".join(line.strip() for line in first_para.splitlines())

    @staticmethod
    def _build_parameters(fn, name: str) -> dict:
        signature = inspect.signature(fn)
        properties = {}
        required = []
        param: Parameter
        for param in signature.parameters.values():
            if param.annotation is Parameter.empty:
                raise TypeError(f"Tool {name} 的参数 {param.name} 缺少注解")
            properties[param.name] = python_type_to_schema(param.annotation)
            if param.default is Parameter.empty:  # 无默认值 = 必填
                required.append(param.name)
        parameters = {
            "type": "object",
            "properties": properties,
            "required": required,
        }
        return parameters

    def register(self, name: str, description: str, parameters: dict, fn: Callable) -> bool:
        """公开注册入口（W3-D2 为 MCP client 加的）：查重 -> 建 Tool -> 入库。

        与装饰器的分工：装饰器在 import 时从函数签名自动推导三件套；
        这里接收"已翻译好的"三件套（client 从 MCP 的 inputSchema 翻译而来）。
        返回 False = 重名被拒——不抛错，把"本地优先还是远程优先"的策略权交给调用方。
        """
        if name in self._tools:  # 查重：同名工具已在册
            return False  # 拒绝但温和——client 据此跳过并打警告（决策4：本地优先）
        self._tools[name] = Tool(
            name=name, description=description, parameters=parameters, func=fn
        )  # 建 Tool 入库
        return True  # 注册成功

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
        name = fn.__name__
        description = self._extract_description(fn, name)
        parameters = self._build_parameters(fn, name)
        if name in self._tools:
            raise ValueError(f"工具{name}已存在，不允许重复注册")

        self._tools[name] = Tool(name=name, description=description, parameters=parameters, func=fn)
        return fn

    # 🔨 任务 2：to_openai_schemas() -> list[dict]
    #   把所有已注册工具转成 OpenAI tools 参数格式：
    #   [{"type": "function", "function": {"name","description","parameters"}}]
    def to_openai_schemas(self) -> list[dict]:
        """把所有已注册工具转成 OpenAI tools 参数格式。"""
        schemas = []
        for tool in self._tools.values():
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
            )
        return schemas

    # 🔨 任务 3：async def execute(name: str, arguments: str) -> str
    #   统一执行入口。规格：
    #   - name 不存在 → 返回 "ERROR: 未知工具 {name}，可用工具: [列表]"
    #     （回忆 errors.py 第 1 类语义：不抛出，作为反馈回传给模型）
    #   - arguments 是 JSON 字符串：解析失败 → 返回 "ERROR: 参数不是合法 JSON: ..."
    #   - 参数名不对/缺参数（TypeError/KeyError）→ 返回 "ERROR: 参数错误: ..."
    #   - 函数正常执行 → str(result) 返回（dict/list 用 json.dumps 保证可读）
    #   - 函数抛异常 → 捕获 → 返回 "ERROR: 执行失败: {异常信息}"
    #   💭 思考题：所有错误都转成字符串回传，坏处是什么？（提示：模型可能反复重试同一种错）
    async def execute(self, name: str, arguments: str) -> str:
        # 1.查工具
        tool = self._tools.get(name)
        if tool is None:
            available = list(self._tools.keys())
            return f"ERROR:未知工具{name},可用工具：{available}"
        try:
            if arguments:
                arguments = json.loads(arguments)
            else:
                arguments = {}
        except json.JSONDecodeError as err:
            return f"ERROR:参数不合法 JSON:{err.msg}"
        func = tool.func
        try:
            if inspect.iscoroutinefunction(func):
                result = await func(**arguments)
            else:
                result = func(**arguments)
        except TypeError as e:
            return f"ERROR: 参数错误: {e}"
        except KeyError as e:
            return f"ERROR: 参数错误: {e}"
        except Exception as e:  # noqa: BLE001 —— 规格要求：工具的任何异常都转为字符串反馈给模型，让模型自修，不中断循环
            return f"ERROR: 执行失败: {e}"
        # 4. 格式化结果
        if isinstance(result, (dict, list)):
            return json.dumps(result, ensure_ascii=False)
        return str(result)


# 包级单例：minagent/tools/__init__.py 从这里 import registry
registry = ToolRegistry()


if __name__ == "__main__":
    import asyncio

    @registry.tool
    def read_file(path: str, limit: int = 500) -> str:
        """读取指定路径的文件内容，超过 limit 字符时截断。"""
        return f"内容 of {path}"

    @registry.tool
    def search(query: str, tags: list[str] | None = None) -> str:
        """按关键词搜索内容。"""
        return "[]"

    # 1. 打印 schema，人工核对：read_file 的 required 应只含 path；tags 应为 array
    print(json.dumps(registry.to_openai_schemas(), ensure_ascii=False, indent=2))
    # 2. 四个 execute 场景
    print(asyncio.run(registry.execute("read_file", '{"path": "a.md"}')))  # 正常
    print(asyncio.run(registry.execute("read_file", "不是json")))  # JSON 解析失败
    print(asyncio.run(registry.execute("不存在", "{}")))  # 未知工具
    print(asyncio.run(registry.execute("search", '{"query": "x"}')))  # 带默认值参数
