# TripMate — Travel Agent Chatbot

## Comp4431 (Fri) Group 9
Lo Po Lam (25016492d) 
Leung Ka Hin (24077074d) 
Chong Tsun Ming (25036186d) 
Chow Wai Cho (24077493d)

Streamlit travel assistant that plans trips, compares hotels and flights, and recommends real attractions from your profile and chat. The agent uses DeepSeek with live tools (TripAdvisor, Serper, Geoapify), a local Chroma knowledge base, and optional voice.

## Features

- **Accounts and guest mode.** Register or log in, or continue as a guest. Logged-in users are restored from the `uid` query parameter. Passwords are stored as SHA-256 hashes in `data/users.json`.
- **Travel profile.** Travel style (budget, comfort, luxury), typical trip length, interests, and home city. Profiles are saved for logged-in users and passed into the agent prompt.
- **Hotspot page.** After preferences are set, the home page shows four attractions:
  - No chat yet, with interests: highest-rated spots from the built-in catalogue (32 real places, 4 per interest).
  - No chat yet, without interests: four random global spots.
  - Chat mentions a destination: top-rated catalogue matches for that place and your interests.
  - Destination is outside the catalogue: DeepSeek generates four real attractions.
  - “Ask Chatbot About This” opens the chat with that place already queued.
- **Chat agent.** DeepSeek function calling (up to 6 tool rounds) for hotels, flights, nearby places, itineraries, and general travel questions. Replies follow the selected language. Prices come from tools, not invented values. Hotel names are returned with booking links.
- **Map and GPS.** Search a place or click the map (Folium) to pin a location. The GPS button asks the browser for coordinates. Logged-in pins are saved on the user record. Nearby search uses those coordinates.
- **Voice.** Optional Edge TTS playback (a short thinking phrase plays while the agent works, plus a per-message play button) and microphone input via Google speech recognition. English mode tries Cantonese and Chinese first, then English, and translates the transcript to English. Hong Kong place-name aliases are corrected before that translation.
- **Animated avatar.** Sidebar portrait switches between idle, listening, and speaking.
- **Chat history.** Logged-in conversations are written to `data/chat_history/{uid}_history.json` (debounced so unchanged messages are not rewritten). Guests are not saved. Clear Chat History resets the file to the welcome message. The folder sits under `data/`, which is gitignored, so transcripts stay on disk and out of the repo listing.

Supported UI languages: English, Simplified Chinese, Traditional Chinese, French, Spanish, and German.

## Project layout

| File | Role |
| --- | --- |
| `app.py` | Streamlit UI: start, login, register, preferences, hotspot, and chat |
| `agent.py` | DeepSeek agent, system prompt, tool schemas, destination extraction, generated attractions |
| `tools.py` | Serper, TripAdvisor, Geoapify, and Nominatim wrappers, plus the tool dispatcher |
| `kb.py` | Chroma knowledge base and the 32-place attraction catalogue |
| `auth.py` | Register, login, profile, and GPS persistence |
| `voice.py` | Edge TTS and speech-to-text |
| `config.py` | Environment variables and Geoapify category map |
| `static/` | Logo and avatar images |
| `.env.example` | Template for API keys and settings |

## Setup

Python 3.10 or newer.

```bash
pip install -r requirements.txt
copy .env.example .env
```

Fill `.env` with your own keys. `.gitignore` excludes `.env`; `.env.example` stays in the repo as the template. Variables the app reads:

| Variable | Used for |
| --- | --- |
| `LLM_API_URL`, `LLM_API_KEY`, `LLM_MODEL` | DeepSeek (OpenAI-compatible). Default model `deepseek-chat` |
| `SEARCH_API_URL`, `SEARCH_API_KEY` | Serper web and shopping search |
| `GEOAPIFY_API_KEY`, `GEOAPIFY_API_URL` | Geocoding and nearby places |
| `TRIPADVISOR_API_KEY`, `TRIPADVISOR_API_HOST` | Hotel and flight search (RapidAPI) |
| `USE_NOMINATIM` | Free geocode fallback when Geoapify fails |
| `DEFAULT_LANG` | Starting language (default `en`) |
| `KB_PATH`, `KB_COLLECTION`, `KB_TOP_K` | Knowledge base file, Chroma collection, and hit count |

`data/` and `.chroma/` are gitignored, so they are created on your machine:

1. Put knowledge-base records in `data/kb.jsonl` (one JSON object per line: `id`, `text`, and optional `source`, `updated`, `lang`).
2. Build the vector index:

```bash
python kb.py --rebuild
```

The index uses Chroma with `paraphrase-multilingual-MiniLM-L12-v2`. If the collection is empty, `search_knowledge_base` tells the agent to rebuild.

## Run

```bash
python -m streamlit run app.py
```

Pages, in order: start → login or guest → preferences → hotspot home → chat.

Sidebar shortcuts on the chat page: Nearby Places, Plan Itinerary, Book and Compare Hotels, Book and Compare Flight Tickets, Clear Chat History, Back to Background Page, and Log Out.

## What the agent can call

| Tool | Source |
| --- | --- |
| `compare_hotel_prices`, `search_hotels` | TripAdvisor hotel search |
| `search_flight_prices` | TripAdvisor flights (IATA codes, one-way, economy) |
| `compare_flight_prices` | Serper web search for flight results |
| `search_web`, `search_shopping` | Serper |
| `search_places` | Geoapify places (name or lat/lon; categories such as hotel, restaurant, museum, attraction) |
| `geocode_address` | Geoapify, then Nominatim |
| `reverse_geocode` | Geoapify |
| `search_knowledge_base` | Local Chroma index |

Stable facts (visas, curated routes) are meant to come from the knowledge base first. If the user asks for the latest information, or a KB hit looks old, the agent is instructed to check the web and answer with the newer result only.

## Local files (not in git)

`.gitignore` keeps these out of the repository:

- `.env` — API keys. `.env.example` is the committed template.
- `.venv/` and `venv/`
- `__pycache__/` and `*.pyc`
- `data/` — `users.json`, `kb.jsonl`, and `chat_history/` (`{uid}_history.json`, `guest_history.json`)
- `.chroma/` — vector index
- `*_history.json` — any chat transcript left in the project root
- `.vscode/`
