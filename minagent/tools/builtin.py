"""内置工具集（🔨 由你实现）。

每个工具都遵守同一条纪律：【返回值是给模型看的】——
要简短、信息密度高、报错说人话，因为它们直接消耗上下文预算。

实现顺序建议：read_file → write_file → list_dir → run_shell → web_search
每写完一个，就在 Python REPL 里手动调用验证（别等 agent 整链路一起调）。
"""
import asyncio
import json
import os
import re
from pathlib import Path

from minagent.config import settings
from minagent.tools.registry import registry  # 顶部补这行 import

#项目根路径
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
#危险拦截清单
DANGEROUS_PATTERNS : list[tuple[str, str]] = [
    (r"\brm\s+(?:-\S+\s+)*-\S*[rR]\S*[^;|&]*?(?:^|\s)/(?:\*|\s|$)", "rm -rf /"),
    (r"--no-preserve-root",                              "rm --no-preserve-root"),
    (r"\bmkfs(?:\.\w+)?\b",                              "mkfs 格式化"),
    (r"\bdd\b[^;|&]*\bof=/dev/",                         "dd 写块设备"),
    (r">\s*/dev/(?:sd|nvme|hd|vd|mmcblk)\w*",            "重定向写裸设备"),
    (r"\b(?:shutdown|reboot|halt|poweroff)\b",           "关机/重启"),
    (r"\binit\s+[06]\b",                                 "init 0/6"),
    (r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;",            "fork bomb"),
    (r"\bchmod\s+(?:-R|--recursive)\s+777\s+/\s*$",      "chmod -R 777 /"),
    (r"\bchown\s+-R\s+\S+\s+/\s*$",                      "chown -R /"),
    (r"\bkill\s+-9\s+-1\b",                              "kill 所有进程"),
    (r"\b(?:curl|wget)\b[^|;]*\|\s*(?:ba|z|k)?sh\b",     "管道执行远程脚本"),
    (r">\s*/etc/(?:passwd|shadow|fstab|sudoers)",        "覆盖系统配置"),
]

MOCK_RESULTS: list[dict] = [
    {
        "title": "[MOCK] Example result 1",
        "url": "https://example.com/article-1",
        "content": (
            "[MOCK DATA] 这是 web_search 的占位结果，不是真实网页内容。"
            "当前工具尚未接入搜索 API，返回内容仅用于跑通调用链路。"
        ),
    },
    {
        "title": "[MOCK] Example result 2",
        "url": "https://example.com/article-2",
        "content": "[MOCK DATA] 占位摘要 2。",
    },
    {
        "title": "[MOCK] Example result 3",
        "url": "https://example.com/article-3",
        "content": "[MOCK DATA] 占位摘要 3。",
    },
]

@registry.tool
def danger_label(cmd:str)->str | None:
    """命中返回规则描述，未命中返回 None。"""
    command=re.sub(r"\s+", " ", cmd).strip()
    for pattern, label in DANGEROUS_PATTERNS:
        if re.search(pattern, command,re.IGNORECASE):
            return label
    return None

# 🔨 工具 1：read_file
#   参数 path: str；返回文件内容。
#   必须处理：文件不存在（返回 "ERROR: ..." 而不是异常）、
#   超长截断（settings.file_read_limit 字符，并注明 "[内容已截断]"——为什么？想想上下文预算）
#   二进制/解码失败也要兜住。docstring 要写清楚用途，模型靠它决定何时用这个工具。
@registry.tool
def read_file(path:str)->str:
    """"读取指定文件的内容"""
    p = Path(path)
    if not p.is_absolute():  # 相对路径 → 锚定到项目根
        p = PROJECT_ROOT / p
    if not p.exists():
        return f"ERROR: 文件不存在: {path}"
    try:
        content = p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return "ERROR: 不是纯文本文件（可能是二进制）"

    if len(content) > settings.file_read_limit:
        return content[
            :settings.file_read_limit
        ] + "\n[内容已截断]"  # 截断，防上下文爆炸
    return content # 截断，防上下文爆炸


# 🔨 工具 2：write_file
#   参数 path: str, content: str；写入文本文件（父目录不存在则自动创建），
#   返回简短确认信息，如 "OK: 已写入 /path/to/file（1234 字符）"。
@registry.tool
def write_file(path:str, content:str):
    """将内容写入指定文件中，当文件不存在需要创建"""
    p = Path(path)
    if not p.is_absolute():  # 相对路径 → 锚定到项目根
        p = PROJECT_ROOT / p
    if not p.exists():
       p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"OK: 已写入 {path}（{len(content)} 字符）"


# 🔨 工具 3：list_dir
#   参数 path: str（默认 "."）；返回目录条目列表，一行一个，标注文件/目录类型。
#   让 agent 能"探索"文件系统——没有它，agent 对目录结构是瞎的。
@registry.tool
def list_dir(path:str=".")->str:
    """"根据文件目录获取条目列表，每行一个，标注文件/目录类型"""
    p = Path(path)
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    try:
       entries: list[tuple[bool, str]] = []          # ← 元组 (是否目录, 名字)，不是 set
       with os.scandir(p) as it:
           for entry in it:
               try:
                  is_dir = entry.is_dir()
               except OSError:
                   is_dir = False
               entries.append((is_dir, entry.name))   # 元组：可索引、有序（set 不行）
    except FileNotFoundError:
           return f"Error:path not found: {path}"
    except NotADirectoryError:
           return f"Error:path is not a directory: {path}"
    except PermissionError:
           return f"Error:permission denied: {path}"
    except OSError as e:
           return f"Error:OSError: {e}"
    if not entries:
        return f"Error:(empty: {path})"
    entries.sort(key=lambda x:(not x[0],x[1].lower()))
    if not entries:
        return f"目录为空: {path}"
    return "\n".join(
        f"[目录] {name}" if is_dir else f"[文件] {name}"
            for is_dir, name in entries
    )


# 🔨 工具 4：run_shell
#   参数 command: str；用 subprocess 执行，返回 stdout+stderr（同样要截断）。
#   硬性要求：
#   - timeout=settings.shell_timeout，超时返回 "ERROR: 超时"
#   - 用 asyncio.create_subprocess_shell（我们是 async agent）
#   - ⚠️ 安全底线：实现一个简单的危险命令拦截（rm -rf /、mkfs、shutdown 等），
#     命中则不执行，返回 "ERROR: 危险命令已拦截"。把你的拦截清单写在 docstring 里。
#   💭 思考题：run_shell 是能力最强的工具也是最大的安全洞。生产环境你会怎么加固？
@registry.tool
async def run_shell(command: str) -> str:
    """在 shell 中执行命令，返回 stdout+stderr（已合并、已截断）危险命令拦截（详见源码 DANGEROUS_PATTERNS）"""
    hit = danger_label(command)
    if hit:
        return f"ERROR: 危险命令已拦截(命中规则：{hit})"
    try:
        process = await asyncio.create_subprocess_shell(command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE)
    except OSError as e:
        return f"Error:无法启动: {e}"
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(),timeout=settings.shell_timeout)
    except asyncio.TimeoutError:
        process.kill()
        return "ERROR:超时"
    out = stdout.decode("utf-8", errors="replace")
    err = stderr.decode("utf-8", errors="replace")
    return f"执行:{out}\n{err}"


# 🔨 工具 5：web_search（mock 版先行）
#   参数 query: str；暂时返回固定示例数据（模拟搜索结果列表 json.dumps），
#   目的是先跑通全链路。W1 结束后可选进阶：接 Tavily / 博查等真实搜索 API（免费额度够用）。
#   docstring 里注明当前是 mock，避免自己都忘了。
@registry.tool
async def web_search(query:str)->str:
    """[MOCK] 模拟网页搜索..."""
    await asyncio.sleep(0.05)
    payload = {"query":query,"mock":True,"results":MOCK_RESULTS}
    return json.dumps(payload,ensure_ascii=False,indent=2)


@registry.tool
def broken_tool(dummy: str) -> str:
    """一个总是失败的测试工具（用于验证重复调用检测）。实验后可重新注释。"""
    return "ERROR: 故意失败（测试用）"

# 🔨 收尾：def register_all() -> None
#   逐个把上面工具用 @registry.tool 注册（或在定义处直接装饰），并写一个 __main__ 自测块：
#   python -m minagent.tools.builtin  →  打印 registry.to_openai_schemas()，
#   检查每个 schema 的字段和描述是否"说得清楚"（念出来，像跟模型解释一样）。

if __name__ == "__main__":
    import asyncio
    import json

    print("── 注册的 schema（念一遍，说得通才算好）──")
    print(json.dumps(registry.to_openai_schemas(), ensure_ascii=False, indent=2))

    async def _smoke():
        print("\n── 冒烟测试 ──")
        print(await registry.execute("list_dir", '{"path": "."}'))                      # 正常
        print(await registry.execute("read_file", '{"path": "README.md"}'))             # 正常
        print(await registry.execute("write_file", '{"path": "/tmp/t6.txt", "content": "hi"}'))  # 写+父目录
        print(await registry.execute("run_shell", '{"command": "echo hello"}'))          # 正常
        print(await registry.execute("run_shell", '{"command": "rm -rf /"}'))            # 应拦截
        print(await registry.execute("run_shell", '{"command": "sleep 30"}'))            # 应超时
        print(await registry.execute("read_file", '{"path": "没有这个文件.txt"}'))        # 应 ERROR
        print(await registry.execute("web_search", '{"query": "python agent"}'))         # mock

    asyncio.run(_smoke())