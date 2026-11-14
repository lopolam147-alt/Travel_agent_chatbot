"""Local knowledge base backed by ChromaDB."""
from __future__ import annotations
import json
import random
import sys
import unicodedata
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
    
    
# ================================================================
# 真實景點資料庫：每個興趣類別 4 個真實存在的景點（8 × 4 = 32）
# rating 為常見旅遊評分（Google / TripAdvisor 風格，滿分 5 分）
# ================================================================
ATTRACTIONS: list[dict] = [
    # ---------------- food（美食） ----------------
    {
        "id": "food_1",
        "name": "Tsukiji Outer Market",
        "category": "food",
        "location": "Tokyo, Japan",
        "description": "Tokyo's legendary seafood market — fresh sushi bowls, grilled skewers and famous tamagoyaki from dawn.",
        "rating": 4.4,
        "image": "🍣",
        "match_keys": ["tokyo", "japan", "tsukiji"],
    },
    {
        "id": "food_2",
        "name": "Mercado de San Miguel",
        "category": "food",
        "location": "Madrid, Spain",
        "description": "A stunning 19th-century iron-and-glass market hall packed with tapas, Iberian ham and vermouth bars.",
        "rating": 4.5,
        "image": "🥘",
        "match_keys": ["madrid", "spain", "san miguel"],
    },
    {
        "id": "food_3",
        "name": "Chelsea Market",
        "category": "food",
        "location": "New York, USA",
        "description": "Iconic food hall inside a former Oreo factory — lobster rolls, fresh pasta and dozens of artisan stalls.",
        "rating": 4.6,
        "image": "🦞",
        "match_keys": ["new york", "nyc", "manhattan", "usa", "united states", "america"],
    },
    {
        "id": "food_4",
        "name": "Borough Market",
        "category": "food",
        "location": "London, UK",
        "description": "London's oldest food market, famous for artisan cheese, fresh oysters and street food from around the world.",
        "rating": 4.6,
        "image": "🧀",
        "match_keys": ["london", "uk", "united kingdom", "england", "britain"],
    },

    # ---------------- art（藝術） ----------------
    {
        "id": "art_1",
        "name": "The Metropolitan Museum of Art",
        "category": "art",
        "location": "New York, USA",
        "description": "One of the world's greatest museums, spanning 5,000 years of art from Egyptian temples to Van Gogh.",
        "rating": 4.8,
        "image": "🏛️",
        "match_keys": ["new york", "nyc", "manhattan", "usa", "united states", "america", "the met"],
    },
    {
        "id": "art_2",
        "name": "Musée du Louvre",
        "category": "art",
        "location": "Paris, France",
        "description": "The world's most-visited museum, home of the Mona Lisa and the Venus de Milo inside a royal palace.",
        "rating": 4.7,
        "image": "🖼️",
        "match_keys": ["paris", "france", "louvre"],
    },
    {
        "id": "art_3",
        "name": "Uffizi Gallery",
        "category": "art",
        "location": "Florence, Italy",
        "description": "Renaissance masterpieces by Botticelli, Leonardo and Michelangelo overlooking the River Arno.",
        "rating": 4.6,
        "image": "🎨",
        "match_keys": ["florence", "firenze", "tuscany", "italy"],
    },
    {
        "id": "art_4",
        "name": "Rijksmuseum",
        "category": "art",
        "location": "Amsterdam, Netherlands",
        "description": "The Dutch national museum, showcasing Rembrandt's Night Watch and Vermeer's golden-age masterpieces.",
        "rating": 4.7,
        "image": "🖌️",
        "match_keys": ["amsterdam", "netherlands", "holland"],
    },

    # ---------------- nature（自然） ----------------
    {
        "id": "nature_1",
        "name": "Banff National Park",
        "category": "nature",
        "location": "Alberta, Canada",
        "description": "Turquoise glacier lakes and Rocky Mountain peaks — Lake Louise and Moraine Lake are postcard-perfect.",
        "rating": 4.9,
        "image": "🏞️",
        "match_keys": ["banff", "alberta", "canada", "rocky mountains", "canadian rockies", "lake louise"],
    },
    {
        "id": "nature_2",
        "name": "Plitvice Lakes National Park",
        "category": "nature",
        "location": "Plitvice, Croatia",
        "description": "Sixteen terraced lakes connected by waterfalls and wooden walkways — Croatia's fairy-tale green paradise.",
        "rating": 4.8,
        "image": "💧",
        "match_keys": ["plitvice", "croatia"],
    },
    {
        "id": "nature_3",
        "name": "Iguazú Falls",
        "category": "nature",
        "location": "Misiones, Argentina",
        "description": "275 thundering cascades in the rainforest — the Devil's Throat is the largest waterfall system on Earth.",
        "rating": 4.8,
        "image": "🌈",
        "match_keys": ["iguazu", "iguacu", "argentina", "brazil", "misiones", "puerto iguazu", "foz do iguacu"],
    },
    {
        "id": "nature_4",
        "name": "Zhangjiajie National Forest Park",
        "category": "nature",
        "location": "Zhangjiajie, China",
        "description": "3,000 sandstone pillars that inspired Avatar's floating mountains, crossed by glass skywalks.",
        "rating": 4.7,
        "image": "⛰️",
        "match_keys": ["zhangjiajie", "china", "hunan", "tianmen"],
    },

    # ---------------- nightlife（夜生活） ----------------
    {
        "id": "nightlife_1",
        "name": "Berghain / Panorama Bar",
        "category": "nightlife",
        "location": "Berlin, Germany",
        "description": "The world's most famous techno temple, inside a former power station — marathon sets until Monday noon.",
        "rating": 4.6,
        "image": "🎧",
        "match_keys": ["berlin", "germany", "berghain"],
    },
    {
        "id": "nightlife_2",
        "name": "Sky Bar at Lebua State Tower",
        "category": "nightlife",
        "location": "Bangkok, Thailand",
        "description": "The glittering 64th-floor rooftop bar from The Hangover Part II, overlooking the Chao Phraya River.",
        "rating": 4.5,
        "image": "🍸",
        "match_keys": ["bangkok", "thailand", "lebua", "state tower", "sathorn", "silom"],
    },
    {
        "id": "nightlife_3",
        "name": "Bourbon Street",
        "category": "nightlife",
        "location": "New Orleans, USA",
        "description": "The neon-lit heart of the French Quarter — jazz clubs, hurricanes and balcony parties all night long.",
        "rating": 4.4,
        "image": "🎷",
        "match_keys": ["new orleans", "louisiana", "usa", "united states", "america", "french quarter"],
    },
    {
        "id": "nightlife_4",
        "name": "Golden Gai (Shinjuku)",
        "category": "nightlife",
        "location": "Tokyo, Japan",
        "description": "Six atmospheric alleys of around 200 tiny six-seat bars in the heart of Shinjuku.",
        "rating": 4.4,
        "image": "🏮",
        "match_keys": ["tokyo", "japan", "shinjuku", "golden gai"],
    },

    # ---------------- shopping（購物） ----------------
    {
        "id": "shopping_1",
        "name": "The Dubai Mall",
        "category": "shopping",
        "location": "Dubai, UAE",
        "description": "One of the world's largest malls — 1,200+ shops, an aquarium, an ice rink and the Burj Khalifa fountain show.",
        "rating": 4.7,
        "image": "🛍️",
        "match_keys": ["dubai", "uae", "united arab emirates"],
    },
    {
        "id": "shopping_2",
        "name": "Chatuchak Weekend Market",
        "category": "shopping",
        "location": "Bangkok, Thailand",
        "description": "One of the world's biggest weekend markets — 15,000 stalls across 27 sections of vintage, craft and street food.",
        "rating": 4.5,
        "image": "🧺",
        "match_keys": ["bangkok", "thailand", "chatuchak", "mo chit"],
    },
    {
        "id": "shopping_3",
        "name": "Grand Bazaar",
        "category": "shopping",
        "location": "Istanbul, Türkiye",
        "description": "One of the oldest and largest covered markets on Earth — 4,000 shops of carpets, lanterns and gold.",
        "rating": 4.4,
        "image": "🕌",
        "match_keys": ["istanbul", "turkey", "turkiye", "türkiye", "kapalicarsi"],
    },
    {
        "id": "shopping_4",
        "name": "Orchard Road",
        "category": "shopping",
        "location": "Singapore",
        "description": "Singapore's premier 2.2 km shopping boulevard, lined with mega-malls from ION Orchard to Paragon.",
        "rating": 4.5,
        "image": "👗",
        "match_keys": ["singapore", "orchard", "orchard road"],
    },

    # ---------------- history（歷史古蹟） ----------------
    {
        "id": "history_1",
        "name": "Colosseum",
        "category": "history",
        "location": "Rome, Italy",
        "description": "The 2,000-year-old amphitheatre where 50,000 Romans once watched gladiator battles.",
        "rating": 4.8,
        "image": "🏟️",
        "match_keys": ["rome", "roma", "italy", "colosseum", "coliseum"],
    },
    {
        "id": "history_2",
        "name": "Machu Picchu",
        "category": "history",
        "location": "Cusco, Peru",
        "description": "The 15th-century Inca citadel perched 2,430 m above sea level, reachable by the classic Inca Trail.",
        "rating": 4.8,
        "image": "🛕",
        "match_keys": ["machu picchu", "cusco", "cuzco", "peru", "inca trail"],
    },
    {
        "id": "history_3",
        "name": "The Great Wall (Mutianyu Section)",
        "category": "history",
        "location": "Beijing, China",
        "description": "The best-restored stretch of the Great Wall, winding over forested ridges with cable-car access.",
        "rating": 4.7,
        "image": "🧱",
        "match_keys": ["beijing", "china", "great wall", "mutianyu", "peking"],
    },
    {
        "id": "history_4",
        "name": "Petra",
        "category": "history",
        "location": "Ma'an, Jordan",
        "description": "The rose-red Nabataean city carved into cliffs, reached on foot through the dramatic Siq canyon.",
        "rating": 4.8,
        "image": "🏜️",
        "match_keys": ["petra", "jordan", "wadi musa", "maan"],
    },

    # ---------------- adventure（冒險） ----------------
    {
        "id": "adventure_1",
        "name": "Queenstown",
        "category": "adventure",
        "location": "Otago, New Zealand",
        "description": "The adventure capital of the world — bungee jumping, skydiving, jet boating and skiing in one town.",
        "rating": 4.7,
        "image": "🪂",
        "match_keys": ["queenstown", "new zealand", "nz", "otago"],
    },
    {
        "id": "adventure_2",
        "name": "Victoria Falls",
        "category": "adventure",
        "location": "Livingstone, Zambia–Zimbabwe",
        "description": "Swim in Devil's Pool on the rim, bungee off the bridge and raft grade-V rapids below the falls.",
        "rating": 4.8,
        "image": "🌊",
        "match_keys": ["victoria falls", "zambia", "zimbabwe", "livingstone", "mosi-oa-tunya"],
    },
    {
        "id": "adventure_3",
        "name": "Interlaken",
        "category": "adventure",
        "location": "Bern, Switzerland",
        "description": "Paraglide over Lakes Thun and Brienz, go canyoning and skydive in front of the Eiger, Mönch and Jungfrau.",
        "rating": 4.6,
        "image": "🚵",
        "match_keys": ["interlaken", "switzerland", "swiss alps", "bern", "berne", "jungfrau"],
    },
    {
        "id": "adventure_4",
        "name": "Grand Canyon National Park",
        "category": "adventure",
        "location": "Arizona, USA",
        "description": "Hike the Bright Angel Trail, raft the Colorado River or take a helicopter over the mile-deep canyon.",
        "rating": 4.9,
        "image": "🌄",
        "match_keys": ["grand canyon", "arizona", "usa", "united states", "america"],
    },

    # ---------------- beach（海灘） ----------------
    {
        "id": "beach_1",
        "name": "Grace Bay Beach",
        "category": "beach",
        "location": "Providenciales, Turks and Caicos",
        "description": "Powder-white sand and impossibly clear turquoise water — regularly ranked the world's best beach.",
        "rating": 4.8,
        "image": "🏖️",
        "match_keys": ["providenciales", "turks and caicos", "grace bay", "caribbean"],
    },
    {
        "id": "beach_2",
        "name": "Baía do Sancho",
        "category": "beach",
        "location": "Fernando de Noronha, Brazil",
        "description": "A hidden cove reached by cliff ladders, with snorkelling among turtles and spinner dolphins.",
        "rating": 4.7,
        "image": "🐠",
        "match_keys": ["fernando de noronha", "noronha", "brazil", "baia do sancho", "baía do sancho", "sancho"],
    },
    {
        "id": "beach_3",
        "name": "Railay Beach",
        "category": "beach",
        "location": "Krabi, Thailand",
        "description": "A boat-only peninsula of limestone karsts — rock climbing by day, fire shows on the beach at night.",
        "rating": 4.6,
        "image": "🌴",
        "match_keys": ["krabi", "railay", "thailand", "ao nang"],
    },
    {
        "id": "beach_4",
        "name": "Bondi Beach",
        "category": "beach",
        "location": "Sydney, Australia",
        "description": "Australia's most iconic surf beach, with the scenic Bondi-to-Coogee coastal walk starting right here.",
        "rating": 4.5,
        "image": "🏄",
        "match_keys": ["sydney", "bondi", "australia", "nsw"],
    },
]


def _norm(text: str) -> str:
    """轉小寫並去除重音符號，方便目的地比對。"""
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return text.lower().strip()


def _destination_matches(spot: dict, dest: str) -> bool:
    """判斷某景點是否符合使用者對話中解析出的目的地（城市或國家層級皆可）。"""
    keys = [_norm(k) for k in spot.get("match_keys", [])]
    keys.append(_norm(spot.get("location", "")))
    return any(k and (k in dest or dest in k) for k in keys)


def recommend_attractions(interests: list, destination: str | None = None, top_n: int = 4) -> list:
    """
    依「使用者選擇的興趣」與「解析出的目的地」篩選景點，
    按評分（rating）由高到低排序，回傳前 top_n 個。

    - 只給興趣：回傳這些興趣中評分最高的前 N 個（規則 6）。
    - 給興趣 + 目的地：回傳符合目的地的最高分前 N 個（規則 5）。
    - 回傳空清單代表資料庫中沒有符合的景點 → 上層應改用 LLM 生成（規則 7）。
    """
    pool = list(ATTRACTIONS)
    if interests:
        pool = [s for s in pool if s.get("category") in interests]
    dest = _norm(destination)
    if dest:
        pool = [s for s in pool if _destination_matches(s, dest)]
    if not pool:
        return []
    pool.sort(key=lambda s: s.get("rating", 0), reverse=True)
    return pool[:top_n]


def random_attractions(top_n: int = 4, seed=None) -> list:
    """規則 3：未對話 / 無目的地時，從 32 個全球真實景點中隨機挑出 top_n 個。"""
    rng = random.Random(seed) if seed is not None else random
    return rng.sample(ATTRACTIONS, min(top_n, len(ATTRACTIONS)))

if __name__ == "__main__":
    if "--rebuild" in sys.argv:
        n = rebuild()
        print(f"✅ Successfully rebuilt KB with {n} records")