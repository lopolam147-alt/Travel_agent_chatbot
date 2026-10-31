"""Centralised configuration loader."""
import os
from dotenv import load_dotenv

load_dotenv()

TRIPADVISOR_API_KEY = os.getenv("TRIPADVISOR_API_KEY")
TRIPADVISOR_API_HOST = os.getenv("TRIPADVISOR_API_HOST")

def _bool(key: str, default: bool = False) -> bool:
    return os.getenv(key, str(default)).lower() in ("1", "true", "yes", "on")


# --- Serper ---
USE_WEB_SEARCH  = _bool("USE_WEB_SEARCH", True)
SEARCH_API_URL  = os.getenv("SEARCH_API_URL", "https://google.serper.dev")
SEARCH_API_KEY  = os.getenv("SEARCH_API_KEY", "")
SEARCH_TIMEOUT  = int(os.getenv("SEARCH_TIMEOUT", "8"))

# --- DeepSeek ---
USE_LLM_NORMALISER = _bool("USE_LLM_NORMALISER", True)
LLM_API_URL = os.getenv("LLM_API_URL", "https://api.deepseek.com")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL   = os.getenv("LLM_MODEL", "deepseek-chat")

# --- Geoapify ---
GEOAPIFY_API_KEY = os.getenv("GEOAPIFY_API_KEY", "")
GEOAPIFY_API_URL = os.getenv("GEOAPIFY_API_URL", "https://api.geoapify.com/v2/places")

# --- Nominatim ---
USE_NOMINATIM = _bool("USE_NOMINATIM", True)

# --- Misc ---
DEFAULT_LANG = os.getenv("DEFAULT_LANG", "en")
USE_GOOGLE_MAPS = _bool("USE_GOOGLE_MAPS", False)
GOOGLE_MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "")

# --- Geoapify categories (used by the agent) ---
CATEGORY_MAP = {
    "hotel":        "accommodation.hotel",
    "hostel":       "accommodation.hostel",
    "restaurant":   "catering.restaurant",
    "cafe":         "catering.cafe",
    "bar":          "catering.bar",
    "museum":       "entertainment.museum",
    "attraction":   "tourism.attraction",
    "sights":       "tourism.sights",
    "park":         "leisure.park",
    "shopping":     "commercial.shopping_mall",
    "nightlife":    "catering.bar,entertainment.nightclub",
    "beach":        "beach",
    "airport":      "airport",
    "train":        "public_transport.train",
}

# --- Knowledge Base ---
KB_PATH       = os.getenv("KB_PATH", "data/kb.jsonl")
KB_COLLECTION = os.getenv("KB_COLLECTION", "travel_kb")
KB_TOP_K      = int(os.getenv("KB_TOP_K", "3"))