"""External API wrappers (Serper, Geoapify, Nominatim)."""
from __future__ import annotations
import time
import urllib.parse
from typing import Any
import requests
from geopy.geocoders import Nominatim
from kb import search_knowledge_base
from datetime import date
from config import (
    SEARCH_API_URL, SEARCH_API_KEY, SEARCH_TIMEOUT,
    GEOAPIFY_API_KEY, GEOAPIFY_API_URL,
    USE_NOMINATIM, DEFAULT_LANG, CATEGORY_MAP, 
    TRIPADVISOR_API_KEY, TRIPADVISOR_API_HOST
)

_geolocator = Nominatim(user_agent="travel_agent_chatbot_v1")
_last_nominatim_call = 0.0


# ---------------------------------------------------------------- helpers
def _post_json(url: str, payload: dict, headers: dict) -> dict:
    try:
        r = requests.post(url, json=payload, headers=headers,
                          timeout=SEARCH_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as exc:  # pragma: no cover
        return {"error": f"{type(exc).__name__}: {exc}"}


def _get_json(url: str, params: dict) -> dict:
    try:
        r = requests.get(url, params=params, timeout=SEARCH_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as exc:  # pragma: no cover
        return {"error": f"{type(exc).__name__}: {exc}"}


def _serper_headers() -> dict:
    return {"X-API-KEY": SEARCH_API_KEY, "Content-Type": "application/json"}


# ---------------------------------------------------------------- Serper
def search_web(query: str, gl: str = "us", hl: str = DEFAULT_LANG) -> dict:
    """Generic web search – returns organic results."""
    if not SEARCH_API_KEY:
        return {"error": "SEARCH_API_KEY not configured"}
    return _post_json(
        f"{SEARCH_API_URL}/search",
        {"q": query, "gl": gl, "hl": hl, "num": 8},
        _serper_headers(),
    )

def search_hotels(query: str) -> list | dict:
    """Search hotels via TripAdvisor and ensure every hotel has a url."""
    url = "https://tripadvisor16.p.rapidapi.com/api/v1/hotels/searchHotels"
    querystring = {"query": query, "pageNumber": "1", "currencyCode": "USD"}
    headers = {
        "x-rapidapi-host": TRIPADVISOR_API_HOST,
        "x-rapidapi-key": TRIPADVISOR_API_KEY
    }
    try:
        response = requests.get(url, headers=headers, params=querystring, timeout=SEARCH_TIMEOUT)
        response.raise_for_status()
        data = response.json()
        
        # 假設 API 回傳結構中包含飯店清單（需根據實際 TripAdvisor 回傳格式調整）
        # 這裡示範安全地提取並補上 url
        hotels_list = data.get("data", []) if isinstance(data, dict) else []
        
        for hotel in hotels_list:
            hotel_name = hotel.get("name", "Hotel")
            if not hotel.get("url"):
                hotel["url"] = f"https://www.tripadvisor.com/Search?q={urllib.parse.quote(hotel_name)}"
                
        return hotels_list
    except Exception as e:
        return {"error": f"Failed to search hotels: {str(e)}"}

def compare_hotel_prices(destination: str, checkin: str = None, checkout: str = None) -> str:
    """
    Search live hotel prices and information for a destination using TripAdvisor.
    """
    url = "https://tripadvisor16.p.rapidapi.com/api/v1/hotels/searchHotels"
    
    # Map parameters based on your TripAdvisor curl command
    querystring = {
        "query": destination,
        "pageNumber": "1",
        "currencyCode": "USD"
    }

    headers = {
        "x-rapidapi-host": TRIPADVISOR_API_HOST,
        "x-rapidapi-key": TRIPADVISOR_API_KEY
    }

    try:
        response = requests.get(url, headers=headers, params=querystring)
        response.raise_for_status()
        data = response.json()
        
        # Return results as a string for the LLM agent to parse
        return str(data)
    except Exception as e:
        return f"Failed to retrieve hotel information: {str(e)}"


def compare_flight_prices(origin: str, destination: str, date: str = "") -> dict:
    """Return live flight prices via generic search (Google Flights results)."""
    q = f"cheap flights from {origin} to {destination}"
    if date:
        q += f" on {date}"
    data = search_web(q, gl="us", hl="en")
    # Extract concise organic results
    return {
        "query": q,
        "results": [
            {"title": r.get("title"), "snippet": r.get("snippet"),
             "link": r.get("link")}
            for r in data.get("organic", [])[:6]
        ] if "organic" in data else data,
    }
    
    
def search_flight_prices(source_airport_code: str, destination_airport_code: str) -> str:
    """
    Search for flight prices and information using the TripAdvisor API.
    """
    url = "https://tripadvisor16.p.rapidapi.com/api/v1/flights/searchFlights"
    
    # Map the parameters from your curl command
    querystring = {
        "sourceAirportCode": source_airport_code,
        "destinationAirportCode": destination_airport_code,
        "itineraryType": "ONE_WAY",
        "sortOrder": "ML_BEST_VALUE",
        "numAdults": "1",
        "numSeniors": "0",
        "classOfService": "ECONOMY",
        "pageNumber": "1",
        "nearby": "yes",
        "nonstop": "yes",
        "currencyCode": "USD",
        "region": "USA"
    }

    headers = {
        "x-rapidapi-host": TRIPADVISOR_API_HOST,
        "x-rapidapi-key": TRIPADVISOR_API_KEY
    }
    
    fallback = _flight_fallback_url(
        source_airport_code, destination_airport_code, date
    )

    try:
        response = requests.get(
            url, headers=headers, params=querystring, timeout=SEARCH_TIMEOUT
        )
        response.raise_for_status()
        data = response.json()

        flights = _extract_records(
            data, ("data", "flights", "itineraries", "results", "items")
        )
        options = [_normalise_flight(f, source_airport_code,
                                     destination_airport_code, date)
                   for f in flights]

        if not options:
            options = [{
                "airline": f"{source_airport_code} -> {destination_airport_code}",
                "price": "",
                "url": fallback,
            }]

        return {
            "query": f"{source_airport_code}->{destination_airport_code}"
                     + (f" on {date}" if date else ""),
            "flights": options,
            "booking_url": fallback,
        }

    except Exception as e:
        return {
            "error": f"Failed to retrieve flight information: {str(e)}",
            "query": f"{source_airport_code}->{destination_airport_code}",
            "flights": [{
                "airline": f"{source_airport_code} -> {destination_airport_code}",
                "price": "",
                "url": fallback,
            }],
            "booking_url": fallback,
        }


def search_shopping(query: str) -> dict:
    """Search for ticket / product prices."""
    if not SEARCH_API_KEY:
        return {"error": "SEARCH_API_KEY not configured"}
    return _post_json(
        f"{SEARCH_API_URL}/shopping",
        {"q": query, "gl": "us", "hl": "en"},
        _serper_headers(),
    )


# ---------------------------------------------------------------- Geoapify
def geoapify_forward_geocode(text: str, lang: str = DEFAULT_LANG) -> dict:
    if not GEOAPIFY_API_KEY:
        return {"error": "GEOAPIFY_API_KEY not configured"}
    data = _get_json(
        "https://api.geoapify.com/v1/geocode/search",
        {"text": text, "lang": lang, "limit": 1,
         "apiKey": GEOAPIFY_API_KEY},
    )
    feats = data.get("features", [])
    if not feats:
        return {"error": f"No result for '{text}'"}
    p = feats[0]["properties"]
    return {"lat": p["lat"], "lon": p["lon"],
            "formatted": p.get("formatted"),
            "city": p.get("city"), "country": p.get("country")}


def geoapify_reverse_geocode(lat: float, lon: float,
                              lang: str = DEFAULT_LANG) -> dict:
    if not GEOAPIFY_API_KEY:
        return {"error": "GEOAPIFY_API_KEY not configured"}
    data = _get_json(
        "https://api.geoapify.com/v1/geocode/reverse",
        {"lat": lat, "lon": lon, "lang": lang,
         "apiKey": GEOAPIFY_API_KEY},
    )
    feats = data.get("features", [])
    if not feats:
        return {"error": "No reverse-geocode result"}
    p = feats[0]["properties"]
    return {"formatted": p.get("formatted"), "city": p.get("city"),
            "country": p.get("country"), "postcode": p.get("postcode")}


def geoapify_places(lat: float, lon: float, category: str = "attraction",
                    radius: int = 2000, limit: int = 15,
                    lang: str = DEFAULT_LANG) -> dict:
    """Return POIs near (lat, lon). `category` may be a friendly key or a raw Geoapify category."""
    if not GEOAPIFY_API_KEY:
        return {"error": "GEOAPIFY_API_KEY not configured"}
    cat = CATEGORY_MAP.get(category.lower(), category)
    data = _get_json(
        GEOAPIFY_API_URL,
        {
            "categories": cat,
            "filter": f"circle:{lon},{lat},{radius}",
            "bias": f"proximity:{lon},{lat}",
            "limit": limit,
            "lang": lang,
            "apiKey": GEOAPIFY_API_KEY,
        },
    )
    features = data.get("features", [])
    places = []
    for f in features:
        p = f["properties"]
        places.append({
            "name": p.get("name") or p.get("address_line1"),
            "address": p.get("address_line2") or p.get("formatted"),
            "lat": p.get("lat"), "lon": p.get("lon"),
            "categories": p.get("categories"),
        })
    return {"count": len(places), "places": places}


# ---------------------------------------------------------------- Nominatim
def nominatim_geocode(address: str, lang: str = DEFAULT_LANG) -> dict:
    """Free fallback geocoder. Enforces 1 req/sec."""
    global _last_nominatim_call
    if not USE_NOMINATIM:
        return {"error": "Nominatim disabled"}
    gap = time.time() - _last_nominatim_call
    if gap < 1.0:
        time.sleep(1.0 - gap)
    try:
        loc = _geolocator.geocode(address, language=lang)
        _last_nominatim_call = time.time()
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}
    if not loc:
        return {"error": f"No Nominatim result for '{address}'"}
    return {"lat": loc.latitude, "lon": loc.longitude,
            "display_name": loc.address}


# ---------------------------------------------------------------- dispatcher
def dispatch_tool(name: str, args: dict[str, Any], language: str = None) -> dict:
    """Route a tool call from the LLM to the correct Python function."""
    try:
        if name == "search_knowledge_base":
            return search_knowledge_base(query=args.get("query", ""), lang=language)
        if name == "search_web":
            return search_web(**args)
        if name == "compare_hotel_prices":
            return compare_hotel_prices(**args)
        if name == "search_hotels":
            return search_hotels(**args)
        if name == "compare_flight_prices":
            return compare_flight_prices(**args)
        if name == "search_shopping":
            return search_shopping(**args)
        if name == "search_flight_prices":
            return search_flight_prices(**args)
        if name == "geocode_address":
            # Try Geoapify first, fallback to Nominatim
            res = geoapify_forward_geocode(args["address"])
            if "error" in res:
                res = nominatim_geocode(args["address"])
            return res
        if name == "reverse_geocode":
            return geoapify_reverse_geocode(args["lat"], args["lon"])
        if name == "search_places":
            # Accept either lat/lon or a place name
            if "lat" not in args or "lon" not in args:
                g = geoapify_forward_geocode(args.get("location", ""))
                if "error" in g:
                    return g
                args["lat"], args["lon"] = g["lat"], g["lon"]
            return geoapify_places(
                lat=float(args["lat"]), lon=float(args["lon"]),
                category=args.get("category", "attraction"),
                radius=int(args.get("radius", 2000)),
                limit=int(args.get("limit", 15)),
            )
        return {"error": f"Unknown tool '{name}'"}
    except Exception as exc:  # pragma: no cover
        return {"error": f"Tool '{name}' failed: {exc}"}