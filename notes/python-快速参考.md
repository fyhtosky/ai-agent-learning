# Python 快速参考手册（Java/JS 开发者定制版）

> 用法：代码里遇到看不懂的写法 → 按第 19 节索引查对应章节。
> 所有对照都基于你的背景：Java/Android + JavaScript/TS。
> ⭐ = 本周实际踩过或用过的写法。

---

## 0. 心智模型速查（先建立整体映射）

| Java/JS | Python | 备注 |
|---|---|---|
| Maven/Gradle | **uv / pip** | `uv sync` ≈ `mvn install` |
| Tomcat/Netty | **uvicorn** (ASGI 服务器) | 跑 FastAPI 应用 |
| `@GetMapping("/x")` | `@app.get("/x")` | 装饰器 ≈ 注解，但**立即执行** |
| `this` | **`self`**（必须显式写） | 每个方法第一个参数 |
| `null` | **`None`** | 判断用 `is None` |
| `ArrayList` | **`list`** | `[]` |
| `HashMap` | **`dict`** | `{}`，**点访问不存在！** |
| `interface` | Protocol / ABC / TypedDict | 视场景 |
| `String.format` | **f-string** `f"{x}"` | |
| `stream().map().collect()` | **推导式** `[f(x) for x in xs]` | |
| Lombok + Jackson | **Pydantic / dataclass** | 校验+序列化合体 |
| `Optional<T>` | `X \| None` | |
| `try-with-resources` | **`with ... as ...`** | 自动关闭 |
| `main(String[] args)` | `if __name__ == "__main__":` | sys.argv[1] = args[0] |

三大心智差异：
1. **缩进就是代码块**（没有 `{}`）——缩进错 = 逻辑错
2. **动态强类型**（类型不用声明，但类型不对照样炸——"强"在这里）
3. **一切皆对象**，连函数、类、模块都是

---

## 1. 变量与基础

```python
x = 1                        # 无需声明类型
x = "hello"                  # 可以随时换类型（但别这么写）

# None 判断（⭐ 不要用 == None）
if x is None: ...
if x is not None: ...

# 真值判断（空串/0/空list/空dict/None 都为 False）
if not x: ...                # x 是 ""、[]、{}、0、None 时成立

# 三元表达式（JS: cond ? a : b）
y = a if cond else b

# 多重赋值 / 交换
a, b = 1, 2
a, b = b, a
```

---

## 2. 数据结构四件套 ⭐

| 类型 | 字面量 | 可变 | 有序 | 典型用途 |
|---|---|---|---|---|
| `list` | `[1, 2]` | ✅ | ✅ | 有序集合，可追加 |
| `dict` | `{"k": 1}` | ✅ | ✅(3.7+) | 键值映射（**无点访问！**） |
| `tuple` | `(1, 2)` | ❌ | ✅ | 不可变、成对数据、多返回值 |
| `set` | `{1, 2}` | ✅ | ❌ | 去重、成员判断 |

```python
# ── list ──
xs = [1, 2, 3]
xs.append(4)                 # 尾部加
xs.pop(0)                    # 弹出头部（最旧）
xs[0]; xs[-1]                # 首个 / 最后一个
xs[1:3]                      # 切片：下标 1 到 2（含头不含尾）
xs + [5]                     # 拼接（新列表）
len(xs)

# ── dict（⭐ 不支持点访问！）──
d = {"name": "a", "age": 1}
d["name"]                    # ✅ 不存在会 KeyError
d.get("name", "默认值")      # ✅ 推荐：不存在返回默认值
d.get("email")               # → None
d["email"] = "x@x.com"       # 新增/覆盖
d.keys(); d.values(); d.items()   # items() → [(键, 值), ...]
"name" in d                  # 成员判断

# ── tuple（不可变，成对数据用元组！）──
t = (True, "文件名")         # ⭐ D6 踩过：{True,"名"} 是 set，(True,"名") 才是元组
is_dir, name = t             # 解包
x[0], x[1]                   # 可索引

# ── set（去重/集合运算）──
s = {1, 2, 2}                # → {1, 2}
s.add(3); 1 in s
a & b; a | b; a - b          # 交/并/差

# ── 排序 ──
xs.sort(key=lambda x: (not x[0], x[1].lower()))   # 原地排序；key 决定排序依据
sorted(xs, reverse=True)     # 返回新列表
```

---

## 3. 字符串与 f-string ⭐

```python
name, n = "GLM", 3.14159

f"模型是 {name}，价格 {n:.2f} 元"      # 格式化（.2f = 两位小数）
f"{n:>10}"                             # 右对齐占 10 宽
f"{n:.1f}s"                            # 1 位小数 + s 后缀（D10 退避日志）

"""多行
字符串"""                               # 三引号（docstring 也是它）

"\n"                                    # 转义换行符（1 个字符）
"\\n"                                   # 字面量反斜杠+n（2 个字符）⭐ D1 假换行坑

s.strip()                              # 去两端空白
s.split("\n\n")                        # 切分成列表（SSE 拆帧用）
"\n".join(lines)                       # 列表拼成字符串（D6 list_dir）
s.startswith("event:")                 # 前缀判断（SSE 解析用）
"key" in s                             # 子串判断
s[:100]                                # 切片 = 前 100 字符（截断）
s.replace("a", "b")
s.lower()
```

---

## 4. 函数

```python
def add(a: int, b: int = 2) -> int:    # 类型注解（可写可不写，本项目要求写）
    return a + b

add(1, 2)                    # 位置传参
add(b=5, a=1)                # 关键字传参（顺序无关）

# 默认参数（⭐ 巨坑：默认值不要用可变对象！）
def bad(items=[]):           # ❌ 默认列表所有调用共享！
def good(items=None):        # ✅ 惯例：None 占位
    items = items or []

# 多返回值（其实是返回元组，接收时解包）
def minmax(xs): return min(xs), max(xs)
lo, hi = minmax([3, 1, 2])

# lambda（短小匿名函数，只写表达式）
key=lambda x: (not x[0], x[1].lower())     # D6 list_dir 的双键排序
on_token=lambda t: emit("token", {"text": t})   # D8 事件桥接

# *args / **kwargs（可变参数；包装/转发函数时用）
def wrapper(*args, **kwargs):
    return real_fn(*args, **kwargs)          # 原样转发
```

---

## 5. 类型注解系统 ⭐（LangGraph/Pydantic 的地基）

```python
# 基础注解（运行时不强制，但框架靠它干活 + IDE 靠它提示）
def add(a: int, b: int = 2) -> int: ...

# 容器类型
xs: list[str] = []
d: dict[str, int] = {}

# 可空（两种等价写法）
name: str | None = None      # 3.10+ 写法 ⭐（D3 的 name 字段）
name: Optional[str] = None   # 旧写法

# 联合
x: str | int                 # 二者之一
```

| 写法 | 是什么 | 谁在消费它 | Java 类比 |
|---|---|---|---|
| `a: int` | 类型提示 | IDE/框架读 | 参数类型声明 |
| `Annotated[list, add_messages]` | 类型 + **附加元数据** | **LangGraph 读元数据当 reducer** | 类似注解携带信息 |
| `TypedDict` | dict 的结构约定 | LangGraph 当 State schema | interface |
| `@dataclass` | 自动生成 `__init__` 的数据类 | 你自己（存结构化数据） | Lombok @Data |
| `BaseModel` | Pydantic 模型（**运行时真校验**） | FastAPI 自动校验请求体 | @Valid DTO |

```python
# dataclass（自动生成 __init__/__repr__；不要再手写 __init__）
from dataclasses import dataclass

@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str            # D5 你写的这个类 ✅

tc = ToolCall(id="1", name="read_file", arguments="{}")

# pydantic BaseModel（vs dataclass 的区别：运行时校验！）
class EchoRequest(BaseModel):
    text: str = Field(min_length=1)      # 不符合 → FastAPI 自动 422
```

---

## 6. 类与面向对象

```python
class MiniAgent:
    def __init__(self):              # 构造器；self = this（必须显式写）
        self.messages = []           # 实例属性

    async def run(self, task):       # self 必须是第一个参数
        ...

a = MiniAgent()                      # ⭐ 实例化不需要 new
a.run("hi")                          # self 自动传入

# 继承
class ExtractError(Exception): ...   # 继承 Exception（自定义异常的标配）

# 三种"方法修饰"
@property
def name(self): ...                  # 当属性用：a.name（不加括号）

@staticmethod
def util(x): ...                     # 无 self（D5 的 _extract_description 就是它）

@classmethod
def create(cls): ...                 # cls = 类本身
```

⚠️ **闭包陷阱（D10 踩过）**：函数内部定义的函数不是方法——第一个参数不是 self：
```python
def run(self):
    async def _execute(tool_calls):   # ✅ 闭包：直接捕获外部 self，不要写 self 参数
        self.message.append(...)
    await _execute(response.tool_calls)   # 调用只传 tool_calls
```

---

## 7. 装饰器 @（⭐ 全周到处都是）

```python
@app.get("/ping")            # FastAPI：注册路由
@registry.tool               # D5：注册工具 + 生成 schema
@tool                        # LangChain：同上（官方版）
@dataclass                   # 自动生成 __init__
@lru_cache                   # 结果缓存（config.py 的 get_settings）
@property                    # 方法伪装成属性
```

**心智模型**：`@deco` 上一行的 `def fn` 等价于 `fn = deco(fn)`——**装饰器接收函数、返回（通常是包装后的）函数**。注册类装饰器（如 @registry.tool）只是"登记"后原样返回函数。

自定义最小示例（理解机制用）：
```python
def my_deco(fn):
    print(f"注册 {fn.__name__}")    # import 时执行！
    return fn                        # 原样返回 = 纯注册型装饰器
```

---

## 8. 生成器与 yield ⭐（SSE 的核心）

```python
def number_stream():                 # 有 yield 的函数 = 生成器
    for i in range(5):
        yield f"data:{i}\n\n"        # 产出一块（暂停，等被消费）
        await asyncio.sleep(1)       # async 版生成器可 await

async def sse():
    async for chunk in stream:       # 消费 async 生成器
        yield chunk                  # 转发给客户端（server.py 模式）
```

| | 说明 |
|---|---|
| `yield` | 产出一块并**暂停**（不是 return 结束） |
| 普通函数 return | 一次性给完，连接结束 |
| StreamingResponse(生成器) | 每次 yield 推一个 chunk 给客户端 |

---

## 9. 异常体系 ⭐⭐

```python
class ExtractError(Exception):       # 自定义异常（继承 Exception）
    """业务失败"""

raise ExtractError("重试用尽")        # 抛出
raise ValueError("xx") from e        # 带上原始异常链（__cause__）

# 捕获：具体在前，基类殿后 ⭐
try:
    ...
except httpx.HTTPStatusError as e:   # 状态码层
    ...
except httpx.TransportError as e:    # 网络层
    ...
except (KeyError, ValueError) as e:  # 元组：多类型共用一个处理
    ...
finally:
    ...                              # 无论如何都执行（清理）

# 重新抛出（让上层也知道）
except NonRetryableError:
    raise                            # 原样上抛，不吞掉
```

| 语义 | 异常类型 | 例子 |
|---|---|---|
| 功能没实现 | NotImplementedError | ❌ 别拿它表示"任务失败" |
| 参数/状态非法 | ValueError / 自定义 Error | D3 重试用尽 |
| 循环耗尽 | 自定义 MaxIterationsError | errors.py 现成 |

---

## 10. 推导式家族 ⭐（JS: map/filter/flatMap 合体）

```python
[x * 2 for x in xs]                          # map
[x for x in xs if x > 0]                     # filter
[x * 2 for x in xs if x > 0]                 # map + filter
{f.name: f for f in tools}                   # dict 推导式
[m for ke in kept for m in ke]               # ⭐ 嵌套展平（= flatMap）
                                             # for 左→右 = 外层→内层；最前是"放什么"

# 等价展开（读不懂时这样还原）：
# temp = []
# for ke in kept:
#     for m in ke:
#         temp.append(m)
```

---

## 11. 模块与导入 ⭐

```python
import os                                     # 导入模块
from pathlib import Path                      # 从模块导入名字
from langchain_openai import ChatOpenAI       # 第三方同理

# 两种导入的区别
import minagent.tools.builtin                 # 副作用导入：只为触发注册（# noqa: F401）
from minagent.llm_client import gotcha        # 正常使用其中的函数
```

```python
if __name__ == "__main__":                    # 只有直接运行本文件才执行
    ...                                       # 被 import 时不执行
```

| 概念 | 说明 |
|---|---|
| `sys.path` | import 的搜索路径列表；脚本运行时 `[0]` = 脚本所在目录 |
| `__init__.py` | 目录成为包的标志；import 包时先执行它 |
| ⚠️ lessons 引导 | lessons 脚本要 import minagent 时需 `sys.path.insert(0, 项目根)`（D8/D9 都写了） |
| ⚠️ ruff --fix | 可能重排/删除 import——**每次 --fix 后必须重跑验证**（D8 踩过两次） |

---

## 12. 迭代与解包

```python
for i, x in enumerate(xs):        # 带下标遍历
    print(i, x)

for a, b in zip(xs, ys):          # 并行遍历两个列表
    print(a, b)

for k, v in d.items():            # 遍历字典
    print(k, v)

first, *rest = xs                 # 解包：first=首元素，rest=剩余列表
```

---

## 13. with 上下文管理器

```python
with open(path, encoding="utf-8") as f:      # 自动关闭文件
    content = f.read()

async with httpx.AsyncClient() as client:    # 异步版（D1 weather）
    r = await client.get(url)

with sqlite3.connect(DB) as conn:            # 数据库连接
    ...
```

机制：对象实现 `__enter__/__exit__` 魔法方法 → 进入时建资源、退出时自动清理（= Java try-with-resources）。

---

## 14. 异步 asyncio ⭐⭐（对照 JS，语法几乎一样）

| JS | Python | 说明 |
|---|---|---|
| `async function f()` | `async def f():` | 定义协程 |
| `await p` | `await p` | 等待完成 |
| `Promise` | coroutine / Future | |
| `Promise.all([a, b])` | `asyncio.gather(a, b)` | 并发执行 |
| `setTimeout(fn, 1000)` | `await asyncio.sleep(1)` | |
| `new Promise(...)` | `asyncio.create_task(coro)` | 后台任务 |
| Event Loop | `asyncio.run(main())` | 入口启动 |
| `for await` | `async for x in stream:` | 异步迭代（SSE 流） |
| fetch | `await client.get()` (httpx) | |

⚠️ **致命规则**：`async def` 里**不能用同步阻塞库**（`requests`/`time.sleep`/同步 openai 客户端）——会卡死整个事件循环。异步世界用异步库（httpx / asyncio.sleep / AsyncOpenAI）。

⚠️ 普通函数别写成 `async def`：不 await 的协程**根本不会执行**（D10 的 emit 写成 async def → 事件全部静默丢失）。

---

## 15. 标准库速查（本项目用过的）

| 库 | 干什么 | 本周用例 |
|---|---|---|
| `datetime` | 时间 | `datetime.now(timezone.utc).isoformat()` |
| `pathlib.Path` | 路径（**比 os.path 优雅**） | PROJECT_ROOT 锚定、read_text/write_text |
| `json` | JSON 编解码 | `loads` / `dumps(obj, ensure_ascii=False, indent=2)` |
| `re` | 正则 | 危险命令拦截 `re.search(pattern, cmd)` |
| `inspect` | 内省（看函数签名/源码） | D5 `signature(fn).parameters` |
| `functools.lru_cache` | 结果缓存 | config.py `@lru_cache get_settings()` |
| `operator.add` | 列表相加（当 reducer） | D10 `Annotated[list, operator.add]` |
| `sqlite3` | SQLite | D9 SqliteSaver 底层 |
| `tempfile` | 临时目录 | D3 测试 |
| `urllib.parse.quote` | URL 编码 | D1 weather |
| `os` / `sys` | 环境/路径 | getenv、sys.path、argv |
| `dataclasses` | @dataclass | ToolCall / LLMResponse |
| `typing` | Annotated / TypedDict / get_origin | LangGraph 状态定义 |

---

## 16. 第三方生态速查（本项目的）

| 库 | 一句话 | 常用 API |
|---|---|---|
| `fastapi` | Web 框架 | `FastAPI()` / `@app.get` / `Query` / `StreamingResponse` |
| `pydantic` | 校验+模型 | `BaseModel` / `Field` / `model_validate` / `model_json_schema` |
| `uvicorn` | ASGI 服务器 | `uvicorn app:app --reload` |
| `httpx` | 异步 HTTP | `AsyncClient` / `get` / `raise_for_status` / `TransportError` |
| `openai` | OpenAI 兼容 SDK | `AsyncOpenAI` / `APIConnectionError` / `RateLimitError` |
| `dotenv` | 读 .env | `load_dotenv()` |
| `langgraph` | 图编排 | 见下 |
| `langchain_openai` | ChatOpenAI | `ChatOpenAI` / `bind_tools` |
| `langchain_core` | 基础件 | `@tool` / AIMessage / ToolMessage / HumanMessage |
| `ruff` | Linter | `ruff check --fix` |

**langgraph 细分**：
| API | 作用 |
|---|---|
| `StateGraph(State)` | 建图 |
| `.add_node(name, fn)` | 注册节点（fn: state → 增量 state） |
| `.add_edge(a, b)` | 固定边 |
| `.add_conditional_edges(src, fn, mapping)` | 条件边（道岔） |
| `.compile(checkpointer=...)` | 编译 + 挂存档 |
| `.invoke(input, config)` | 执行（config 带 thread_id） |
| `.get_state(config)` | 读快照（.values/.next/.metadata） |
| `MessagesState` | 预置消息状态 |
| `interrupt(data)` / `Command(resume=x)` | 暂停/恢复（D10） |
| `MemorySaver` / `SqliteSaver` | 内存/磁盘存档 |
| `ToolNode(tools)` | 预构建工具执行节点 |
| `recursion_limit` | 循环保护（configurable 里设） |

---

## 17. 常见坑合集 ⭐⭐（本周实录 + 经典）

| # | 坑 | 正确姿势 | 踩过 |
|---|---|---|---|
| 1 | 字典点访问 `d.msg` | `d.get("msg")` / `d["msg"]` | D7 print_event |
| 2 | `"a" + 1` 拼接数字 | f-string / str() | D3 花费打印 |
| 3 | `\n` vs `\\n` 分不清 | 字节级 od -c 验证 | D1 SSE 假换行 |
| 4 | `i + 1` 当自增 | `i += 1` | D6 死循环 |
| 5 | `{a, b}` 当元组 | `(a, b)` | D6 list_dir |
| 6 | `is` 用于值比较 | `is` 只用于 None/单例 | — |
| 7 | 可变默认参数 `def f(x=[])` | `def f(x=None)` + `x or []` | 经典 |
| 8 | def 里写 async 却不 await | 事件静默丢失 | D10 emit |
| 9 | async 里用同步阻塞库 | 换异步库 | D1 警告 |
| 10 | 同名函数/字段重复定义（后行覆盖） | 删掉旧的 | D7 config |
| 11 | ruff --fix 删了要用的 import | --fix 后必跑验证 | D8 sys.path |
| 12 | 浅拷贝 `dict(m)` 改嵌套值仍影响原对象 | 需要时用 copy.deepcopy | D6 truncate |
| 13 | 忘写 self / 闭包里多写 self | 闭包捕获外层变量，不写 self | D10 _execute |

---

## 18. 探索工具（遇到不懂的就这四招）

```python
type(x)                    # 它是什么类
dir(x)                     # 它有哪些属性和方法
help(x) / help(x.method)   # 文档
repr(x)                    # 带引号的精确表示（区分 "\n" 和 "\\n"）
import inspect; inspect.getsource(x)   # 看源码（终极手段）
```

官方中文教程（质量很高）：https://docs.python.org/zh-cn/3/tutorial/

---

## 19. 速查索引（遇到 X → 查第几节）

| 遇到的写法 | 查 |
|---|---|
| `f"...{x}..."` / `"""..."""` | §3 |
| `def f(a, b=1) -> int` / `lambda` | §4 |
| `str \| None` / `Annotated` / `@dataclass` / `TypedDict` | §5 |
| `self` / `__init__` / `@property` / `@staticmethod` | §6 |
| 一切 `@` 开头的写法 | §7 |
| `yield` / `async for` | §8 |
| `raise` / `except (A, B)` / `raise from` | §9 |
| `[m for ke in kept for m in ke]` | §10 |
| `sys.path` / `__main__` / `__init__.py` | §11 |
| `enumerate` / `zip` / `*rest` | §12 |
| `with open(...)` / `async with` | §13 |
| `asyncio.sleep` / `gather` / `create_task` | §14 |
