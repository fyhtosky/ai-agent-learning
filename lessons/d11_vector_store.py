"""Day 11 练习：RAG 上——手写迷你向量库（语料 = 你自己的 Week 1 笔记）

RAG = Retrieval-Augmented Generation（检索增强生成）：
    先"检索"相关资料 → 让模型【基于资料】回答，而不是靠参数里记住的东西。
    三步：① 语料 → 分块 → 向量化（入库）  ② 问题 → 向量化  ③ 余弦相似度 top-k 检索

语料：notes/ 目录下你自己的 7 篇笔记 + 知识全景——学完就能"检索自己的知识"。
embedding：本地 fastembed + BAAI/bge-small-zh-v1.5（免费、离线、中文优化、512 维）。
  ⚠️ 首次运行会自动下载模型（~100MB）；国内网络请先设置：
     export HF_ENDPOINT=https://hf-mirror.com

运行：uv run python lessons/d11_vector_store.py
✅ 验收：查询"trim 的铁三角是什么？" → top 命中 2026-12-18-d6.md 的相关段落
"""

import os
import types

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")   # 模型下载镜像（必须在 fastembed 导入前）

from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

from fastembed import TextEmbedding  # noqa: E402

NOTES_DIR = Path(__file__).resolve().parent.parent / "notes"
EMBED_MODEL = "BAAI/bge-small-zh-v1.5"


# ── 第 1 步：语料加载 ────────────────────────────────────────────────────
def load_corpus(corpus_dir: Path) -> list[dict]:
    """读取目录下所有 .md 文件 → [{"source": 文件名, "text": 全文}]

    为什么用自己的笔记：RAG 的价值在于"检索模型不知道的私有知识"——
    你 Week 1 的学习笔记正是最典型的私有知识库。
    """
    # TODO 1: 遍历 corpus_dir.glob("*.md")，读取文本，返回列表
    docs=[]
    for f in corpus_dir.rglob("*.md"):
        try:
            text=Path(f).read_text(encoding="utf-8")
            docs.append({"source": Path(f).name, "text": text})
        except Exception as e:
            print(f"跳过{f}:{e}")
    return docs


# ── 第 2 步：分块（chunking）────────────────────────────────────────────
def chunk_text(text: str, size: int = 400, overlap: int = 80) -> list[str]:
    """固定窗口 + 重叠分块。

    为什么要分块：embedding 模型有输入长度上限；且整篇文档变成一个向量会
    "稀释语义"（一篇 3000 字笔记的向量无法同时代表 10 个知识点）。
    为什么要重叠（overlap）：块的边界可能正好切断一个知识点——
    重叠让边界附近的信息同时出现在相邻两块里，降低切断丢失的概率。

    权衡：块太小 → 每块信息不完整；块太大 → 检索精度下降。
    （size/overlap 两个参数是 RAG 最值得实验的超参数——改改看检索质量变化）
    """
    # TODO 2: 按 size 切块，窗口步长 = size - overlap
    #   提示：range(0, len(text), size - overlap)，每块 text[i:i+size]
    #   过滤掉纯空白块
    chunks = []
    start = 0
    n=len(text)
    while start<n:
        end = min(start+size,n)
        if end<n:
            content = text[start:end]
            #优先段落，再找句子，最后找逗号/空格
            for sep in ["\n\n", "\n", "。", "！", "？", "；", "，", " "]:
                idx=content.rfind(sep)
                if idx>size*0.5:
                    end=start+idx+len(sep)
                    break
        chunk=text[start:end]
        if chunk.strip():
            chunks.append((chunk))
        if end>=n:
           break
        start=max(end-overlap,start+1)
    return chunks


# ── 第 3 步：向量化（embedding）────────────────────────────────────────
_model = None   # 惰性加载：模型只下载/加载一次


def _get_model():
    global _model
    if _model is None:
        _model = TextEmbedding(EMBED_MODEL)
    return _model


def embed(texts: list[str]) -> np.ndarray:
    """把文本列表批量转成向量矩阵（形状 = [条数, 512]）。

    向量的意义：语义相近的文本 → 空间中的向量距离相近。
    所以"检索相似段落" = "找距离最近的向量"。
    """
    model = _get_model()
    # TODO 3: 用 model.encode(texts) 批量向量化
    #   返回 numpy 矩阵；建议 normalize_embeddings=True（归一化后点积=余弦相似度）
    vecs=  np.vstack(list(model.embed(texts,normalize_embeddings=True)))
    vecs = vecs/np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs.astype(np.float32)


# ── 第 4 步：手写向量库 ────────────────────────────────────────────────
class MiniVectorStore:
    """手写的向量检索：存储 + 余弦相似度 + top-k。

    工业向量库（Chroma/Milvus）的核心就是这个——外加 HNSW 等索引结构
    让"百万级向量的检索"不用暴力扫全表。百条规模暴力扫描完全够用。
    """

    def __init__(self) -> None:
        self.records: list[dict] = []   # 每条 {"vector": np.array, "text": str, "source": str}

    def add(self, items: list[dict], vectors: np.ndarray) -> None:
        """items 与 vectors 一一对应入库"""
        # TODO 4: 把每条 {vector, text, source} 存入 self.records
        if len(items)!=len(vectors):
            raise ValueError(f"items数量{len(items)} 与vectors数量{len(vectors)}不一致 ")
        for item ,vec in zip(items, vectors):
            self.records.append({
                "vector": np.asarray(vec, dtype=np.float32),
                "text": item["text"],
                "source": item["source"],
            })

    def search(self, query_vec: np.ndarray, top_k: int = 3) -> list[dict]:
        """余弦相似度 top-k 检索。返回按相似度降序的 [{text, source, score}]"""
        # TODO 5: 对每条记录计算余弦相似度，取 top_k 返回
        #   提示：若向量已归一化，余弦相似度 = 两个向量的点积（np.dot）
        #   排序：score 降序；每条附带 score 便于观察
        if not self.records:
            return []
        q = np.asarray(query_vec, dtype=np.float32).ravel()
        q = q / np.linalg.norm(q)
        matrix = np.stack([r["vector"] for r in self.records])
        matrix = matrix / np.linalg.norm(matrix, axis=1, keepdims=True)
        scores = matrix @ q
        k = min(top_k, len(scores))
        idx = np.argsort(scores)[::-1][:k]

        return [{
        "text": self.records[i]["text"],
        "source": self.records[i]["source"],
        "score": float(scores[i]),
        } for i in idx]


# ── 第 5 步：检索验证 ──────────────────────────────────────────────────
def main() -> None:
    print("① 加载语料……")
    corpus = load_corpus(NOTES_DIR)
    corpus = [d for d in corpus if "WEEK2_PLAN" not in d["source"]]
    print(f"   {len(corpus)} 个文件")

    print("② 分块……")
    chunks = []
    for doc in corpus:
        for c in chunk_text(doc["text"]):
            chunks.append({"text": c, "source": doc["source"]})
    print(f"   共 {len(chunks)} 个块")

    print("③ 向量化（首次运行会下载模型 ~100MB）……")
    vectors = embed([c["text"] for c in chunks])
    print(f"   向量矩阵形状: {vectors.shape}")

    print("④ 入库……")
    store = MiniVectorStore()
    store.add(chunks, vectors)

    print("⑤ 检索验证……")
    # query = "trim 的铁三角是什么？"
    query = "SSE 和普通 JSON 响应的区别？"
    q_vec = embed([query])[0]
    hits = store.search(q_vec, top_k=3)
    print(f"\n查询: {query}\nTop-3 结果：")
    for h in hits:
        print(f"  [{h['score']:.3f}] {h['source']}")
        # print(f"      {h['text'][:100].replace(chr(10), ' ')}……")
        print(f"      {h['text']}")

    # ✅ 验收：top-3 中应出现 2026-12-18-d6.md（铁三角所在笔记）
    # 进阶实验（写进笔记）：
    #   - 换 query："原子组裁剪" / "embedding 模型怎么选" / "道岔是什么比喻" → 观察命中
    #   - 调 chunk_text 的 size/overlap → 观察块数量与命中质量的变化
    #   - 给 query 加 bge 推荐前缀"为这个句子生成表示以用于检索相关文章：" → 对比分数


if __name__ == "__main__":
    main()
