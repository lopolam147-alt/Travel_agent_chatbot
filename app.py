"""Travel Agent Chatbot — Streamlit front-end."""
from __future__ import annotations
import os
import tempfile

import streamlit as st

from agent import run_agent
from config import DEFAULT_LANG
from voice import text_to_speech, speech_to_text

# ---------------------------------------------------------------- setup
st.set_page_config(
    page_title="Travel Agent",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded",
)

LANGS = {
    "en": "English",
    "zh-CN": "简体中文 (Simplified)",
    "zh-TW": "繁體中文 (Traditional)",
    "fr": "Français",
    "es": "Español",
    "de": "Deutsch",
    "ja": "日本語",
}

# ---------------------------------------------------------------- state
defaults = {
    "messages": [],          # chat history
    "prefs": None,           # first-entry answers
    "language": DEFAULT_LANG,
    "pending": None,         # a message coming from a quick-action button
    "gps": None,             # dict(lat, lon)
    "voice_enabled": True,
    "requesting_gps": False, 
}
for k, v in defaults.items():
    st.session_state.setdefault(k, v)


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.title("✈️ Travel Agent")
    st.image(
        "https://api.dicebear.com/7.x/bottts/svg?seed=travel&backgroundColor=b6e3f4",
        width=130,
    )

    st.session_state.language = st.selectbox(
        "Language",
        options=list(LANGS.keys()),
        format_func=lambda k: LANGS[k],
        index=list(LANGS.keys()).index(st.session_state.language),
    )
    st.session_state.voice_enabled = st.toggle(
        "🔊 Speak replies", value=st.session_state.voice_enabled)

    st.divider()
    st.subheader("Quick Actions")
    if st.button("🏨 Compare Hotels", use_container_width=True):
        st.session_state.pending = "Compare hotel prices. Which city and dates?"
        st.rerun()
    if st.button("✈️ Compare Flights", use_container_width=True):
        st.session_state.pending = "Compare flight prices. From where to where, and when?"
        st.rerun()
    if st.button("📍 Nearby Places", use_container_width=True):
        if st.session_state.gps:
            lat = st.session_state.gps["lat"]
            lon = st.session_state.gps["lon"]
            st.session_state.pending = (
                f"What are the top attractions near my location "
                f"(lat={lat:.4f}, lon={lon:.4f})?")
        else:
            st.session_state.pending = (
                "Suggest top attractions near a city — which city?")
        st.rerun()
    if st.button("🗓️ Plan Itinerary", use_container_width=True):
        st.session_state.pending = (
            "Please plan a day-by-day itinerary based on my profile. "
            "Ask me for the destination if I haven't provided one.")
        st.rerun()

    st.divider()
    st.subheader("Booking")
    if st.button("📌 Book Hotel", use_container_width=True):
        st.session_state.pending = (
            "I'd like to book a hotel. Please recommend options and then "
            "guide me to the booking partner.")
        st.rerun()
    if st.button("🎫 Book Ticket", use_container_width=True):
        st.session_state.pending = (
            "I'd like to book a flight or attraction ticket. Please guide me.")
        st.rerun()

    st.divider()
    if st.button("📡 Use my GPS location", use_container_width=True):
        st.session_state.requesting_gps = True
        st.rerun()

    # This part runs separately, waiting for the async JS to finish
    if st.session_state.requesting_gps:
        from streamlit_js_eval import get_geolocation
        
        with st.spinner("📍 Asking browser for location (please click 'Allow')..."):
            location = get_geolocation()
            
        if location:
            if 'error' in location:
                st.error(f"GPS Error: {location['error']}")
                st.session_state.requesting_gps = False
            elif 'coords' in location:
                lat = location['coords']['latitude']
                lon = location['coords']['longitude']
                st.session_state.gps = {"lat": lat, "lon": lon}
                st.session_state.pending = f"What are the top attractions near my location (lat={lat:.4f}, lon={lon:.4f})?"
                st.session_state.requesting_gps = False
                st.rerun()


# ---------------------------------------------------------------- GPS from URL
qp = st.query_params
if "lat" in qp and "lon" in qp:
    try:
        st.session_state.gps = {"lat": float(qp["lat"]),
                                "lon": float(qp["lon"])}
        # Clear from URL to avoid sticky behaviour
        st.query_params.clear()
    except ValueError:
        pass


# ---------------------------------------------------------------- first entry
if st.session_state.prefs is None:
    st.title("🌍 Welcome to your AI Travel Agent")
    st.write("Let's personalise your experience — it only takes a moment.")

    with st.form("prefs_form", clear_on_submit=False):
        c1, c2 = st.columns(2)
        with c1:
            travel_style = st.selectbox(
                "Travel style",
                ["budget", "comfort", "luxury"],
                help="How do you usually travel?")
            trip_length = st.selectbox(
                "Typical trip length",
                ["weekend", "1 week", "2+ weeks"])
        with c2:
            interests = st.multiselect(
                "Interests",
                ["food", "art", "nature", "nightlife",
                 "shopping", "history", "adventure", "beach"])
            home_city = st.text_input(
                "Home city (for flight suggestions)", "")

        submitted = st.form_submit_button(
            "Start Chatting →", use_container_width=True)

    if submitted:
        st.session_state.prefs = {
            "travel_style": travel_style,
            "trip_length": trip_length,
            "interests": interests,
            "home_city": home_city,
        }
        st.session_state.messages = [{
            "role": "assistant",
            "content": (
                f"👋 Hi! I'll plan your trips with a *{travel_style}* style "
                f"and focus on **{', '.join(interests) or 'general sightseeing'}**. "
                "Where would you like to go?"
            ),
        }]
        st.rerun()
    st.stop()


# ---------------------------------------------------------------- handle pending
if st.session_state.pending:
    user_text = st.session_state.pending
    st.session_state.pending = None
    st.session_state.messages.append({"role": "user", "content": user_text})

    with st.spinner("Thinking…"):
        reply = run_agent(
            messages=st.session_state.messages,
            prefs=st.session_state.prefs,
            language=st.session_state.language,
        )
    st.session_state.messages.append({"role": "assistant", "content": reply})
    st.rerun()


# ---------------------------------------------------------------- main chat
st.title("🌍 Travel Agent Chat")
subtitle = f"Responding in **{LANGS[st.session_state.language]}**"
if st.session_state.gps:
    subtitle += f" · 📍 GPS {st.session_state.gps['lat']:.4f}, {st.session_state.gps['lon']:.4f}"
st.caption(subtitle)

chat_col, side_col = st.columns([3, 1], gap="large")

# --- chat history
with chat_col:
    for m in st.session_state.messages:
        with st.chat_message(m["role"],
                             avatar="✈️" if m["role"] == "assistant" else None):
            st.markdown(m["content"])

# --- chat input
user_input = st.chat_input("Ask about hotels, flights, places, itineraries…")

# --- side panel: suggestions & info
with side_col:
    st.subheader("✨ Try")
    st.markdown(
        "- *Top attractions in Paris*\n"
        "- *Cheap hotels in Tokyo next weekend*\n"
        "- *3-day Rome itinerary under $800*\n"
        "- *Flights from London to Lisbon in June*"
    )
    st.divider()
    if st.session_state.prefs:
        st.subheader("🧭 Your profile")
        p = st.session_state.prefs
        st.markdown(
            f"- Style: **{p['travel_style']}**\n"
            f"- Trip: **{p['trip_length']}**\n"
            f"- Interests: {', '.join(p['interests']) or '—'}\n"
            f"- Home: **{p['home_city'] or '—'}**"
        )
        if st.button("✏️ Edit profile", use_container_width=True):
            st.session_state.prefs = None
            st.rerun()


# ---------------------------------------------------------------- voice input
with chat_col:
    with st.expander("🎤 Voice input", expanded=False):
        audio = st.audio_input("Record a question")
        if audio is not None:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as f:
                f.write(audio.read())
                tmp_path = f.name
            with st.spinner("Transcribing…"):
                text = speech_to_text(tmp_path, language=st.session_state.language)
            os.unlink(tmp_path)
            if text:
                st.session_state.pending = text
                st.rerun()
            else:
                st.warning("Couldn't understand the audio.")


# ---------------------------------------------------------------- process input
if user_input:
    st.session_state.messages.append({"role": "user", "content": user_input})

    with chat_col:
        with st.chat_message("user"):
            st.markdown(user_input)
        with st.chat_message("assistant", avatar="✈️"):
            with st.spinner("Thinking…"):
                reply = run_agent(
                    messages=st.session_state.messages,
                    prefs=st.session_state.prefs,
                    language=st.session_state.language,
                )
            st.markdown(reply)

    st.session_state.messages.append({"role": "assistant", "content": reply})

    # TTS playback
    if st.session_state.voice_enabled:
        try:
            mp3 = text_to_speech(reply,
                                 language=st.session_state.language)
            st.audio(mp3, format="audio/mp3")
        except Exception as exc:
            st.caption(f"_(TTS unavailable: {exc})_")