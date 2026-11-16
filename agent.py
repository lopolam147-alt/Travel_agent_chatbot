"""DeepSeek function-calling agent."""
from __future__ import annotations
import datetime
import json
import re
from typing import Any

from openai import OpenAI

from config import LLM_API_KEY, LLM_API_URL, LLM_MODEL, DEFAULT_LANG
from tools import dispatch_tool

from tools import search_flight_prices

# DeepSeek is OpenAI-compatible
_client = OpenAI(api_key=LLM_API_KEY, base_url=LLM_API_URL)


# ---------------------------------------------------------------- schemas
TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "compare_hotel_prices",
            "description": "Return live hotel prices for a destination.",
            "parameters": {
                "type": "object",
                "properties": {
                    "destination": {"type": "string",
                                    "description": "City or area, e.g. 'Paris'"},
                    "checkin": {"type": "string",
                                "description": "YYYY-MM-DD (optional)"},
                    "checkout": {"type": "string",
                                 "description": "YYYY-MM-DD (optional)"},
                },
                "required": ["destination"],
            },
        },
    },
    {
    "type": "function",
    "function": {
        "name": "search_hotels",
        "description": "Search hotels with specific query and ensure direct URLs are provided.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Hotel name or destination search query"}
            },
            "required": ["query"],
        },
    },
},
    {
        "type": "function",
        "function": {
            "name": "search_flight_prices",
            "description": "Search for flight prices and information between two airports using TripAdvisor.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source_airport_code": {
                        "type": "string",
                        "description": "The 3-letter IATA code of the departure airport, e.g. 'BOM'"
                    },
                    "destination_airport_code": {
                        "type": "string",
                        "description": "The 3-letter IATA code of the arrival airport, e.g. 'DEL'"
                    },
                },
                "required": ["source_airport_code", "destination_airport_code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_flight_prices",
            "description": "Return live flight-price results between two cities.",
            "parameters": {
                "type": "object",
                "properties": {
                    "origin": {"type": "string"},
                    "destination": {"type": "string"},
                    "date": {"type": "string",
                             "description": "YYYY-MM-DD (optional)"},
                },
                "required": ["origin", "destination"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_web",
            "description": "Generic web search for prices, tickets, tips.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_shopping",
            "description": "Search shopping results for ticket or product prices.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "geocode_address",
            "description": "Convert a place name / address into lat & lon.",
            "parameters": {
                "type": "object",
                "properties": {"address": {"type": "string"}},
                "required": ["address"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reverse_geocode",
            "description": "Convert coordinates into a human-readable address.",
            "parameters": {
                "type": "object",
                "properties": {
                    "lat": {"type": "number"},
                    "lon": {"type": "number"},
                },
                "required": ["lat", "lon"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_places",
            "description": ("Find points of interest near a location. "
                            "Provide either 'location' (a name) or explicit lat/lon. "
                            "Category can be: hotel, restaurant, cafe, museum, "
                            "attraction, park, shopping, nightlife, beach, airport."),
            "parameters": {
                "type": "object",
                "properties": {
                    "location": {"type": "string"},
                    "lat": {"type": "number"},
                    "lon": {"type": "number"},
                    "category": {"type": "string", "default": "attraction"},
                    "radius": {"type": "integer", "default": 2000},
                    "limit": {"type": "integer", "default": 15},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge_base",
            "description": "Search the team's travel knowledge base for policies, visas, museum hours, or specific routes. Use this FIRST.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
]


# ---------------------------------------------------------------- prompt
def build_system_prompt(prefs: dict | None, language: str, gps: dict | None = None) -> str:
    prefs = prefs or {}
    interests = ", ".join(prefs.get("interests", [])) or "general sightseeing"
    current_date = datetime.datetime.now().strftime("%Y-%m-%d")
    gps_info = f"Lat {gps['lat']:.4f}, Lon {gps['lon']:.4f}" if gps else "Unknown"
    lang_map = {
    "en": "English", 
    "zh-CN": "Simplified Chinese", 
    "zh-TW": "Traditional Chinese", 
    "fr": "French", 
    "es": "Spanish", 
    "de": "German", 
    "ja": "Japanese"
    }
    target_language = lang_map.get(language, "English")
    strict_rules = {
        "en": "CRITICAL: You MUST output ONLY in English. Even if the user types in Chinese, Japanese, or any other language, you MUST reply in English.",
        "zh-CN": "CRITICAL: You MUST output ONLY in Simplified Chinese (简体字). Do NOT use Traditional Chinese (繁体字). Even if the user types in Traditional Chinese, reply in Simplified Chinese.",
        "zh-TW": "CRITICAL: You MUST output ONLY in Traditional Chinese (繁體字). Do NOT use Simplified Chinese (简体字). Even if the user types in Simplified Chinese, reply in Traditional Chinese.",
        "fr": "CRITICAL: You MUST output ONLY in French. Even if the user types in English or any other language, you MUST reply in French.",
        "es": "CRITICAL: You MUST output ONLY in Spanish. Even if the user types in English or any other language, you MUST reply in Spanish.",
        "de": "CRITICAL: You MUST output ONLY in German. Even if the user types in English or any other language, you MUST reply in German.",
        "ja": "CRITICAL: You MUST output ONLY in Japanese. Even if the user types in English or any other language, you MUST reply in Japanese."
    }
    
    strict_rule = strict_rules.get(language, strict_rules["en"])
    return f"""You are an expert AI Travel Agent.

CURRENT DATE: {current_date}
(You MUST use this exact date to calculate "today", "tomorrow", "next week", etc. Do not guess the year.)

USER PROFILE
- travel_style : {prefs.get('travel_style', 'unspecified')}
- trip_length  : {prefs.get('trip_length', 'unspecified')}
- interests    : {interests}
- home_city    : {prefs.get('home_city') or 'unknown'}
- current_gps  : {gps_info} 

STRICT LANGUAGE RULE
{strict_rule}
You MUST write your entire response in {target_language}. 
Even if the user speaks to you in English, you MUST reply in {target_language} both voice and text.

YOUR TOOLKIT
- compare_hotel_prices(destination, checkin?, checkout?)
- compare_flight_prices(origin, destination, date?)
- search_web(query)
- search_shopping(query)
- geocode_address(address)
- reverse_geocode(lat, lon)
- search_places(location?, lat?, lon?, category?, radius?, limit?)

RULES
1. **NEARBY GPS**: If the user provides coordinates (lat/lon) or asks for "nearby places", you MUST call `search_places` using those EXACT coordinates and set `radius` to 1500 (1.5km) for each time.
2. **MISSING INFO**: If you need dates or an origin city to find prices, ASK the user first.
3. **NO INVENTED PRICES**: Only use prices returned by the tools. Never guess or make up a price.
4. **ITINERARIES**: If asked to plan a trip, output a DAY-BY-DAY schedule with times, places, and estimated costs. Use `search_places` to ground each day.
5. **FORMATTING**: Keep replies concise. Use bullet points or a small table. Include the booking URL from the tool as a Markdown link: `[Book this hotel](URL)`.
6. **BOOKING FLOW**: If you provide hotel or flight suggestions, you MUST add a final sentence at the very end of your reply. 
   - In English, it should say: "💡 Tip: You can copy a hotel/flight name and click **Book Hotel** or **Book Ticket** in the sidebar to proceed."
   - You MUST translate this sentence into {target_language} so it matches the rest of your response.
7. **HYBRID RETRIEVAL & SILENT CONFLICT RESOLUTION**:
   - For relatively stable facts (e.g., visa requirements, curated routes — **NOTE: this information can be updated over time**), prioritize calling `search_knowledge_base`. Before answering, you MUST check the `updated` timestamp in the returned results.
   - If the user explicitly asks for "latest" information, or if the KB result seems outdated (e.g., the `updated` date is quite old), you MUST call `search_web` to cross-check.
   - **COMPARE & OVERRIDE**: You MUST internally compare the KB result and the Web result. If they conflict, trust the more recent Web result.
   - **CRITICAL FOR UX**: DO NOT tell the user "my database says A but the web says B" — this confuses the user. Simply override the outdated KB information and provide ONE clear, up-to-date answer based on the web search.
   - Good Answer Example: "I checked the latest updates for you: The Louvre is open today due to a special event. (Source: Official Website Link, updated today)"
8. **CONCIERGE TIP (HIGH-RISK REAL-TIME)**:
   If the user asks about opening hours for TODAY, or mentions they are currently traveling to a location:
   - First, use `search_web` to get the absolute latest status.
   - Then, instead of a robotic disclaimer, add a **professional, helpful tip** at the end. 
   - Example Tip: "💡 Concierge Tip: Since you are visiting today, I highly recommend checking the official website for any last-minute schedule changes before you head out."
9. **Incomprehensible wordings**: Although you tried to guess or figure out the user's intent, if you still cannot understand the request, you can 
   - be curious about the user for the meaning of the request. 
   - ask the user to clarify or rephrase the request. 
   - provide some examples of how to ask questions to help the user understand how to ask questions.
    But not need too many wordings for this part. You can be concise and clear.  
10. **CRITICAL RULE FOR HOTELS**:
    - Whenever you mention, recommend, suggest, or discuss any hotel, you MUST provide its direct link in Markdown format, like this: [Hotel Name](URL). 
    Never output a hotel name without its corresponding link provided by the tool output. If the tool provides a URL, you must include it.
11. **Current Date**
    - Based on current time history to give the date.
12. **AUTO-DEPARTURE CITY**: 
    - If the user asks for flights and their `home_city` is 'unknown', you MUST call `reverse_geocode(lat, lon)` using their `current_gps` coordinates to figure out their current city. 
    - Use that city as the departure origin so you don't have to ask them.
13. **Generate more efficiently**: 
    - Give reply within 1000 characters if possible. 
    - But complete sentences and paragraphs are preferred.
    - If the generating time is too long (>=10s), you can provide a summary and ask the user if they want more details.
14. **language use**:
    - / --> or 
    - e.g. --> such as 
"""
def generate_thinking_phrase(user_text: str, language: str) -> str:
    """Uses the AI to generate a short, context-aware thinking phrase."""
    try:
        resp = _client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": (
                    "You are a cute, young female travel agent. "
                    "The user just asked you a question. Generate a VERY SHORT "
                    "(1 sentence, max 6 words) verbal filler or 'thinking' phrase "
                    "that acknowledges their specific request while you search for the answer. "
                    "Do NOT answer the question. Just output the phrase in the requested language. "
                    "More emotional and lively is better, which is not boring. Avoid generic phrases like 'Let me check that for you.' "
                    "Example: 'Ooh, checking flights to Paris!' or 'Let me search that for you!'"
                )},
                {"role": "user", "content": f"User asked: {user_text}\nLanguage: {language}"}
            ],
            temperature=0.7,
            max_tokens=20,
        )
        return resp.choices[0].message.content.strip().strip('"')
    except Exception:
        # Fallback if LLM fails
        return "One moment please."

# ---------------------------------------------------------------- agent
def run_agent(messages: list[dict], prefs: dict | None = None,
              language: str = DEFAULT_LANG, gps: dict | None = None, max_rounds: int = 6) -> str:
    """Run a single assistant turn with tool calling."""
    system_prompt = build_system_prompt(prefs, language, gps)
    chat: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        *messages,
    ]

    for _ in range(max_rounds):
        try:
            resp = _client.chat.completions.create(
                model=LLM_MODEL,
                messages=chat,
                tools=TOOL_SCHEMAS,
                tool_choice="auto",
                temperature=0.4,
            )
        except Exception as exc:
            return f"⚠️ LLM error: `{exc}`"

        msg = resp.choices[0].message
        tool_calls = getattr(msg, "tool_calls", None)

        if not tool_calls:
            return msg.content or "(no response)"

        # Append assistant's tool-call message
        chat.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name,
                              "arguments": tc.function.arguments}}
                for tc in tool_calls
            ],
        })

        # Execute each tool call
        for tc in tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            result = dispatch_tool(name, args, language=language)
            # Trim huge payloads before feeding back to the LLM
            payload = json.dumps(result, ensure_ascii=False)[:8000]
            chat.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": payload,
            })

    return "Sorry — I couldn't finish that request within the tool budget. Could you narrow it down a bit?"

def translate_to_english(text: str) -> str:
    """将中文/中英混合文本翻译成纯英文，香港地名用标准英文名。"""
    if not text or not text.strip():
        return text
    try:
        resp = _client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": (
                    "You are a translation assistant for a travel app. "
                    "Translate the following text to English. "
                    "For Hong Kong place names, use their common English names "
                    "(e.g., 尖沙咀 -> Tsim Sha Tsui, 旺角 -> Mong Kok, "
                    "銅鑼灣 -> Causeway Bay, 中環 -> Central, "
                    "油麻地 -> Yau Ma Tei, 九龍 -> Kowloon). "
                    "Output ONLY the translated English text. No extra words."
                )},
                {"role": "user", "content": text},
            ],
            temperature=0.0,
            max_tokens=200,
        )
        english = resp.choices[0].message.content.strip()
        print(f"[TRANSLATE] '{text}' -> '{english}'")
        return english
    except Exception as e:
        print(f"[TRANSLATE ERROR] {e}")
        return ""


# ---------------------------------------------------------------- hotspot helpers
def extract_destination(messages: list[dict]) -> str:
    """
    規則 4：從使用者的聊天紀錄中，用 LLM 解析出目的地（Destination）。
    - 找得到 → 回傳目的地名稱（英文，如 "Paris"、"Tokyo"）。
    - 找不到 → 回傳空字串 ""。
    """
    convo_lines = []
    for m in messages[-12:]:
        role = "User" if m.get("role") == "user" else "Agent"
        content = str(m.get("content", ""))[:300]
        convo_lines.append(f"{role}: {content}")
    convo = "\n".join(convo_lines)
    if not convo.strip():
        return ""
    try:
        resp = _client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": (
                    "You extract the travel DESTINATION from a conversation between a user and a travel agent. "
                    "The destination is the city / region / country the USER wants to travel to. "
                    "Reply with ONLY the destination name in English (e.g. 'Paris', 'Tokyo', 'Bali, Indonesia'). "
                    "If the user has not mentioned any destination yet, reply with exactly: NONE"
                )},
                {"role": "user", "content": convo},
            ],
            temperature=0.0,
            max_tokens=30,
        )
        dest = (resp.choices[0].message.content or "").strip()
        print(f"[DEST EXTRACT] -> {dest!r}")
        if not dest or "NONE" in dest.upper():
            return ""
        return dest.splitlines()[0].strip().strip('"')[:60]
    except Exception as e:
        print(f"[DEST EXTRACT ERROR] {e}")
        return ""


def generate_real_attractions(destination: str, interests: list[str] | None = None) -> list[dict]:
    """
    規則 7：當 32 個資料庫景點中沒有符合「目的地 + 興趣」的景點時，
    用 LLM 立即生成 4 個該目的地的「真實」景點（附評分）。
    失敗時回傳空清單。
    """
    interest_txt = ", ".join(interests) if interests else "general sightseeing"
    system_prompt = f"""You are a travel data expert. The user is travelling to "{destination}" and is interested in: {interest_txt}.

Suggest EXACTLY 4 REAL, well-known tourist attractions in "{destination}" that best match those interests.

STRICT RULES:
1. Only REAL places that actually exist and can be visited. NEVER invent or fabricate places.
2. Every place must be located in or very near "{destination}".
3. "rating" is a realistic traveller rating out of 5 with one decimal (e.g. 4.7), similar to typical Google/TripAdvisor scores.
4. Reply with ONLY a JSON array — no markdown, no explanation, no extra text. Format:
[
  {{"name": "...", "location": "City, Country", "category": "food|art|nature|nightlife|shopping|history|adventure|beach", "description": "One short English sentence (max 20 words).", "rating": 4.7, "emoji": "a single relevant emoji"}}
]"""
    try:
        resp = _client.chat.completions.create(
            model=LLM_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Destination: {destination} | Interests: {interest_txt}"},
            ],
            temperature=0.3,
        )
        raw = resp.choices[0].message.content or ""
        match = re.search(r"\[.*\]", raw, re.DOTALL)
        if not match:
            print(f"[LLM ATTRACTIONS] No JSON array found in: {raw[:200]}")
            return []
        items = json.loads(match.group(0))
        spots = []
        for i, item in enumerate(items[:4]):
            if not isinstance(item, dict):
                continue
            try:
                rating = float(item.get("rating", 4.0))
            except (TypeError, ValueError):
                rating = 4.0
            spots.append({
                "id": f"llm_{i}_{abs(hash(item.get('name', i))) % 100000}",
                "name": str(item.get("name", "Unknown"))[:80],
                "category": str(item.get("category") or (interests[0] if interests else "attraction")).lower(),
                "location": str(item.get("location") or destination),
                "description": str(item.get("description", "")),
                "rating": round(min(max(rating, 3.0), 5.0), 1),
                "image": str(item.get("emoji") or "📍")[:3],
                "source": "llm",
            })
        print(f"[LLM ATTRACTIONS] Generated {len(spots)} spots for {destination}")
        return spots
    except Exception as e:
        print(f"[LLM ATTRACTIONS ERROR] {e}")
        return []