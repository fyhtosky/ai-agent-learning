"""上下文管理（🔨 由你实现，规格见下）。

Agent 的上下文窗口是稀缺资源：系统提示 + 工具 schema 是固定开销，
工具结果（尤其 read_file / run_shell 的输出）动辄几千 token。
context.py 的职责：让 messages 列表始终控制在预算内。

参考：tiktoken（OpenAI 的分词器库，对国产模型是近似）:
  https://github.com/openai/tiktoken
"""



# 🔨 任务 1：def estimate_tokens(messages: list[dict]) -> int
#   粗估方案（先做）：中文字符 ≈ 0.6 token/字，英文 ≈ 0.25 token/字符，
#   每条消息额外 +4 token 开销。把你的估算公式写清楚。
#   精确方案（对比实验）：DeepSeek 等接口会返回真实 usage，在 agent 循环里
#   用实际 prompt_tokens 修正估算。两种方案误差记进笔记。
#   💭 思考题：为什么不用 len(text)？中英文混排时粗估公式的误差会怎样影响裁剪时机？


# 🔨 任务 2：def trim(messages: list[dict]) -> list[dict]
#   当 estimate_tokens(messages) > settings.max_context_tokens 时裁剪，规则：
#   1. messages[0] 是 system —— 永远保留
#   2. 最后一条 user 消息 —— 永远保留（当前任务不能丢）
#   3. 从最旧的中间消息开始成组丢弃
#   ⚠️ 本项目最容易踩的坑：【assistant 的 tool_calls 消息和对应 role=tool 的结果
#      必须成对保留】——单独留一半，API 直接报 400。
#      正确做法：把"一次工具调用 + 它的结果"当作一个原子组来裁剪。
#   4. 全部裁完仍超限（如工具结果太大）→ 把超大的 tool result 内容替换成
#      "[结果过长已省略，原 N 字符]" 再算（这本身也是重要的上下文工程手段）
#   5. 实在不行 → raise ContextOverflowError
#   返回新列表（不要原地修改调用方的列表）。
#
# 💭 思考题（W3 学上下文工程时回头再看你的答案）：
#   - 裁掉的历史信息，agent 就"忘了"。有什么补救？（预告：摘要压缩 / 外部记忆）
#   - 为什么不等 API 报 400 了再裁？


def estimate_tokens(messages: list[dict]) -> int:
    raise NotImplementedError("任务 1")


def trim(messages: list[dict]) -> list[dict]:
    raise NotImplementedError("任务 2")
