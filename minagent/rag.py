"""RAG 检索模块——把你的 Week 1 笔记变成 Agent 可检索的知识库。

代码来源：lessons/d11_vector_store.py v2（已验证的混合检索实现）迁移为包模块。
差异：① 惰性建库（import 不触发模型加载，首次检索时才建）；② 暴露 retrieve_notes 工具。

语料：notes/*.md（语料策展清单见 EXCLUDE_SOURCES——排除手册/计划/模板/衍生物）
embedding：fastembed + BAAI/bge-small-zh-v1.5（本地、免费、512 维）
检索：语义 + 关键词双路 RRF 融合
"""
import os
import re

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")   # 模型下载镜像（导入 fastembed 前设置）

from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

from minagent.tools.registry import registry

NOTES_DIR = Path(__file__).resolve().parent.parent / "notes"
EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-zh-v1.5")
CHUNK_SIZE, CHUNK_OVERLAP = 400, 80
TOP_K = 5
# ⚠️ 模型缓存持久化：fastembed 默认缓存在系统临时目录（/var/folders/.../T），
# macOS 每 3 天自动清理 → 模型反复重新下载。改到项目内持久目录根治。
MODELS_DIR = Path(__file__).resolve().parent.parent / ".models"

# 语料策展：只保留知识正文（每日笔记）。
# 依据（2026-12-23 实验）：手册稀释语义、衍生物与源重复排名、模板纯噪音、
# 计划含验收原话（与查询逐字相似的污染源）
EXCLUDE_SOURCES = {
    "WEEK2_PLAN.md",
    "python-快速参考.md",
    "笔记模板.md",
}

# 查询扩展：项目黑话 → 语料词汇（"铁三角"只出现在计划/全景里，
# 扩展成"裁剪 保留 成对"才能对齐 d6/d9 笔记的用词）
TERM_ALIASES = {
    "铁三角": "裁剪 保留 system user 成对",
    "道岔": "条件边 路由 分支",
    "原子组": "tool_calls 配对 成组 消息",
    "部分输出保护": "emitted NonRetryable 重试",
    "拼装": "分片 累加 tool_calls",
    "分桶": "增量 分片 tool_calls",
}


def expand_query(query: str) -> str:
    """查询扩展：命中术语表就追加语料词汇，供向量化和关键词两路共用"""
    parts = [query]
    for term, extra in TERM_ALIASES.items():
        if term in query:
            parts.append(extra)
    return " ".join(parts)


def _char_bigrams(text: str) -> set:
    """字符 bigram 集合：无需分词的中文关键词指纹"""
    t = re.sub(r"\s+", "", text)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """固定窗口 + 重叠 + 分隔符感知断句"""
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
                    end = start + idx + len(sep)   # 相对偏移 → 绝对位置（D6 坐标修正）
                    break
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk)
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return chunks


def load_corpus(corpus_dir: Path) -> list[dict]:
    """读 .md 语料，跳过排除清单"""
    docs: list[dict] = []
    skipped: list[str] = []
    for f in sorted(corpus_dir.glob("*.md")):
        if f.name in EXCLUDE_SOURCES:
            skipped.append(f.name)
            continue
        try:
            docs.append({"source": f.name, "text": f.read_text(encoding="utf-8")})
        except Exception as e:  # noqa: BLE001 —— 坏文件跳过不中断
            print(f"   跳过 {f.name}: {e}")
    if skipped:
        print(f"   [RAG] 已排除: {skipped}")
    return docs


_model = None


def _get_model():
    global _model
    if _model is None:
        _model = TextEmbedding(EMBED_MODEL, cache_dir=str(MODELS_DIR))
    return _model


def embed(texts: list[str]) -> np.ndarray:
    """批量向量化 + 归一化（一处归一化，点积处处=余弦相似度）"""
    model = _get_model()
    vecs = np.vstack(list(model.embed(texts)))
    vecs = vecs / np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs.astype(np.float32)


class MiniVectorStore:
    """语义 + 关键词双路检索，RRF 融合（D11 v2 验证过的实现）"""

    def __init__(self) -> None:
        self.records: list[dict] = []

    def add(self, items: list[dict], vectors: np.ndarray) -> None:
        if len(items) != len(vectors):
            raise ValueError(f"items({len(items)}) 与 vectors({len(vectors)}) 数量不一致")
        for item, vec in zip(items, vectors):
            v = np.asarray(vec, dtype=np.float32)
            v = v / (np.linalg.norm(v) or 1.0)
            self.records.append({
                "vector": v,
                "text": item["text"],
                "source": item["source"],
                "grams": _char_bigrams(item["text"]),
            })

    def search(self, query_vec: np.ndarray, query_text: str = "",
               top_k: int = TOP_K, rrf_k: int = 60) -> list[dict]:
        """对输入的内容 进行向量块 相似度匹配"""
        if not self.records:
            return []
        q = np.asarray(query_vec, dtype=np.float32).ravel()
        q = q / (np.linalg.norm(q) or 1.0)
        q_grams = _char_bigrams(query_text)

        sem_scores = np.array([float(np.dot(r["vector"], q)) for r in self.records])
        kw_scores = np.array([
            (len(q_grams & r["grams"]) / len(q_grams)) if q_grams else 0.0
            for r in self.records
        ])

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


_retriever = None


def get_retriever():
    """惰性建库：首次检索时才加载语料 + embedding 模型（import 不阻塞）"""
    global _retriever
    if _retriever is None:
        corpus = load_corpus(NOTES_DIR)
        chunks = [{"text": c, "source": d["source"]}
                  for d in corpus for c in chunk_text(d["text"])]
        #把文字变成向量的“向量化”步骤
        vectors = embed([c["text"] for c in chunks])
        store = MiniVectorStore()
        store.add(chunks, vectors)
        _retriever = store
    return _retriever


def search_notes(query: str, top_k: int = TOP_K) -> list[dict]:
    """对外检索入口：查询扩展 + 双路混合 + top-k"""
    expanded = expand_query(query)
    return get_retriever().search(embed([expanded])[0], query_text=expanded, top_k=top_k)


@registry.tool
def retrieve_notes(query: str) -> str:
    """在作者的 Week 1 学习笔记（手写 Agent 开发日志）中检索与 query 相关的内容。
    返回 top-5 相关片段，每段含来源文件、相关度分数、原文节选。
    当需要回答 Week 1 学过的概念（工具/上下文/流式/重试/审批等）、
    查找踩坑经验、或用户询问开发过程相关话题时使用此工具。"""
    hits = search_notes(query)
    if not hits:
        return "没有找到相关笔记内容。"
    lines = []
    for rank, h in enumerate(hits, 1):
        lines.append(
            f"[{rank}] 来源: {h['source']}（相关度 {h['score']}）\n{h['text'][:300]}"
        )
    return "\n\n".join(lines)
