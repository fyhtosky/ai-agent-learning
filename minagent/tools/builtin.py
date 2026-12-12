"""内置工具集（🔨 由你实现）。

每个工具都遵守同一条纪律：【返回值是给模型看的】——
要简短、信息密度高、报错说人话，因为它们直接消耗上下文预算。

实现顺序建议：read_file → write_file → list_dir → run_shell → web_search
每写完一个，就在 Python REPL 里手动调用验证（别等 agent 整链路一起调）。
"""




# 🔨 工具 1：read_file
#   参数 path: str；返回文件内容。
#   必须处理：文件不存在（返回 "ERROR: ..." 而不是异常）、
#   超长截断（settings.file_read_limit 字符，并注明 "[内容已截断]"——为什么？想想上下文预算）
#   二进制/解码失败也要兜住。docstring 要写清楚用途，模型靠它决定何时用这个工具。


# 🔨 工具 2：write_file
#   参数 path: str, content: str；写入文本文件（父目录不存在则自动创建），
#   返回简短确认信息，如 "OK: 已写入 /path/to/file（1234 字符）"。


# 🔨 工具 3：list_dir
#   参数 path: str（默认 "."）；返回目录条目列表，一行一个，标注文件/目录类型。
#   让 agent 能"探索"文件系统——没有它，agent 对目录结构是瞎的。


# 🔨 工具 4：run_shell
#   参数 command: str；用 subprocess 执行，返回 stdout+stderr（同样要截断）。
#   硬性要求：
#   - timeout=settings.shell_timeout，超时返回 "ERROR: 超时"
#   - 用 asyncio.create_subprocess_shell（我们是 async agent）
#   - ⚠️ 安全底线：实现一个简单的危险命令拦截（rm -rf /、mkfs、shutdown 等），
#     命中则不执行，返回 "ERROR: 危险命令已拦截"。把你的拦截清单写在 docstring 里。
#   💭 思考题：run_shell 是能力最强的工具也是最大的安全洞。生产环境你会怎么加固？


# 🔨 工具 5：web_search（mock 版先行）
#   参数 query: str；暂时返回固定示例数据（模拟搜索结果列表 json.dumps），
#   目的是先跑通全链路。W1 结束后可选进阶：接 Tavily / 博查等真实搜索 API（免费额度够用）。
#   docstring 里注明当前是 mock，避免自己都忘了。


# 🔨 收尾：def register_all() -> None
#   逐个把上面工具用 @registry.tool 注册（或在定义处直接装饰），并写一个 __main__ 自测块：
#   python -m minagent.tools.builtin  →  打印 registry.to_openai_schemas()，
#   检查每个 schema 的字段和描述是否"说得清楚"（念出来，像跟模型解释一样）。
