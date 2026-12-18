"""上下文管理（✅ 已完成）。

Agent 的上下文窗口是稀缺资源：系统提示 + 工具 schema 是固定开销，
工具结果（尤其 read_file / run_shell 的输出）动辄几千 token。
context.py 的职责：让 messages 列表始终控制在预算内。

裁剪三级策略：① 整组丢弃最旧历史 → ② 超大工具结果替换占位符 → ③ 实在不行抛错。
贯穿全程的铁律：assistant(tool_calls) 与其 role=tool 结果【成对】存在，拆开必 400。

参考：tiktoken（OpenAI 的分词器库，对国产模型是近似）:
  https://github.com/openai/tiktoken
"""
import math  # ceil：token 数向上取整（宁可比真实值多算，不能少算）

from minagent.config import settings


class ContextOverflowError(Exception):
    """裁剪 + 占位降级后仍超限时抛出——说明连"必保内容"都放不进预算了"""


# ─────────────────────────────────────────────────────────────
# 任务 1：token 估算
# ─────────────────────────────────────────────────────────────
def estimate_tokens(messages: list[dict]) -> int:
    """粗略计算 messages 占用的 token 总数（估算公式：中文≈0.6/字，英文≈0.25/字符，每条+4 结构开销）"""
    total = 0
    for message in messages:                            # 逐条消息累计
        text = ""
        # content 是正文；reasoning_content 是推理模型的思考过程——两者都真实消耗 token
        for k in ("content", "reasoning_content"):
            value = message.get(k)                      # 字典取值，缺 key 返回 None 不报错
            if isinstance(value, str):                  # None / dict（如 tool_calls）跳过
                text += value
        # ⚠️ 统计必须在文本拼完之后做一次——放在 key 循环里会把 content 数两遍（D6 实测踩过）
        cjk_chars = sum(
            1 for ch in text
            if '\u4e00' <= ch <= '\u9fff'               # 常用汉字区
            or '\u3000' <= ch <= '\u303f'               # 中文标点区
            or '\uff00' <= ch <= '\uffef'               # 全角字符区（全角字母/数字/标点）
        )
        other_chars = len(text) - cjk_chars             # 排除中文，剩下的按英文折算
        total += cjk_chars * 0.6 + other_chars * 0.25   # 分字符类型折算 token
        total += 4                                      # 每条消息的 role 等结构开销
    return math.ceil(total)                             # 向上取整：宁可高估触发裁剪，不可低估放任溢出


# ─────────────────────────────────────────────────────────────
# 任务 2-①：把消息序列切成"原子组"
# ─────────────────────────────────────────────────────────────
def group_messages(messages: list[dict]) -> list[list[dict]]:
    """
    把消息序列切成原子组（裁剪的最小单位）。
    - assistant 带 tool_calls 的消息 + 紧随其后、tool_call_id 匹配的 tool 消息 → 一组
      （拆开单留一半，API 直接 400——这就是"原子"的含义）
    - 其他消息各自成组
    """
    groups: list[list[dict]] = []                       # 结果：每组都是 list[dict]，形状必须统一
    i = 0
    n = len(messages)
    while i < n:                                        # 手写下标游标（组跨越的条数不定，for 不方便）
        msg = messages[i]
        tool_calls = msg.get("tool_calls")
        # 分支 1：assistant 且带 tool_calls → 原子组的"头"
        if msg.get("role") == "assistant" and tool_calls:
            call_ids = set()                            # 收集本轮发起的所有 call id（并行调用可能有多个）
            for tc in tool_calls:
                if isinstance(tc, dict):                # 兼容 dict 形态的 tool_calls
                    call_ids.add(tc.get("id"))
            group = [msg]                               # 组以 assistant 消息开头
            i += 1                                      # ⚠️ 必须是 +=：裸写 i+1 是空表达式，i 不变 → 死循环（D6 踩过）
            # 收割紧随其后、id 能对上的 tool 结果
            while i < n and messages[i].get("role") == "tool":
                if messages[i].get("tool_call_id") in call_ids:
                    group.append(messages[i])           # 结果并入本组
                    i += 1                              # 消费掉这条，继续看下一条
                else:
                    break                               # id 对不上 → 属于别的组，停止收割
            groups.append(group)                        # 原子组入列
        # 分支 2：普通消息（无 tool_calls 的 assistant / user）→ 自成一组
        else:
            groups.append([msg])                        # ⚠️ 组必须是 list[dict]：形状不一致会让展平迭代出字典的键
            i += 1
    return groups


# ─────────────────────────────────────────────────────────────
# 任务 2-②：超大工具结果降级为占位符
# ─────────────────────────────────────────────────────────────
def truncate_tool_results(messages: list[dict], max_tokens: int) -> list[dict]:
    """把超大的 tool result 替换成占位符（优先替换最长的，直到塞进预算）。返回新列表，不改入参。"""
    new_messages = []
    for message in messages:
        new_messages.append(dict(message))              # dict() 浅拷贝：换新列表+新字典，绝不动调用方的数据
    tool_indices = []                                   # 收集所有 tool 结果消息的下标
    for index, message in enumerate(new_messages):
        role = message.get("role")
        content = message.get("content")
        if role == "tool" and isinstance(content, str): # content 非字符串的不碰（防 None.len 崩溃）
            tool_indices.append(index)

    def content_length(idx):
        return len(new_messages[idx].get("content"))
    # 按内容长度降序：最长的排最前，优先被替换（性价比最高——一次替换省最多的 token）
    tool_indices.sort(key=content_length, reverse=True)
    for i in tool_indices:                              # ⚠️ 循环变量是 i——别误用外层遗留的 index（D6 踩过）
        content = new_messages[i]["content"]
        if len(content) <= 100:                         # 不足 100 字符的没替换价值，跳过
            continue
        n = len(content)
        new_messages[i]["content"] = f"[结果太长已省略，原{n}字符]"   # 占位符本身告诉模型"这里有东西被省了"
        if estimate_tokens(new_messages) <= max_tokens:
            break                                       # 已塞进预算 → 提前收工（能少替换就少替换，少丢信息）
    return new_messages


# ─────────────────────────────────────────────────────────────
# 任务 2-③：配对安全网（返回前兜底）
# ─────────────────────────────────────────────────────────────
def validate_pairs(messages: list[dict]) -> list[dict]:
    """丢弃"找不到前序 assistant(tool_calls)"的孤儿 tool 消息，保证返回的序列配对完整。
    ⚠️ 注意：悬空 tool_call（assistant 在、结果丢了）当前未处理——原子组管线保证不会产生它。"""
    valid_ids = set()                                   # 目前已见到的 call id 集合
    result = []
    for message in messages:                            # 顺序扫描：先 assistant 注册 id，后 tool 对号入座
        role = message.get("role")
        if role == "assistant" and (message.get("tool_calls") or []):
            for tc in (message.get("tool_calls") or []):
                if isinstance(tc, dict) and tc.get("id"):
                    valid_ids.add(tc.get("id"))         # 注册本消息发起的所有 call id
            result.append(message)                      # assistant(tool_calls) 无条件保留
        elif role == "tool":
            if message.get("tool_call_id") in valid_ids:
                result.append(message)                  # id 能对上 → 有主的 tool，保留
            # 对不上 = 孤儿（它的 assistant 已被裁掉）→ 丢弃，否则 API 400
        else:
            result.append(message)                      # system / 普通消息直接保留
    return result


# ─────────────────────────────────────────────────────────────
# 任务 2-④：trim 主流程
# ─────────────────────────────────────────────────────────────
def trim(messages: list[dict]) -> list[dict]:
    """预算内放行；超预算则：丢最旧原子组 → 占位降级 → 抛 ContextOverflowError。返回新列表。"""
    # ── 0. 快速通道：没超预算 → 原样（浅拷贝列表，消息字典共用）──
    if estimate_tokens(messages) <= settings.max_context_tokens:
        return list(messages)

    # ── 1. 找最后一条 user 的下标——它是"当前任务"，永远保留 ──
    last_user_id = None
    i = len(messages) - 1                               # 倒序找：最新的一条 user
    while i >= 0:
        if messages[i].get("role") == "user":
            last_user_id = i
            break
        i -= 1

    # ── 2. 切三段：head（system）/ middle（可裁区）/ tail（最后 user 及其后）──
    if messages and messages[0].get("role") == "system":
        head = [messages[0]]                            # system = Agent 的身份设定，永不裁
        start = 1
    else:
        head = []
        start = 0
    if last_user_id is None:                            # 没有任何 user（罕见）：中间区直达末尾
        middle = messages[start:]
        tail = []
    elif last_user_id < start:                          # 最后 user 在 system 前（异常态）：无中间区
        middle = []
        tail = messages[last_user_id:]
    else:
        middle = messages[start:last_user_id]           # 可裁区：两保护段之间的全部
        tail = messages[last_user_id:]                  # 保护段：最后 user + 其后的工具轮次

    # ── 3. 中间区切原子组，从最旧的开始丢，直到塞进预算 ──
    groups = group_messages(middle)
    kept = list(groups)                                 # 待定组（浅拷贝列表即可，组本身不改动）
    while kept:                                         # 还有组可丢就继续
        candidate = head + [m for ke in kept for m in ke] + tail   # 展平：head + 存活组 + tail
        if estimate_tokens(candidate) <= settings.max_context_tokens:
            break                                       # 当前保留集已塞进预算 → 停止丢弃
        kept.pop(0)                                     # 丢最旧的一组（pop(0) = 队首 = 最旧）
    # 循环结束两种可能：刚好塞进预算 / 组全丢光了（后者走下面的降级）

    # ── 4. 展平重建结果（head + 存活的组 + tail）──
    result = head + [m for ke in kept for m in ke] + tail
    if estimate_tokens(result) <= settings.max_context_tokens:
        return validate_pairs(result)                   # 配对安全网兜一下再返回

    # ── 5. 降级：丢组不够用 → 超大工具结果替换占位符 ──
    result = truncate_tool_results(result, max_tokens=settings.max_context_tokens)
    if estimate_tokens(result) <= settings.max_context_tokens:
        return validate_pairs(result)                   # 再过一次配对安全网

    # ── 6. 实在不行：连"必保内容"都放不进预算 → 明确报错，绝不返回残缺剧本 ──
    raise ContextOverflowError(
        f"裁剪后仍超限：估算 {estimate_tokens(result)} > 上限 {settings.max_context_tokens}"
    )


# ═════════════════════════════════════════════════════════════
# 自测：python -m minagent.context
# ═════════════════════════════════════════════════════════════
def _pairs_intact(msgs: list[dict]) -> bool:
    """配对校验：assistant 发起的每个 call id，都有且仅有对应的 role=tool 结果"""
    call_ids: set[str] = set()
    tool_ids: set[str] = set()
    for m in msgs:
        for tc in (m.get("tool_calls") or []):
            call_ids.add(tc["id"])
        if m.get("role") == "tool":
            tool_ids.add(m["tool_call_id"])
    return call_ids == tool_ids                         # 集合相等：不多不少，一一配对


def _build_normal_dialog() -> list[dict]:
    """测试数据 A：正常对话（结尾是 user）——两组工具对，第二组结果超大"""
    big = "x" * 5000                                    # 5000 英文字符 ≈ 1250 token，必超预算
    return [
        {"role": "system", "content": "你是助手"},
        {"role": "user", "content": "帮我读两个文件"},
        {"role": "assistant", "content": None,
         "tool_calls": [{"id": "c1", "type": "function",
                         "function": {"name": "read_file", "arguments": "{\"path\":\"a.md\"}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "文件 a 的内容"},
        {"role": "assistant", "content": None,
         "tool_calls": [{"id": "c2", "type": "function",
                         "function": {"name": "read_file", "arguments": "{\"path\":\"b.md\"}"}}]},
        {"role": "tool", "tool_call_id": "c2", "content": big},     # 超大结果（裁剪目标）
        {"role": "user", "content": "总结一下两个文件"},             # 最后一条 user（保护对象）
    ]


def _build_inflight_dialog() -> list[dict]:
    """测试数据 B：工具进行态（结尾是 tool 大结果）——真实 agent 循环的常态！
    模型读完文件正要回答时上下文满了：尾部超大结果在保护段内，只能走占位符降级。"""
    big = "x" * 5000
    return [
        {"role": "system", "content": "你是助手"},
        {"role": "user", "content": "帮我读文件"},
        {"role": "assistant", "content": None,
         "tool_calls": [{"id": "c1", "type": "function",
                         "function": {"name": "read_file", "arguments": "{\"path\":\"a.md\"}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "文件 a 的内容"},
        {"role": "user", "content": "继续读下一个"},                  # 最后一条 user（保护对象）
        {"role": "assistant", "content": None,
         "tool_calls": [{"id": "c3", "type": "function",
                         "function": {"name": "read_file", "arguments": "{\"path\":\"c.md\"}"}}]},
        {"role": "tool", "tool_call_id": "c3", "content": big},     # 超大结果在【保护段】内！
    ]


if __name__ == "__main__":
    import copy

    data_a = _build_normal_dialog()
    data_b = _build_inflight_dialog()
    original_budget = settings.max_context_tokens     # 记住原预算，测完恢复
    print(f"当前预算: {original_budget} tokens（config.py 里改的 60）")

    # ── 用例 1：预算充足 → 原样返回 ──
    settings.max_context_tokens = 16000
    r1 = trim(copy.deepcopy(data_a))
    assert r1 == data_a, "用例1失败：预算充足时应逐条原样返回"
    print(f"✅ 用例1：预算充足，{len(r1)} 条消息原样保留")

    # ── 用例 2：预算 60 + 数据 A → 丢历史原子组 + 成对完整 ──
    settings.max_context_tokens = 60
    r2 = trim(copy.deepcopy(data_a))
    assert r2[0]["role"] == "system", "用例2失败：system 丢了"
    assert r2[-1]["role"] == "user", "用例2失败：最后一条 user 丢了"
    assert _pairs_intact(r2), "用例2失败：tool_calls 配对被破坏"
    assert len(r2) < len(data_a), "用例2失败：历史没有被裁剪"
    print(f"✅ 用例2：{len(data_a)}条 → 裁到 {len(r2)} 条（丢最旧原子组），配对完整")

    # ── 用例 3：预算 60 + 数据 B（尾部超大结果在保护段）→ 占位符降级 ──
    r3 = trim(copy.deepcopy(data_b))
    assert _pairs_intact(r3), "用例3失败：配对被破坏"
    replaced = [m for m in r3
                if m.get("role") == "tool" and "已省略" in str(m.get("content"))]
    assert replaced, "用例3失败：尾部超大工具结果没有被占位替换"
    total = estimate_tokens(r3)
    assert total <= 60, f"用例3失败：占位后仍超预算（{total}）"
    print(f"✅ 用例3：占位降级生效，裁后共 {total} tokens ≤ 60（保护段内的超大结果被替换）")

    # ── 用例 4：无裁剪空间的死局 → ContextOverflowError ──
    huge_user = [{"role": "user", "content": "啊" * 3000}]   # 全中文 ≈ 1800 token >> 60，且无 system/工具可裁
    try:
        trim(copy.deepcopy(huge_user))
        print("❌ 用例4：应当抛出 ContextOverflowError")
    except ContextOverflowError:
        print("✅ 用例4：必保内容都塞不进预算 → 正确抛出 ContextOverflowError")

    # ── 收尾：恢复预算（⚠️ config.py 里的 60 也记得改回 16000，那是 D7 的真实预算）──
    settings.max_context_tokens = original_budget
    print("\n🎉 context.py 自测全部通过")
