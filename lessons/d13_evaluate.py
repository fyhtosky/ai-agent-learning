"""Day 13：评估体系——把"感觉"变成"数字"（LLM-as-judge + 检索命中 + 质量报告）

⚠️ 本文件是 TODO 骨架——每个函数的 docstring 就是实现规格，写完自测再验收。
（建议顺序：retrieval_hit 最简单 → rag_answer 复用 D12 模式 B → judge_answer → main 跑批）

评估流水线（每题）：
    ① 检索：search_notes(问题) → contexts            （D11/D12 的混合检索）
    ② 生成：管线模式回答（检索结果注入 prompt）          （D12 模式 B 复用）
    ③ 评审：LLM-as-judge 按【忠实度/相关性/完整性】打 1-5 分 + 一句话理由
    ④ 检索命中：标准答案要点是否被检索块覆盖（规则判定）

产出：
    eval_report.md    人类可读的评估报告（汇总 + 逐题明细）
    eval_results.json 原始数据（供再分析）

运行：
    uv run python lessons/d13_evaluate.py           # 全量（跳过未填标准答案的题）
    uv run python lessons/d13_evaluate.py 5         # 试跑已填的前几题
"""

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # 项目根（lessons 引导惯例）

import os

from dotenv import load_dotenv

load_dotenv()

from openai import OpenAI

from minagent.rag import search_notes

client = OpenAI(base_url=os.getenv("LLM_BASE_URL"), api_key=os.getenv("LLM_API_KEY"))
MODEL = os.getenv("LLM_MODEL", "GLM-5.3-Flash")
EVAL_SET = Path(__file__).resolve().parent / "eval_set.json"
JUDGE_PROMPT = """你是严格的 RAG 质量评估员。对照【标准答案要点】评估【系统回答】的质量。

评分（各 1-5 整数分）：
- faithfulness 忠实度：回答是否只基于资料、无编造信息
  （5=完全基于资料；3=有少量资料外推测；1=主要信息是编造的）
- relevance 相关性：回答是否切题、针对问题
  （5=精准切题；3=部分切题；1=答非所问）
- completeness 完整性：是否覆盖标准答案的全部要点
  （5=全部要点覆盖；3=覆盖一半以上；1=基本没覆盖）

标准答案要点：{key_points}
系统回答：{answer}

严格输出 JSON（不要其他文字）：
{{"faithfulness": n, "relevance": n, "completeness": n, "reason": "一句话理由"}}
"""
# ⭐ judge 设计三原则：
#   1. 评分维度【定义清楚边界】（5 分和 1 分各自什么样），否则模型打分漂移
#   2. 要求输出 JSON（结构化），否则没法汇总统计
#   3. temperature=0（评审要稳定，不需要创造性）
def run_eval(limit: int | None = None) -> list[dict]:
    """跑批入口：加载评估集 → 逐题（跳过未填标准答案的）执行 → 返回结果列表

    规格：
    - 读 EVAL_SET（json.loads）
    - limit 有值时截取前 N 题（试跑省钱）
    - 逐题执行 _eval_one(item)，跳过 ref_answer 为空的题
    - 返回结果列表
    """
    items=json.loads(EVAL_SET.read_text(encoding="utf-8"))
    if limit:
        items = items[:limit]
    results=[]
    for item in items:
        if not item["ref_answer"]:
            print(f"[{item['id']}]:跳过(标准答案未填写)")
            continue
        results.append(_eval_one(item))
    return results


def _eval_one(item: dict) -> dict:
    """单题评估：检索 → 生成 → judge → 组装结果记录

    规格：
    - answer, contexts = rag_answer(item["question"])
    - scores = judge_answer(item["key_points"], answer, contexts)
    - hit = retrieval_hit(item["key_points"], contexts)
    - 返回 {"id", "type", "question", "answer", "hit", **scores}
    """
    #LLM基于向量库内容生成答案 和 向量库
    answer, contexts = rag_answer(item["question"])
    #把数据关键词和答案 组装prompt  交给LLM返回评分 返回遵循schemas 约束
    scores = judge_answer(item["key_points"], answer)
    hit=retrieval_hit(item["key_points"], contexts)
    return {
        "id": item["id"],
        "type": item["type"],
        "question": item["question"],
        "answer": answer,
        "hit": hit, **scores
    }


def rag_answer(question: str) -> tuple:
    """管线 RAG（D12 模式 B 复用）：检索 → 注入 prompt → 生成。

    规格：
    - contexts = search_notes(question)      # 查询扩展已在 search_notes 内部完成，直接传问题即可
    - 检索结果格式化成带 [编号] 来源的资料块，注入 prompt（要求标注来源、资料不足要说明）
    - client.chat.completions.create（temperature=0.2，生成要稳定）
    - 返回 (回答文本, contexts)

    ⚠️ 职责拆分提醒（D12 坑②）：question 干干净净去检索；
       "标注来源"之类的生成指令只放进 prompt，不混进检索 query。
    """

    contexts = search_notes(question)
    context_text = "\n\n".join(
        f"[{i + 1}] 来源：{c.get('source', '未知')}\n{c.get('text', c)}"
            for i, c in enumerate(contexts)
    )
    prompt = (
        "请基于以下资料回答问题，并用 [编号] 标注来源。"
        "资料不足时明确说明，不要编造。\n\n"
        f"资料：\n{context_text}\n\n问题：{question}\n\n答案："
    )
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=0.2
    )
    answer=response.choices[0].message.content
    return answer, contexts


def judge_answer(key_points: str, answer: str) -> dict:
    """LLM-as-judge：对照标准答案要点给回答打分。

    规格：
    - 用模块顶部的 JUDGE_PROMPT 模板（评分维度和边界已定义好）
    - temperature=0（评审必须稳定）
    - 解析模型输出：模型可能带多余文字 → 截取第一个 { 到最后一个 } 之间的 JSON 再解析
      （容错：解析失败返回全 0 分 + reason 说明解析失败，不要让单题失败杀死跑批）
    - 返回 {"faithfulness": n, "relevance": n, "completeness": n, "reason": str}
    """
    prompt = JUDGE_PROMPT.format(key_points=key_points,answer=answer)
    response = client.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": prompt}], temperature=0)
    raw_answer = response.choices[0].message.content or ""
    try:
        #raw_answer结构 = '返回结果如下：{"name": "Tom", "age": 18} 结束'
        data = json.loads(raw_answer[raw_answer.find("{"):raw_answer.rfind("}") + 1])
        return {
            "faithfulness": int(data.get("faithfulness", 0)),
            "relevance": int(data.get("relevance", 0)),
            "completeness": int(data.get("completeness", 0)),
            "reason": data.get("reason", ""),
        }
    except (ValueError, json.JSONDecodeError):
        return {"faithfulness": 0, "relevance": 0, "completeness": 0, "reason": f"judge 输出解析失败：{raw_answer}"}




def retrieval_hit(key_points: str, contexts) -> bool:
    """检索命中判定（规则版，不花 API）：标准答案要点的字符 bigram
    是否被检索块的字符 bigram 覆盖过半。

    规格：
    - 从 minagent.rag 导入 _char_bigrams
    - 检索块的所有 bigram 并集成一个集合
    - 覆盖度 = 交集大小 / 要点 bigram 数 ≥ 0.5 → True
    """
    from minagent.rag import _char_bigrams
    kp_grams=_char_bigrams(key_points)
    if not kp_grams:
        return False
    corpus_prams=set()
    for ct in contexts:
        corpus_prams|=_char_bigrams(ct.get("text", ""))
    coverage = len(kp_grams & corpus_prams) / len(kp_grams)  # 交集 / 要点数
    return coverage >= 0.5


def write_report(results: list[dict], out_dir: Path) -> None:
    """汇总报告：三维度平均分 + 检索命中率 + 最差 3 题 + 逐题明细。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # ── 历史归档：旧报告存在则改名加时间戳（历史可追溯）──
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    old = out_dir / "eval_report.md"
    if old.exists():
        old.rename(out_dir / f"eval_report_{ts}.md")
    # ── 边界：没有已评估题目（全被跳过）→ 写说明后返回，防除零 ──
    if not results:
        (out_dir / "eval_report.md").write_text(
            "# RAG 质量评估报告\n\n本次评估没有已执行的题目。\n", encoding="utf-8"
        )
        return

    # ── 汇总统计 ──
    dims = ("faithfulness", "relevance", "completeness")
    n = len(results)
    avg = {d: sum(r[d] for r in results) / n for d in dims}
    hit_count = sum(1 for r in results if r["hit"])
    hit_rate = hit_count / n * 100

    lines = [
        "# RAG 质量评估报告（D13）",
        "",
        "## 汇总",
        f"- 评估题数: {n}",
        f"- 忠实度 faithfulness: 平均 {avg['faithfulness']:.2f} / 5",
        f"- 相关性 relevance: 平均 {avg['relevance']:.2f} / 5",
        f"- 完整性 completeness: 平均 {avg['completeness']:.2f} / 5",
        f"- 检索命中率: {hit_rate:.0f}% ({hit_count}/{n})",
        "",
    ]

    # ── 最差 3 题：按三维度总分升序（总分的短板 = 系统性弱点）──
    worst = sorted(
        results,
        key=lambda r: r["faithfulness"] + r["relevance"] + r["completeness"],
    )[:3]
    if worst:
        lines += ["## 最差 3 题（改进重点）"]
        for rank, w in enumerate(worst, 1):
            total = w["faithfulness"] + w["relevance"] + w["completeness"]
            lines.append(f"{rank}. [id={w['id']}] 总分 {total}/15 | {w['question'][:40]}")
        lines.append("")

    # ── 逐题明细 ──
    for r in results:
        marks = "✅" if r["hit"] else "❌"
        lines.append(
            f"- [id={r['id']}] 忠实{r['faithfulness']} 相关{r['relevance']} "
            f"完整{r['completeness']} 命中{marks}"
        )

    # ── 双文件输出：md 给人看，json 给程序再分析 ──
    (out_dir / "eval_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out_dir / "eval_results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else None
    results = run_eval(limit)
    write_report(results, Path(__file__).resolve().parent)
    print(f"完成：{len(results)} 题已评估，报告见 lessons/eval_report.md")
