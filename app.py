"""Travel Agent Chatbot — Streamlit front-end."""
from __future__ import annotations
import os
import tempfile
import streamlit as st

from agent import run_agent
from config import DEFAULT_LANG
from voice import text_to_speech, speech_to_text
from auth import login_user, register_user, save_profile, load_profile, get_username

# ---------------------------------------------------------------- setup
st.set_page_config(
    page_title="Travel Agent",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# 注入全局 CSS：隐藏锚点、上移间距、水平居中、侧边栏留白
st.markdown("""
    <style>
        .block-container { padding-top: 4rem !important; }
        [data-testid="stSidebar"] > div:first-child { padding-top: 2rem; }
        [data-testid="stHorizontalBlock"] { align-items: center !important; }
        a.anchor { display: none !important; }
    </style>
""", unsafe_allow_html=True)

LANGS = {
    "en": "English", "zh-CN": "简体中文 (Simplified)", "zh-TW": "繁體中文 (Traditional)",
    "fr": "Français", "es": "Español", "de": "Deutsch", "ja": "日本語",
}

# ---------------------------------------------------------------- state
defaults = {
    "messages": [], "prefs": None, "language": DEFAULT_LANG,
    "pending": None, "gps": None, "voice_enabled": True,
    "requesting_gps": False, "page": "start", "user_id": None, 
    "username": None,
}
for k, v in defaults.items():
    st.session_state.setdefault(k, v)

# 自动恢复 URL 中的 uid
if "uid" in st.query_params and st.session_state.user_id is None:
    uid = st.query_params["uid"]
    st.session_state.user_id = uid
    st.session_state.username = get_username(uid)
    st.session_state.prefs = load_profile(uid)
    if st.session_state.prefs:
        st.session_state.page = "chat"
    else:
        st.session_state.page = "prefs"

# ================================================================
# 1. 顶部全局行 (Top Row) —— GPS | Language | Voice
# ================================================================
_, top_gps, top_lang, top_voice = st.columns([6, 1, 2, 1.5])

with top_gps:
    if st.button("📡 GPS", use_container_width=True, key="top_gps_btn"):
        st.session_state.requesting_gps = True
        st.rerun()

with top_lang:
    st.session_state.language = st.selectbox(
        "Language",
        options=list(LANGS.keys()),
        format_func=lambda k: LANGS[k],
        index=list(LANGS.keys()).index(st.session_state.language),
        label_visibility="collapsed",
        key="top_lang_select"
    )

with top_voice:
    st.session_state.voice_enabled = st.toggle(
        "🔊 Voice", 
        value=st.session_state.voice_enabled, 
        key="top_voice_toggle"
    )

st.divider()

# 全局 GPS 获取逻辑
if st.session_state.requesting_gps:
    from streamlit_js_eval import get_geolocation
    with st.spinner("📍 Asking browser for location..."):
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
            st.session_state.page = "chat" 
            st.rerun()

# ================================================================
# 2. 左侧边栏 (Sidebar) —— 仅在 Chat 页面出现
# ================================================================
if st.session_state.page == "chat":
    with st.sidebar:
        col_logo, col_title = st.columns([1, 3])
        with col_logo:
            st.image("https://api.dicebear.com/7.x/bottts/svg?seed=travel&backgroundColor=b6e3f4", width=45)
        with col_title:
            st.markdown("<h3 style='margin-top: 5px;'>✈️ Travel Agent</h3>", unsafe_allow_html=True)
            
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
                st.session_state.pending = f"What are the top attractions near my location (lat={st.session_state.gps['lat']:.4f}, lon={st.session_state.gps['lon']:.4f})?"
            else:
                st.session_state.pending = "Suggest top attractions near a city — which city?"
            st.rerun()
        if st.button("🗓️ Plan Itinerary", use_container_width=True):
            st.session_state.pending = "Please plan a day-by-day itinerary based on my profile. Ask me for the destination if I haven't provided one."
            st.rerun()

        st.divider()
        st.subheader("Booking")
        if st.button("📌 Book Hotel", use_container_width=True):
            st.session_state.pending = "I'd like to book a hotel. Please recommend options and then guide me to the booking partner."
            st.rerun()
        if st.button("🎫 Book Ticket", use_container_width=True):
            st.session_state.pending = "I'd like to book a flight or attraction ticket. Please guide me."
            st.rerun()

        st.divider()
        if st.button("⬅ Back to Background Page", use_container_width=True):
            st.session_state.page = "start"
            st.rerun()

        if st.session_state.user_id:
            if st.button("🚪 Log Out", use_container_width=True):
                st.query_params.clear()
                st.session_state.clear()
                st.rerun()

# ================================================================
# 3. 主页面路由 (Main Routing)
# ================================================================

# ---------------------------------------------------------------- PAGE 1: START (动态首页)
if st.session_state.page == "start":
    
    # 未登录状态
    if not st.session_state.user_id:
        st.title("🌍 Welcome to AI Travel Agent")
        st.write("Your intelligent travel companion. Please choose how to proceed.")
        
        col1, col2 = st.columns(2)
        with col1:
            st.subheader("Account")
            if st.button("🔑 Login / Register", use_container_width=True, type="primary"):
                st.session_state.page = "login"
                st.rerun()
        with col2:
            st.subheader("Guest Mode")
            if st.button("👤 Enter without Account", use_container_width=True):
                st.session_state.user_id = None      
                st.session_state.page = "prefs"      
                st.rerun()
                
    # 已登录状态
    else:
        st.title("🌍 Welcome Back!")
        st.write(f"Ready for your next adventure, **{st.session_state.user_id}**?")
        
        st.divider()
        st.subheader("🔥 Recently / Hotspots")
        st.info("Click below to jump right into your chat.")
        
        
        colA, colB, colC = st.columns([2, 2, 1])
        with colA:
            if st.button("💬 Enter Chatbot Page", use_container_width=True, type="primary"):
                if st.session_state.prefs is None:
                    st.session_state.page = "prefs"
                else:
                    st.session_state.page = "chat"
                st.rerun()
        with colB:
            if st.button("⚙️ Edit Preferences", use_container_width=True):
                st.session_state.page = "prefs"
                st.rerun()
        with colC:
            if st.button("🚪 Log Out", use_container_width=True):
                st.query_params.clear()
                st.session_state.clear()
                st.rerun()

    st.stop()

# ---------------------------------------------------------------- PAGE 2: LOGIN
elif st.session_state.page == "login":
    st.title("🔑 Login")
    with st.form("login_form"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Login", type="primary", use_container_width=True):
            res = login_user(username, password)
            if res["ok"]:
                st.session_state.user_id = res["uid"]
                st.session_state.username = res["username"] 
                st.session_state.prefs = res["prefs"]
                st.query_params["uid"] = res["uid"]
                # 登录成功：直接回专属首页
                st.session_state.page = "start"
                st.rerun()
            else:
                st.error(res["error"])
            
    st.divider()
    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("➕ Create New Account", use_container_width=True):
            st.session_state.page = "register"
            st.rerun()
    with col_b:
        if st.button("⬅ Back to Start", use_container_width=True):
            st.session_state.page = "start"
            st.rerun()
    st.stop()

# ---------------------------------------------------------------- PAGE 3: REGISTER
elif st.session_state.page == "register":
    st.title("➕ Create New Account")
    with st.form("register_form"):
        new_user = st.text_input("Username")
        new_pass = st.text_input("Password", type="password")
        confirm_pass = st.text_input("Confirm Password", type="password")
        if st.form_submit_button("Register", type="primary", use_container_width=True):
            if new_pass != confirm_pass:
                st.error("Passwords do not match.")
            else:
                res = register_user(new_user, new_pass)
                if res["ok"]:
                    st.session_state.user_id = res["uid"]
                    st.session_state.username = res["username"] 
                    st.query_params["uid"] = res["uid"]
                    # 注册成功：去填偏好
                    st.session_state.page = "prefs"
                    st.rerun()
                else:
                    st.error(res["error"])
            
    st.divider()
    if st.button("⬅ Back to Login", use_container_width=True):
        st.session_state.page = "login"
        st.rerun()
    st.stop()

# ---------------------------------------------------------------- PAGE 4: PREFERENCES
elif st.session_state.page == "prefs":
    st.title("⚙️ Personalise your experience")
    st.write("It only takes a moment.")
    
    with st.form("prefs_form"):
        c1, c2 = st.columns(2)
        with c1:
            travel_style = st.selectbox("Travel style", ["budget", "comfort", "luxury"])
            trip_length = st.selectbox("Typical trip length", ["weekend", "1 week", "2+ weeks"])
        with c2:
            interests = st.multiselect("Interests", ["food", "art", "nature", "nightlife", "shopping", "history", "adventure", "beach"])
            home_city = st.text_input("Home city (for flight suggestions)", "")

        if st.form_submit_button("Save & Continue →", use_container_width=True):
            prefs = {
                "travel_style": travel_style,
                "trip_length": trip_length,
                "interests": interests,
                "home_city": home_city,
            }
            st.session_state.prefs = prefs
            if st.session_state.user_id: 
                save_profile(st.session_state.user_id, prefs)
            
            # 填完偏好，跳回专属首页（让用户看到 Hotspots 并点进去）
            st.session_state.page = "start"
            st.rerun()
    st.stop()

# ---------------------------------------------------------------- PAGE 5: CHATBOT
elif st.session_state.page == "chat":
    if st.session_state.prefs is None:
        st.session_state.page = "prefs"
        st.rerun()
        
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

    # 如果 messages 为空，初始化一条欢迎语
    if not st.session_state.messages:
        st.session_state.messages = [{
            "role": "assistant",
            "content": f"👋 Hi! I'll plan your trips with a *{st.session_state.prefs['travel_style']}* style. Where would you like to go?",
        }]

    chat_col, side_col = st.columns([3, 1], gap="large")

    with chat_col:
        for m in st.session_state.messages:
            with st.chat_message(m["role"], avatar="✈️" if m["role"] == "assistant" else None):
                st.markdown(m["content"])

    user_input = st.chat_input("Ask about hotels, flights, places, itineraries…")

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

        if st.session_state.voice_enabled:
            try:
                mp3 = text_to_speech(reply, language=st.session_state.language)
                st.audio(mp3, format="audio/mp3")
            except Exception as exc:
                st.caption(f"_(TTS unavailable: {exc})_")