# Week 1 知识全景（D1-D7）—— 面试复习手册

> 生成于 Week 1 结束。⭐ = 高频考点，⭐⭐ = 必须脱口而出。
> 使用方法：面试前通读一遍 → 只看标题自问自答 → 讲不顺的回到对应天数的笔记重写。

---

## 0. 全周架构总览

```
浏览器 (Vue 3 + Vite, frontend/)
   │  POST /api/chat (SSE 流式响应)
   ▼
FastAPI server.py ──asyncio.Queue 桥接──> MiniAgent.run() (agent.py)
                                            │
                        ┌───────────────────┼───────────────────┐
                        ▼                   ▼                   ▼
                llm_client.gotcha      context.trim         registry.execute
                (流式/重试/拼装)        (估算/分组/裁剪/配对)   (schema/防御执行)
                        │                   │                   │
                        ▼                   ▼                   ▼
                  GLM API (推理模型)    messages 剧本        builtin 5 工具
                                                             (含 run_shell 安全拦截)
```

一条用户消息穿过的全部层：**SSE 解析（前端）→ Queue → agent 循环 → trim → gotcha(重试) → 流式拼装 → GLM → tool_calls 分桶 → 翻译回协议 dict → registry 执行 → 结果回填 → 下一轮 → done 帧**。

---

## 一、D1：FastAPI 与 SSE 流式

### 1.1 SSE 协议三要素 ⭐
- 帧 = `event: 类型\n` + `data: JSON\n` + **空行**（空行是事件分隔符，缺了客户端收不到任何事件）
- 心跳用注释行 `: ping\n\n`；断线重连配 `id:` + `Last-Event-ID`
- **最大的思维差异**：200 一旦发出，状态码不能再改——错误只能作为事件塞进流里，客户端自己判断

### 1.2 SSE vs 长上下文 JSON vs WebSocket 选型 ⭐
- 一次性结果 → 普通 JSON；服务器单向持续推（LLM 输出/日志） → **SSE**；双向实时 → WebSocket
- 口诀：单向持续推 + 基于 HTTP → SSE；双向 → WS；一次性 → JSON
- 代理坑：Nginx 需 `proxy_buffering off`，否则变"假流式"；curl 调试加 `-N`

### 1.3 CWD 锚定模式（全项目 3+ 处复用）⭐
```python
PROJECT_ROOT = Path(__file__).resolve().parent.parent   # 从文件位置推导，CWD 无关
```
相对路径永远相对**进程工作目录**解析，不是脚本位置——"本地好好的，换个目录/上线路径全找不到"的元凶。凡涉及路径的模块（config 的 .env、builtin 的文件工具、server 的静态目录）一律锚定。

### 1.4 调试工具：`od -c` 字节级验证 ⭐
协议分帧问题（真假换行、隐藏字符）肉眼不可靠，用 `od -c` / `hexdump` 看原始字节。`\n`（0x0A 真换行）和 `\n` 文本（0x5C 0x6E 两个字符）在 od -c 下一目了然。

---

## 二、D2：LLM API 与成本工程

### 2.1 messages 剧本模型 ⭐⭐
- LLM API **无状态**：多轮"记忆" = 客户端每次全量重发历史
- 四种 role：system（导演）/ user / **assistant（模型自己说过的话，必须回喂才有记忆）** / tool（工具结果）
- 实验实证：让模型"想一个数字"→ 丢掉 assistant 消息就失忆、只喂 assistant 消息（不给指令）照样记得 → **数据在谁身上，记忆就在谁身上**

### 2.2 流式 vs 非流式结构差异 ⭐
- 非流式：`resp.choices[0].message.content`，一次拿全量 + usage
- 流式：`chunk.choices[0].delta.content` 增量，需要累积；**usage 在最后一个 choices 为空的 chunk 里**（需 `stream_options={"include_usage": True}`）→ choices 与 usage 互斥是协议固定行为

### 2.3 推理模型（GLM-5.3-Flash 等）⭐⭐
- 输出前先产出 `reasoning_content`（思考过程），**reasoning_tokens 计入 completion_tokens**（实测占输出 60~72%）
- 推理模型的"便宜"是假象——思考 token 也在计费
- max_tokens 要留足：设太小全花在思考上，正文为空
- 流式时 reasoning 与 content 分片交替到达，要分开处理

### 2.4 temperature 分档 ⭐
0-0.2 结构化/代码/抽取｜0.3-0.7 通用问答｜0.8-1.2 头脑风暴｜1.2+ 创意写作。
**反直觉发现：temperature=0 不保证可复现**（实测两次 135 vs 244 tokens）——它只降低随机性；要复现靠 seed/缓存/落盘。

### 2.5 成本工程
分档计价（输入/输出/缓存命中各一个价）、成本函数、`cached_tokens` 从 `prompt_tokens_details` 读。成本优化三板斧：换小模型、缓存命中、砍上下文。

---

## 三、D3：结构化输出与自修复

### 3.1 自修复循环模式 ⭐⭐（agent 容错的雏形）
```
prompt(schema 约束) → 输出 → json.loads → Pydantic 校验
    失败 → append(assistant 原始输出) + append(user 修正要求+错误日志) → 重试
    成功 → 返回；重试用尽 → 自定义异常（绝不返回假数据）
```
**回喂两件套**：模型上次的原始输出（assistant 角色）+ 具体错误信息（user 角色）。只回错误不回原文 = 模型盲修。

### 3.2 schema 进 prompt 的自动化
`Resume.model_json_schema()` 直接序列化进 system prompt——**代码里的模型定义和提示词永远同步**，不用手写两份。

### 3.3 自定义异常的语义纪律 ⭐
NotImplementedError = "功能没写"（开发期）；任务失败 = 运行期 → 用 ValueError 或自定义 `ExtractError`。**异常类型是给读日志的人的语义承诺**。

### 3.4 IDE 自动导入陷阱
写 `ExtractError` 被 PyCharm 自动导入了 `from tarfile import ExtractError`（tar 解压异常，毫无关系）。ruff 不报（名字存在）、运行不炸（except 元组惰性求值）——**自动导入只匹配名字不匹配语义**。

---

## 四、D4：Function Calling 循环

### 4.1 手写 schema 的结构 ⭐
```python
{"type": "function", "function": {"name", "description", "parameters": {
    "type": "object", "properties": {...}, "required": [...]}}}
```
- description 是**写给模型的说明书**：决定何时调用、怎么填参
- `strict: True` 与 `additionalProperties: False` 绑定（严格模式强制逐字段符合）
- 手写 schema 100% 会格式翻车（400: tools[0].function 不能为空）→ D5 自动生成的动机

### 4.2 工具循环伪代码（必须默写）⭐⭐
```
messages = [system, user]
for 轮 in 1..max_iterations:
    trim(messages)                          # 预算内放行
    resp = chat(messages, tools)            # 带重试的调用
    messages.append(assistant 消息)          # 含 tool_calls，必须入列！
    if resp.tool_calls:
        for tc: 执行 → append({"role":"tool","tool_call_id":tc.id,"content":结果})
        continue
    return resp.content                      # 无工具调用 = 终止
raise MaxIterationsError
```

### 4.3 并行工具调用
模型把**互相独立的多个调用打包在同一条 assistant 消息**发出 → 循环 `for tc in msg.tool_calls` 逐个执行、逐个配对回传——照协议实现，天然兼容并行。

### 4.4 模型自主性的涌现
提供多工具后，模型会：并行打包独立调用、按语义选更精准的工具用法（只要第一行 → 选 `head -n 1` 而非 read_file）、先探索后行动（system prompt 生效）。

---

## 五、D5：registry 与 llm_client

### 5.1 @tool 装饰器 + schema 自动生成 ⭐⭐
函数名 → name；docstring 第一段 → description（无 docstring 抛错）；签名+类型注解 → parameters（无注解抛错）；有默认值 → 不进 required。
**get_origin 陷阱**：`get_origin(list[str])` 返回内置类 `list`，`is List`（typing.List）永远 False → 必须写 `is list`。`X | None` 的 origin 是 `types.UnionType`。

### 5.2 防御性执行（错误回传哲学）⭐⭐
execute() 铁律：**任何错误都不抛出**——未知工具/参数非 JSON/参数错误/函数异常，各自转成带语义的 ERROR 字符串回传给模型。让模型自修，不杀死循环。（与"第 1 类错误"语义一致）

### 5.3 except 排序：具体在前，基类殿后
`except Exception` 放最前 = 后面全死代码 + 错误标签失真。故意兜底一切时 `# noqa: BLE001` + 注释理由。

### 5.4 包级单例必须在模块层
`registry = ToolRegistry()` 放 `__main__` 里 → import 时拿不到（tools/__init__.py 要 import 它）。**模块层代码 import 时执行**——单例在模块层、演示在 `__main__`。

### 5.5 tool_calls 增量分桶拼装 ⭐⭐（全周最大坑）
```python
bucket = tool_buckets.setdefault(tc.index, {"id":"","name":"","arguments":""})
if tc.id: bucket["id"] = tc.id                            # 赋值（只到一次）
if tc.function.arguments: bucket["arguments"] += tc.function.arguments   # 必须累加！
```
id/name 用 `=`（只到一次），**arguments 用 `+=`（跨分片累加）**。覆盖的 bug：短参数 `{}` 单片侥幸存活，长参数才暴露——**用例必须能触发怀疑路径**。

### 5.6 重试设计 ⭐⭐
- 可重试：`APIConnectionError`（含超时）、`RateLimitError`(429)；不可重试：400/401（不自愈）
- 指数退避：`delay * 2**attempt`（实测 0.2→0.4→0.8s）；attempts = 首次 + retries
- 测试：monkeypatch 假客户端确定性触发，断言"调用次数=3、退避可见、最终异常类型正确"

### 5.7 emitted 与 NonRetryableError ⭐⭐⭐（最有深度的设计）
**问题**：流式已推部分内容给用户 → 中途断网 → 重试 → 用户看到重复拼接的两段回答。
**解法**：`emitted` 在 on_token **真正调用后**置位；置位后失败 → NonRetryableError → 重试封装放行不重试。
**语义精确性**：emitted 跟踪"**被展示过**"而非"被产生过"——提到 on_token 判断之前 = 无展示也置位 = 所有中途失败的重试全灭（探针抓到的真回归）。
**已知取舍**：transport 层假设了 on_token 的展示语义（层级耦合）；更优方案是调用方声明 `retry_on_partial` 或要求 on_token 幂等。安全默认 > 重复显示。

### 5.8 配置中心规则 ⭐
- 字段默认值必须**静态字面量**——`os.getenv` 当默认值 = None 混入 str 字段（类型失真，错误推迟到使用点）
- pydantic-settings 优先级：环境变量 > dotenv 文件 > 字段默认值
- `.env` 路径**锚定到文件位置**（相对路径换目录启动读不到）——load_dotenv 可被锚定 env_file 完全替代
- 消费方统一 `from minagent.config import settings`，不散落 os.getenv

---

## 六、D6：内置工具与上下文管理

### 6.1 工具返回值纪律
**返回值是给模型看的**：简短、信息密度高、错误说人话（带命中规则名/带原始字符数）、超长必截断——它们直接消耗上下文预算。

### 6.2 run_shell 安全三层 ⭐⭐
① 危险命令正则拦截（rm -rf 系/mkfs/dd 写裸设备/fork bomb/管道执行远程脚本/覆盖系统配置…），命中返回带规则名的 ERROR；② asyncio.create_subprocess_shell + wait_for 超时强杀；③ 输出截断。
**黑名单是示例级防线**：多空格变体/管道/base64 都能绕。生产 = 容器隔离 + 白名单 + 人工审批（human-in-the-loop）。

### 6.3 token 估算 ⭐
中文 ≈ 0.6 token/字（智谱官方 1 字≈1.6 字符换算一致），英文 ≈ 0.25/字符，每条消息 +4 结构开销。
⚠️ 统计必须在文本**拼完之后**做一次——放在 key 循环里会把 content 数两遍（D6 踩过：全部双倍 → 裁剪永远提前触发）。
精化路径：粗估 → API 真实 usage 校准 → 误差进笔记。

### 6.4 原子组裁剪 ⭐⭐（D6 核心算法）
```
group_messages: assistant(tool_calls) + 紧随其后 id 匹配的 tool 消息 = 一个原子组
trim: head(system) + tail(最后 user 及其后) 永远保留；middle 从最旧组开始整组丢弃
降级: 全丢仍超限 → 超大 tool result 替换 "[已省略，原 N 字符]" → 仍超限 → ContextOverflowError
返回前: validate_pairs 安全网（丢弃孤儿 tool 消息）
```
**铁三角不变量**：system 幸存、最后 user 幸存、配对完整（call_ids == tool_ids 集合相等校验）。

### 6.5 为什么主动裁剪而不是等 API 400 ⭐
① 400 前那次调用白花钱白等延迟；② API 报错不告诉你裁哪条；③ 主动裁剪让每轮请求都合法。
被裁历史的遗忘补救：摘要压缩回填（丢细节保结论）→ 外部记忆检索（W3）。

---

## 七、D7：组装与前端工程

### 7.1 翻译动作（组装期核心接缝）⭐⭐
三套结构必须分清：SDK 原生对象（`tc.function.name`，llm_client 内部）→ 自有数据类 `ToolCall`（`tc.name/tc.arguments` 平铺，chat 返回值）→ **API 协议 dict**（messages 回传用）。agent.py 负责最后一跳：
```python
messages.append({"role":"assistant","content":resp.content,"tool_calls":[
    {"id":t.id,"type":"function","function":{"name":t.name,"arguments":t.arguments}}
    for t in resp.tool_calls]})
```

### 7.2 事件协议（可观测性雏形）⭐
`on_event(type, data)`：status/token/tool_call/tool_result/error/done。**同步回调**（写成 async def 会产生未 await 协程，事件静默全丢——D7 踩过）。token 在发生时实时透传，不是最后一次性吐出。

### 7.3 副作用导入模式 ⭐
`import minagent.tools.builtin  # noqa: F401`——装饰即注册，import 的瞬间 5 工具入册。**忘了它 = registry 空 = 模型只输出文字从不调工具**，无报错极难排查。用 `len(registry._tools)` 一行即可验证。

### 7.4 asyncio.Queue 桥接 SSE ⭐⭐
agent 独立 task 推事件（put_nowait）→ SSE 生成器拉事件（await queue.get）→ done 帧结束 → finally 里 task.cancel()（浏览器断开防泄漏）。**任何异常都转成 error + done 两帧**——前端必须收到结束帧。

### 7.5 Vue 3 组装要点
多根组件的布局断链：`#app` 要接回 `height:100vh; flex col`；flex 滚动子项配 `min-height: 0`；组合式函数（useAgentChat）装状态与逻辑、组件只管渲染；Vue 自托管免 CDN。

---

## 八、横切方法论 ⭐⭐

### 8.1 四步验证法
① 静态分析提假设（读代码只产嫌疑人）② 对照实验定罪（控制变量，一次改一个）③ 修复后回归（用例必须覆盖被怀疑路径）④ 客观断言（json.loads 抛不抛错 > 看起来对）

### 8.2 monkeypatch 测试替身
失败路径不靠真实故障：SimpleNamespace 假客户端 + 假流（流出 2 片后断开）确定性触发。断言重试次数、退避序列、最终异常类型。

### 8.3 回归网的价值
"看起来更好"的改动让场景 2 重试全灭——探针当场抓住。没有回归网，bug 潜伏到上线，排查成本十倍。

### 8.4 交付前硬性三问
① 用例触发到改动的代码了吗？② 判据是客观断言还是"看起来对"？③ 有没有只改一个变量的对照组？

---

## 九、JS/Java → Python 陷阱合集（博客素材）

| JS/Java 直觉 | Python 现实 | 翻车现场 |
|---|---|---|
| `"a" + 1` 隐式转字符串 | TypeError；用 f-string / str() | D3 花费打印 |
| `obj.prop` 点访问字典 | `data["key"]` / `data.get("key")` | D7 print_event |
| 缩进只是排版 | 缩进就是逻辑块本身 | D6 trim（9 空格 vs 8 空格）|
| `\n` 写在字符串里就是换行 | `"\n"` 是换行，`"\\n"` 是两个字符 | D1 SSE 假换行 |
| `{a, b}` 集合字面量随手写 | set 无序不可索引，成对数据用元组 | D6 list_dir |
| `i + 1` 像自增 | 是空表达式，自增必须 `i += 1` | D6 group 死循环 |
| 注解/异常名随便定 | 异常类型是语义承诺；自动导入只匹配名字 | D4/D3 |

---

## 十、Agent 产物验收三课（终极实验）⭐⭐

**实验**：同一 Agent 建.TODO 应用——歧义 prompt 交付了完整 Python 项目（带测试带文档，质量"更高"）；强化 prompt 精确交付前端三件套。

1. **更好 ≠ 正确**：验收标准在任务里，不在产物质量里
2. **版本漂移**：Agent 生成旧版 pytest API 的测试，环境装 pytest 9 → 它自己的测试自己跑不通。Agent 产物的依赖必须验收时锁定
3. **自由度 = 没写明的部分**：显式文件清单 + 负面约束（禁止创建…）+ 自验要求（完成后自己 read_file/ls 验证）三件套收束模型发挥

强化 prompt 三件套模板：
```
① 正面清单：只创建 A/B/C 三个文件
② 负面约束：禁止创建任何 X/Y/Z
③ 自验闭环：完成后用工具逐个验证并汇报结果
```

---

## 十一、面试自问答 30 题（每题先自答再对要点）

**循环与协议**
1. 手写 agent 循环伪代码（默写 4.2）
2. 为什么 assistant 消息必须入列？漏了会怎样（400：tool_call_id 无主）
3. 终止条件"无 tool_calls"何时失灵？（模型把答案藏在工具参数里/反复调用不收尾→重复检测打断）
4. 并行工具调用怎么处理？（for tc 逐个执行逐个配对；独立调用天然兼容）
5. tool result 逐条回传还是攒齐回传？（逐条=时序清晰可中断；攒齐=少一轮往返；协议都合法）

**流式**
6. SSE 帧格式三要素？（event/data/空行分隔）
7. 流式 usage 在哪？（末尾 choices 空的 chunk，include_usage 开启）
8. 推理模型流式多了什么？（reasoning_content 分片，占输出 token 60-72%）
9. 前端打字机效果依赖什么？（token 分片 + end="" + flush=True + 服务端不缓冲）

**可靠性**
10. 工具报错为什么回传不抛出？（错误=环境反馈，模型自修；抛出杀死循环）
11. 哪些错误重试哪些不重试？（网络/429 自愈→重试；参数/鉴权→直接抛）
12. 已输出一半为什么不能重试？（用户重复显示；emitted+NonRetryableError）
13. 上下文超限的三级处理？（丢最旧原子组→占位降级→ContextOverflowError）
14. 裁剪时最怕破坏什么？（tool_calls 与 tool 结果的成对关系→400）
15. 怎么测失败路径？（monkeypatch 替换依赖，确定性触发+断言次数与类型）

**工具与安全**
16. description 写给谁看？影响什么？（模型判断何时用/怎么填参）
17. run_shell 怎么加固？（拦截清单/超时强杀/截断 + 生产：容器/白名单/审批）
18. 黑名单防不住什么？（变体/管道/base64 绕过→所以只是示例级防线）
19. MCP 是什么、解决什么？（工具接入的标准化协议；对比自写 schema 注册）
20. 工具返回值的设计纪律？（给模型看：简短/高密度/错误说人话/必截断）

**上下文工程**
21. 多轮记忆怎么实现的？（无状态 API + 全量重发剧本）
22. 上下文爆了的三板斧？（丢旧组/占位降级/报错；更优：摘要压缩、外部记忆）
23. token 怎么估算？（中英分算+结构开销；真实 usage 校准；中英混排误差影响裁剪时机）
24. 为什么不等 400 再裁？（白花钱白延迟；报错不指导裁剪；保证每轮合法）

**配置与工程**
25. 配置读取的优先级？（环境变量>dotenv>默认值；默认值必须静态字面量）
26. 相对路径的坑与解法？（CWD 依赖；PROJECT_ROOT 锚定模式）
27. 怎么验证一个"看起来对"的修复？（四步验证法：假设→对照→回归→断言）
28. Agent 生成的代码怎么验收？（更好≠正确；测试自己跑不通=版本漂移；依赖锁定）
29. 任务歧义怎么办？（正面清单+负面约束+自验闭环三件套）
30. 你的 Agent 有什么局限？（单例串话/无持久化/黑名单安全/无记忆压缩——诚实说边界）

---

## 十二、可量化成果

- 代码：agent/cli/server/llm_client/registry/context/builtin + 5 个 lessons + 1 个实验 ≈ 2000+ 行（全手写理解）
- 验证：自测套件 4 套 + 探针 6 个 + 双目录/双路径/双场景对照实验 10+ 组
- 文档：笔记 7 篇 + 本知识地图
- 产物：公开 GitHub 仓库（含完整提交历史）、Agent 交付的 TODO 应用 ×2（Python 版 + 前端版，正好是"任务歧义"实验的双标本）
