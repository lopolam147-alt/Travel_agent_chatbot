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
    
    
def get_personalized_hotspots(user_interests: list, travel_style: str) -> list:
    """
    Ranks and returns hot spots based on user interests and travel style.
    """
    # Master database of hot spots with category and style tags
    master_hotspots = [
        {
            "id": "spot_1",
            "name": "Alpine Ridge Hiking Trail",
            "category": "adventure",
            "style": "budget",
            "description": "Breathtaking mountain trails with free public access points and stunning valley views.",
            "rating": 4.8,
            "image": "🏔️"
        },
        {
            "id": "spot_2",
            "name": "Skyline Luxury Rooftop Lounge",
            "category": "nightlife",
            "style": "luxury",
            "description": "Exclusive craft cocktails and panoramic city views reserved for high-end experiences.",
            "rating": 4.9,
            "image": "🍸"
        },
        {
            "id": "spot_3",
            "name": "Historic Old Town Museum & Walk",
            "category": "culture",
            "style": "budget",
            "description": "Immerse yourself in centuries of local heritage with affordable guided walking paths.",
            "rating": 4.6,
            "image": "🏛️"
        },
        {
            "id": "spot_4",
            "name": "Hidden Cove Beach & Snorkeling",
            "category": "beach",
            "style": "budget",
            "description": "Crystal clear waters ideal for a relaxing day out in nature without expensive resort fees.",
            "rating": 4.7,
            "image": "🏖️"
        },
        {
            "id": "spot_5",
            "name": "Gourmet Michelin-Star Tasting Room",
            "category": "restaurant",
            "style": "luxury",
            "description": "World-class culinary masterpieces curated by top international chefs.",
            "rating": 4.9,
            "image": "🍽️"
        },
        {
            "id": "spot_6",
            "name": "Botanical Zen Gardens",
            "category": "park",
            "style": "budget",
            "description": "Peaceful green sanctuaries perfect for unwinding and quiet reflection.",
            "rating": 4.5,
            "image": "🌿"
        }
    ]

    scored_spots = []
    for spot in master_hotspots:
        score = 0
        # Match score calculation based on user profile
        if spot["category"] in user_interests:
            score += 50
        if spot["style"] == travel_style:
            score += 30
        
        # Base baseline score so everything appears even with minor mismatches
        score += 10
        spot["match_score"] = score
        scored_spots.append(spot)

    # Sort descending so the highest matching spots appear first
    scored_spots.sort(key=lambda x: x["match_score"], reverse=True)
    return scored_spots

if __name__ == "__main__":
    if "--rebuild" in sys.argv:
        n = rebuild()
        print(f"✅ Successfully rebuilt KB with {n} records")