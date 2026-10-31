"""Local knowledge base backed by ChromaDB."""
from __future__ import annotations
import json
import sys
from pathlib import Path
import chromadb
from chromadb.utils import embedding_functions

from config import KB_PATH, KB_COLLECTION, KB_TOP_K

_DATA = Path(KB_PATH)
_STORE = Path(".chroma")

_client = None
_ef = None

def _get_collection():
    global _client, _ef
    if _client is None:
        _client = chromadb.PersistentClient(path=str(_STORE))
        # 多语言向量模型
        _ef = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="paraphrase-multilingual-MiniLM-L12-v2"
        )
    return _client.get_or_create_collection(
        name=KB_COLLECTION,
        embedding_function=_ef,
        metadata={"hnsw:space": "cosine"},
    )

def _load_records():
    if not _DATA.exists():
        return []
    records = []
    for i, line in enumerate(_DATA.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line: continue
        try:
            obj = json.loads(line)
            records.append({
                "id": obj.get("id") or f"doc-{i}",
                "text": obj["text"],
                "source": obj.get("source", "internal"),
                "updated": obj.get("updated", ""),
                "lang": obj.get("lang", "en"),
            })
        except json.JSONDecodeError:
            continue
    return records

def rebuild() -> int:
    col = _get_collection()
    existing = col.get()
    if existing["ids"]:
        col.delete(ids=existing["ids"])
    records = _load_records()
    if not records:
        return 0
    col.add(
        ids=[r["id"] for r in records],
        documents=[r["text"] for r in records],
        metadatas=[{"source": r["source"], "updated": r["updated"], "lang": r["lang"]} for r in records],
    )
    return len(records)

def search_knowledge_base(query: str, k: int = KB_TOP_K, lang: str = None) -> dict:
    if not query or not query.strip():
        return {"error": "Empty query"}
    try:
        col = _get_collection()
        if col.count() == 0:
            return {"error": "Knowledge base is empty. Run `python kb.py --rebuild` first."}
        where_clause = {"lang": lang} if lang else None
        res = col.query(query_texts=[query], n_results=k, where=where_clause)
    except Exception as exc:
        return {"error": f"KB query failed: {exc}"}
        
    hits = []
    docs = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    dists = res.get("distances", [[]])[0]
    for doc, meta, dist in zip(docs, metas, dists):
        hits.append({
            "text": doc,
            "source": meta.get("source"),
            "updated": meta.get("updated"),
            "lang": meta.get("lang"),
            "score": round(1 - dist, 4),
        })
    return {"count": len(hits), "hits": hits}

if __name__ == "__main__":
    if "--rebuild" in sys.argv:
        n = rebuild()
        print(f"✅ Successfully rebuilt KB with {n} records")