"""Day 11 练习 v2：手写迷你向量库（按 RAG 优化菜单升级）

v2 升级项（对应优化菜单）：
 ① 语料清洗   EXCLUDE_SOURCES 排除污染源（含验收任务原话的 WEEK2_PLAN）
 ② 查询扩展   TERM_ALIASES 项目黑话 → 语料词汇（措辞对齐的轻量实现）
 ③ top_k 5    加大候选池
 ④ 混合检索   语义向量分 + 字符 bigram 关键词分 → RRF 倒数排名融合
 ⑤ 模型可配置 EMBED_MODEL 环境变量（升级 multilingual-e5-large 即换更强模型）

运行：uv run python lessons/d11_vector_store.py
"""

import os
import re

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")   # 模型下载镜像

from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

NOTES_DIR = Path(__file__).resolve().parent.parent / "notes"
EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-zh-v1.5")   # ⑤ 升级：EMBED_MODEL=intfloat/multilingual-e5-large

# ── ① 语料清洗 ─────────────────────────────────────────────────────────
# WEEK2_PLAN.md 里原样抄了验收任务的话（"查 trim 的铁三角是什么…"）——
# 与查询逐字相似 → 检索时天然霸榜但不是答案（D11 实验实锤的"语料污染"）
# 语料策展原则：保留【知识正文】+【术语的权威载体】——
#   - python-快速参考.md：语法工具书，代码片段稀释语义 → 排除
#   - 笔记模板.md：占位文本纯噪音 → 排除
#   - WEEK2_PLAN.md：含验收任务原话（与查询逐字相似的污染源）→ 排除
#   - week1-知识全景.md：虽是各日笔记的衍生物（与源笔记有重复），但它是
#     "铁三角"等术语的【唯一权威载体】——排除它会让术语变成检索盲区
#     （2026-12-23 实验证实：排除后 LLM 只能说"资料没有定义"）→ 保留
EXCLUDE_SOURCES = {
    "WEEK2_PLAN.md",
    "python-快速参考.md",
    "笔记模板.md",
}

# ── ② 查询扩展：项目黑话 → 语料词汇 ────────────────────────────────────
# 你自己的领域术语表：查询里出现左边的词，就把右边的语料词汇并进查询一起向量化
# （措辞对齐的轻量实现——比 HyDE 便宜，比放任不管有效）
TERM_ALIASES = {
    "铁三角": "裁剪 保留 system user 成对",
    "道岔": "条件边 路由 分支",
    "原子组": "tool_calls 配对 成组 消息",
    "部分输出保护": "emitted NonRetryable 重试",
    "拼装": "分片 累加 tool_calls",
    "分桶": "增量 分片 tool_calls",
}


def expand_query(query: str) -> str:
    """查询扩展：命中术语表就追加语料词汇（供向量化和关键词两路共用）"""
    parts = [query]
    for term, extra in TERM_ALIASES.items():
        if term in query:
            parts.append(extra)
    return " ".join(parts)


def load_corpus(corpus_dir: Path) -> list[dict]:
    """读 .md 语料；EXCLUDE_SOURCES 里的污染源跳过"""
    docs: list[dict] = []
    skipped: list[str] = []
    for f in sorted(corpus_dir.glob("*.md")):
        if f.name in EXCLUDE_SOURCES:
            skipped.append(f.name)
            continue
        try:
            docs.append({"source": f.name, "text": f.read_text(encoding="utf-8")})
        except Exception as e:  # noqa: BLE001 —— 语料加载容错：坏文件跳过不中断
            print(f"   跳过 {f.name}: {e}")
    if skipped:
        print(f"   已排除污染源: {skipped}")
    return docs


def chunk_text(text: str, size: int = 400, overlap: int = 80) -> list[str]:
    """固定窗口 + 重叠 + 分隔符感知断句（你的实现，保留）"""
    chunks: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + size, n)
        if end < n:
            content = text[start:end]
            for sep in ["\n\n", "\n", "。", "！", "？", "；", "，", " "]:
                idx = content.rfind(sep)
                if idx > size * 0.5:
                    end = start + idx + len(sep)   # 坐标系：相对偏移 → 绝对位置
                    break
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk)
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return chunks


# ── 第 3 步：向量化（⑤ 模型可配置）────────────────────────────────────
_model = None


def _get_model():
    global _model
    if _model is None:
        _model = TextEmbedding(EMBED_MODEL)
    return _model


def embed(texts: list[str]) -> np.ndarray:
    """批量向量化 + 统一归一化（⭐ 一处归一化，后续点积处处=余弦相似度）"""
    model = _get_model()
    vecs = np.vstack(list(model.embed(texts)))     # vstack：跨批次也稳（D11 v1 的隐患修复）
    vecs = vecs / np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs.astype(np.float32)


def _char_bigrams(text: str) -> set:
    """字符 bigram 集合：无需分词的中文关键词指纹"""
    t = re.sub(r"\s+", "", text)
    return {t[i:i + 2] for i in range(len(t) - 1)}


# ── 第 4 步：混合向量库（④ 语义 + 关键词，RRF 融合）───────────────────
class MiniVectorStore:
    """两路检索 + RRF 融合：
    路径 A 语义：归一化向量的点积 = 余弦相似度
    路径 B 关键词：字符 bigram 覆盖度（无需分词的中文关键词匹配）
    RRF：两路各自排名，融合分 = Σ 1/(k + 名次)——排名越靠前贡献越大
    """

    def __init__(self) -> None:
        self.records: list[dict] = []   # {vector(已归一化), text, source, grams}

    def add(self, items: list[dict], vectors: np.ndarray) -> None:
        if len(items) != len(vectors):
            raise ValueError(f"items({len(items)}) 与 vectors({len(vectors)}) 数量不一致")
        for item, vec in zip(items, vectors):
            v = np.asarray(vec, dtype=np.float32)
            v = v / (np.linalg.norm(v) or 1.0)          # 入库时归一化
            self.records.append({
                "vector": v,
                "text": item["text"],
                "source": item["source"],
                "grams": _char_bigrams(item["text"]),   # 预计算关键词指纹（查询时省算力）
            })

    def search(self, query_vec: np.ndarray, query_text: str = "",
               top_k: int = 5, rrf_k: int = 60) -> list[dict]:
        if not self.records:
            return []
        q = np.asarray(query_vec, dtype=np.float32).ravel()
        q = q / (np.linalg.norm(q) or 1.0)
        q_grams = _char_bigrams(query_text)

        # 路径 A：语义相似度
        sem_scores = np.array([float(np.dot(r["vector"], q)) for r in self.records])
        # 路径 B：关键词覆盖度（query 的 bigram 被块覆盖的比例）
        kw_scores = np.array([
            (len(q_grams & r["grams"]) / len(q_grams)) if q_grams else 0.0
            for r in self.records
        ])

        # RRF 融合：两路排名的倒数相加
        fused: dict = {}
        for rank, i in enumerate(np.argsort(sem_scores)[::-1]):
            fused[i] = fused.get(i, 0.0) + 1.0 / (rrf_k + rank)
        for rank, i in enumerate(np.argsort(kw_scores)[::-1]):
            fused[i] = fused.get(i, 0.0) + 1.0 / (rrf_k + rank)

        idx = sorted(fused, key=lambda i: fused[i], reverse=True)[:top_k]
        return [
            {"text": self.records[i]["text"],
             "source": self.records[i]["source"],
             "score": round(fused[i], 4),
             "sem": round(sem_scores[i], 3),
             "kw": round(kw_scores[i], 3)}
            for i in idx
        ]


# ── 第 5 步：验收（三查询 × top-5，带双路分数观察）─────────────────────
def main() -> None:
    print("① 语料（含清洗）……")
    corpus = load_corpus(NOTES_DIR)
    print(f"   {len(corpus)} 个文件")

    print("② 分块……")
    chunks = [{"text": c, "source": d["source"]}
              for d in corpus for c in chunk_text(d["text"])]
    print(f"   {len(chunks)} 个块")

    print("③ 向量化……")
    vectors = embed([c["text"] for c in chunks])
    print(f"   形状: {vectors.shape}（已归一化）")

    print("④ 入库……")
    store = MiniVectorStore()
    store.add(chunks, vectors)

    print("⑤ 检索验收（② 查询扩展 + ④ 混合检索全开）……")
    queries = [
        "interrupt/Command 机制",                  # 术语化原查询（触发 ② 扩展）
        "FastAPI 写法",
        "D9的工作任务"# 泛化查询
    ]
    for q in queries:
        expanded = expand_query(q)
        q_vec = embed([expanded])[0]
        hits = store.search(q_vec, query_text=expanded, top_k=5)
        print(f"\n❓ {q}   （扩展后: {expanded[:60]}）")
        for rank, h in enumerate(hits, 1):
            print(f"  {rank}. [rrf={h['score']} | sem={h['sem']} | kw={h['kw']}] {h['source']}")
            print(f"      {h['text'][:180].replace(chr(10), ' ')}……")


if __name__ == "__main__":
    main()
