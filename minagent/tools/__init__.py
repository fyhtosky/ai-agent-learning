"""工具子系统：registry（注册与 schema 生成）+ builtin（内置工具集）。

对外的用法设计成这样（你在 builtin.py 里体会这个 API 好不好用，可提出改进）：

    from minagent.tools.registry import registry

    @registry.tool
    def read_file(path: str) -> str:
        \"\"\"读取指定路径的文本文件内容。\"\"\"
        ...
"""

from minagent.tools.registry import registry  # noqa: F401
