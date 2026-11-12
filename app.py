"""Travel Agent Chatbot — Streamlit front-end."""
from __future__ import annotations
import os
import tempfile
import json  # 新增
import streamlit as st
import folium

from streamlit_folium import st_folium
from tools import geoapify_forward_geocode
from agent import run_agent, translate_to_english
from config import DEFAULT_LANG
from voice import text_to_speech, speech_to_text
from auth import login_user, register_user, save_profile, load_profile, get_username, save_gps, load_gps
from kb import get_personalized_hotspots

# --- 新增 JSON 讀寫函式 ---
def get_history_filename(uid):
    return f"{uid}_history.json" if uid else "guest_history.json"

def load_chat_history(uid):
    file_name = get_history_filename(uid)
    if os.path.exists(file_name):
        try:
            with open(file_name, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_chat_history(uid, messages):
    with open(get_history_filename(uid), "w", encoding="utf-8") as f:
        json.dump(messages, f, ensure_ascii=False, indent=4)
# --------------------------

st.set_page_config(
    page_title="Travel Agent",
    page_icon="static/logo.png",
    layout="wide",
    initial_sidebar_state="expanded",
)

@st.dialog("🗺️ Search & Pin Your Location", width="large")
def show_map_dialog():
    # 1. 确定中心点
    if st.session_state.gps:
        center_lat = st.session_state.gps["lat"]
        center_lon = st.session_state.gps["lon"]
    else:
        center_lat, center_lon = 22.3193, 114.1694
        
    st.markdown(f"**Current Coordinates:** `{center_lat:.4f}, {center_lon:.4f}`")
    
    # 2. 搜索框
    search_query = st.text_input("Search a place (e.g. Tai Po, Paris)", key="dialog_map_search")
    if search_query:
        res = geoapify_forward_geocode(search_query)
        if "error" not in res:
            center_lat = res["lat"]
            center_lon = res["lon"]
            # 更新坐标
            st.session_state.gps = {"lat": center_lat, "lon": center_lon}
            st.success(f"Found: {res.get('formatted', search_query)}")
        else:
            st.warning("Place not found.")
            
    # 3. 渲染大地图
    m = folium.Map(location=[center_lat, center_lon], zoom_start=14)
    if st.session_state.gps:
        folium.Marker([st.session_state.gps["lat"], st.session_state.gps["lon"]]).add_to(m)
        
    # 在弹窗里，地图可以设置得很高
    map_data = st_folium(m, height=400, width="100%", key="dialog_map", return_on_hover=False)
    
    # 4. 捕获点击
    if map_data and map_data.get("last_clicked"):
        new_lat = map_data["last_clicked"]["lat"]
        new_lon = map_data["last_clicked"]["lng"]
        st.session_state.gps = {"lat": new_lat, "lon": new_lon}

        if st.session_state.user_id:
            save_gps(st.session_state.user_id, st.session_state.gps)

        st.success(f"📍 Location pinned: {new_lat:.4f}, {new_lon:.4f}")
        st.rerun()

# 注入全局 CSS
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
    "username": None, "history_loaded": False, 
    "top_gps_toggle": False, 
}

for k, v in defaults.items():
    st.session_state.setdefault(k, v)

# 自動恢復 URL 中的 uid
if "uid" in st.query_params and st.session_state.user_id is None:
    uid = st.query_params["uid"]
    st.session_state.user_id = uid
    st.session_state.username = get_username(uid)
    st.session_state.prefs = load_profile(uid)
    st.session_state.gps = load_gps(uid)
    if st.session_state.prefs:
        st.session_state.page = "chat"
    else:
        st.session_state.page = "prefs"

# ================================================================
# 1. 頂部全局行 (Top Row) —— 僅在 Hotspot (已登入/已填偏好) 或 Chat 頁面顯示
# ================================================================
is_hotspot_or_chat = (st.session_state.page == "chat") or (st.session_state.page == "start" and st.session_state.prefs)

if is_hotspot_or_chat:
    _, top_map, top_gps, top_lang, top_voice = st.columns([5, 1.5, 1, 2, 1.5])

    with top_map:
        if st.button("🗺️ Search your place", use_container_width=True, key="top_map_btn"):
            show_map_dialog()
            st.session_state.show_map = not st.session_state.get("show_map", False)

    with top_gps:
        if st.button("📡 GPS", use_container_width=True, key="top_gps_btn"):
            st.session_state.gps = None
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
    


# 全局 GPS 獲取邏輯 (動態更新，不強制寫死紀錄)
if st.session_state.requesting_gps:
    from streamlit_js_eval import get_geolocation
    with st.spinner("📍 Asking browser for location..."):
        location = get_geolocation()

    if location:
        if 'error' in location:
            # Defer error display + toggle reset to the next run
            st.session_state.requesting_gps = False
            st.session_state._reset_gps_toggle = True
            st.session_state._gps_error_message = location['error']
            st.rerun()
        elif 'coords' in location:
            st.session_state.gps = {
                "lat": location['coords']['latitude'],
                "lon": location['coords']['longitude'],
            }
            
            if st.session_state.user_id:
                save_gps(st.session_state.user_id, st.session_state.gps)

            st.session_state.requesting_gps = False
            st.rerun()

# Show any deferred error message (once)
if "_gps_error_message" in st.session_state:
    st.error(f"GPS Error: {st.session_state.pop('_gps_error_message')}")

# ================================================================
# 2. 左側邊欄 (Sidebar) —— 僅在 Chat 頁面出現
# ================================================================
if st.session_state.page == "chat":
    with st.sidebar:
        col1, col2, col3 = st.columns([1, 1, 1])
        with col2:
            st.image("static/2d.png", use_container_width=True)  
        st.markdown("<h3 style='text-align: center; margin-top: 8px;'>Travel Agent</h3>", unsafe_allow_html=True)
            
        st.divider()
        
        st.subheader("Quick Actions")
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
        if st.button("🏨 Book and Compare Hotels", use_container_width=True):
            st.session_state.pending = "I'd like to book a hotel. Please recommend options and then guide me to the booking partner."
            st.rerun()
        if st.button("✈️ Book and Compare Flight Tickets", use_container_width=True):
            st.session_state.pending = "I'd like to book a flight or attraction ticket. Please guide me."
            st.rerun()

        st.divider()
        # --- 新增：清空對話紀錄按鈕 ---
        if st.button("🗑️ Clear Chat History", use_container_width=True):
            # 1. 恢復預設的歡迎訊息
            st.session_state.messages = [{
                "role": "assistant",
                "content": f"👋 Hi! I'll plan your trips with a *{st.session_state.prefs['travel_style']}* style. Where would you like to go?",
            }]
            # 2. 將乾淨的狀態覆寫進 JSON 存檔中
            save_chat_history(st.session_state.user_id, st.session_state.messages)
            # 3. 重新整理畫面
            st.rerun()
        # ---------------------------
        if st.button("⬅ Back to Background Page", use_container_width=True):
            st.session_state.page = "start"
            st.rerun()

        if st.session_state.user_id:
            if st.button("🚪 Log Out", use_container_width=True):
                st.query_params.clear()
                st.session_state.clear()
                st.rerun()

# ================================================================
# 3. 主頁面路由 (Main Routing)
# ================================================================

# ---------------------------------------------------------------- PAGE 1: START (動態首頁)
if st.session_state.page == "start":
    
    # 情況 A：未登入，且沒有 Guest 偏好記錄 (純登入/註冊引導頁)
    if not st.session_state.user_id and not st.session_state.prefs:
        st.logo("static/logo.png", size="large")
        st.image("static/logo.png", width=200)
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
                
    # 情況 B：已登入 或 Guest 已填偏好 (Hotspot 頁面)
    else:
        # 動態獲取顯示名稱
        display_name = st.session_state.username or st.session_state.user_id or "Guest"
        st.logo("static/logo.png", size="large")
        st.title("🌍 Welcome Back!")
        st.write(f"Ready for your next adventure, **{display_name}**?")
        
        st.divider()
        st.subheader("🔥 Recently / Hotspots")
        
        # 1. Retrieve current user preferences from session state
        user_prefs = st.session_state.prefs or {}
        user_interests = user_prefs.get("interests", ["adventure", "culture", "sightseeing"])
        travel_style = user_prefs.get("travel_style", "budget")
        
        # Display custom profile badge matching their entry answers
        st.markdown(f"**Tailored for your profile:** Style: `{travel_style.capitalize()}` | Interests: `{', '.join(user_interests)}`")
        st.markdown("---")
        
        # 2. Fetch personalized recommendations using the function we added to kb.py
        personalized_spots = get_personalized_hotspots(user_interests, travel_style)
        
        # 3. Render the dynamic responsive grid layout
        cols = st.columns(2)
        for idx, spot in enumerate(personalized_spots):
            with cols[idx % 2]:
                with st.container(border=True):
                    st.markdown(f"### {spot['image']} {spot['name']}")
                    st.write(spot['description'])
                    st.caption(f"Category: {spot['category'].capitalize()} | Style: {spot['style'].capitalize()} | Match Rating: ⭐ {spot['rating']}")
                    
                    # Action button to trigger chat or add context
                    if st.button(f"Ask Chatbot About This", key=f"btn_spot_{spot['id']}"):
                        st.session_state.pending = f"Tell me more details about {spot['name']} and how to plan a visit there."
                        st.session_state.page = "chat"
                        st.rerun()

        st.divider()
        
        colA, colB, colC= st.columns([2, 2, 2])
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
            if st.button("🚪 Log Out / Exit", use_container_width=True):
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
                st.session_state.gps = load_gps(res["uid"]) 
                st.query_params["uid"] = res["uid"]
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
            
            # 填完偏好，跳回專屬首頁 (Hotspot)
            st.session_state.page = "start"
            st.rerun()
    st.stop()

# ---------------------------------------------------------------- PAGE 5: CHATBOT
elif st.session_state.page == "chat":
    import re

    if st.session_state.prefs is None:
        st.session_state.page = "prefs"
        st.rerun()

    if not st.session_state.history_loaded:
        saved_messages = load_chat_history(st.session_state.user_id)
        if saved_messages:
            st.session_state.messages = saved_messages
        elif not st.session_state.messages:
            st.session_state.messages = [{"role": "assistant", "content": f"👋 Hi! I'll plan your trips with a *{st.session_state.prefs['travel_style']}* style. Where would you like to go?"}]
        st.session_state.history_loaded = True

    # ★ 按钮文案跟随语言
    lang = st.session_state.language
    tts_btn_text = {
        "en": "🔊 Play Voice", "zh-CN": "🔊 播放语音", "zh-TW": "🔊 播放語音",
        "fr": "🔊 Écouter", "es": "🔊 Escuchar", "de": "🔊 Vorlesen", "ja": "🔊 音声を再生",
    }.get(lang, "🔊 Play Voice")
    send_voice_text = {
        "en": "📤 Send Voice", "zh-CN": "📤 发送语音", "zh-TW": "📤 發送語音",
        "fr": "📤 Envoyer", "es": "📤 Enviar", "de": "📤 Senden", "ja": "📤 送信",
    }.get(lang, "📤 Send Voice")
    record_prompt = {
        "en": "🎤 Record your question", "zh-CN": "🎤 录制你的问题", "zh-TW": "🎤 錄製你的問題",
        "fr": "🎤 Enregistrez votre question", "es": "🎤 Graba tu pregunta", "de": "🎤 Zeichne deine Frage auf", "ja": "🎤 質問を録音",
    }.get(lang, "🎤 Record your question")

    def clean_for_tts(text: str) -> str:
        original = text
        emoji_pattern = re.compile(
            "["
            "\U0001F600-\U0001F64F"
            "\U0001F300-\U0001F5FF"
            "\U0001F680-\U0001F6FF"
            "\U0001F1E0-\U0001F1FF"
            "\U00002702-\U000027B0"
            "\U00002600-\U000026FF"
            "]+", flags=re.UNICODE
        )
        text = emoji_pattern.sub(r'', text)
        text = re.sub(r'\*+', '', text)
        text = re.sub(r'_+', '', text)
        text = re.sub(r'`+', '', text)
        text = re.sub(r'\s+', ' ', text).strip()
        
        print(f"[TTS DEBUG] Lang={lang} | Original: {original}")
        print(f"[TTS DEBUG] Lang={lang} | Cleaned: {text}")
        
        if len(text) < 2:
            print("[TTS DEBUG] Text too short after cleaning, falling back to original.")
            return original
        return text

    def process_and_reply(text, is_voice=False):
        st.session_state.messages.append({"role": "user", "content": text})
        save_chat_history(st.session_state.user_id, st.session_state.messages)
        with st.spinner("Thinking…"):
            reply = run_agent(
                messages=st.session_state.messages,
                prefs=st.session_state.prefs,
                language=st.session_state.language,
            )
        st.session_state.messages.append({"role": "assistant", "content": reply})
        save_chat_history(st.session_state.user_id, st.session_state.messages)
        st.rerun()

    if st.session_state.pending:
        text_to_send = st.session_state.pending
        st.session_state.pending = None
        process_and_reply(text_to_send, is_voice=False)

    chat_col, side_col = st.columns([3, 1], gap="large")

    with chat_col:
        for i, m in enumerate(st.session_state.messages):
            with st.chat_message(m["role"], avatar="static/2d.png" if m["role"] == "assistant" else None):
                st.markdown(m["content"])
                if m["role"] == "assistant":
                    if m.get("audio") is not None:
                        st.audio(m["audio"], format="audio/mp3")
                    else:
                        btn_key = f"tts_{i}_{hash(m['content'])}"
                        if st.button(tts_btn_text, key=btn_key):
                            tts_text = clean_for_tts(m["content"])
                            audio_data = None
                            if st.session_state.get("voice_enabled", False):
                                try:
                                    audio_data = text_to_speech(tts_text, language=st.session_state.language)
                                except Exception as e:
                                    st.warning(f"⚠️ Voice synthesis failed for '{st.session_state.language}': {e}")
                                    audio_data = None
                                if audio_data is None and st.session_state.language != "en":
                                    try:
                                        audio_data = text_to_speech(tts_text, language="en")
                                        if audio_data:
                                            st.info("🔊 Played in English (fallback, your language is not supported by TTS).")
                                    except Exception as e2:
                                        st.warning(f"⚠️ Fallback to English also failed: {e2}")
                                        audio_data = None
                                if audio_data is None:
                                    st.error("❌ Could not generate audio. Check if TTS engine supports this language or if voice is enabled.")
                            else:
                                st.warning("🔇 Voice is turned off. Enable it in the top bar.")
                            if audio_data is not None:
                                st.session_state.messages[i]["audio"] = audio_data
                                save_chat_history(st.session_state.user_id, st.session_state.messages)
                                st.rerun()

        # 语音输入：录音框 + 发送按钮
        with st.form("voice_form", clear_on_submit=True):
            audio = st.audio_input(record_prompt)
            voice_submitted = st.form_submit_button(send_voice_text, use_container_width=False)

        if voice_submitted and audio is not None:
            audio_bytes = audio.read()
            with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as f:
                f.write(audio_bytes)
                tmp_path = f.name
            with st.spinner("Transcribing…"):
                text = speech_to_text(tmp_path, language=st.session_state.language)
            os.unlink(tmp_path)

            if text:
                # ▼▼▼ NEW: Translate to English if interface language is English ▼▼▼
                if st.session_state.language == "en":
                    text = translate_to_english(text)
                # ▲▲▲ END NEW ▲▲▲
                process_and_reply(text, is_voice=True)
            else:
                st.warning("Couldn't understand the audio.")

    user_input = st.chat_input("Ask about hotels, flights, places, itineraries…")
    if user_input:
        process_and_reply(user_input, is_voice=False)

# ---------------------------------------------------------------- PAGE 6: HOT SPOTS (Personalized Recommendations)
elif st.session_state.page == "hot_spots":
    if st.session_state.prefs is None:
        st.session_state.page = "prefs"
        st.rerun()

    st.title("🌟 Recommended Hot Spots For You")
    
    # 1. Retrieve current user preferences from session state
    user_prefs = st.session_state.prefs or {}
    user_interests = user_prefs.get("interests", ["adventure", "culture", "sightseeing"])
    travel_style = user_prefs.get("travel_style", "budget")
    
    # Display custom profile badge matching their entry answers
    st.markdown(f"**Tailored for your profile:** Style: `{travel_style.capitalize()}` | Interests: `{', '.join(user_interests)}`")
    st.markdown("---")
    
    # 2. Fetch personalized recommendations using the function we added to kb.py
    personalized_spots = get_personalized_hotspots(user_interests, travel_style)
    
    # 3. Render the dynamic responsive grid layout
    cols = st.columns(2)
    for idx, spot in enumerate(personalized_spots):
        with cols[idx % 2]:
            with st.container(border=True):
                st.markdown(f"### {spot['image']} {spot['name']}")
                st.write(spot['description'])
                st.caption(f"Category: {spot['category'].capitalize()} | Style: {spot['style'].capitalize()} | Match Rating: ⭐ {spot['rating']}")
                
                # Action button to trigger chat or add context
                if st.button(f"Ask Chatbot About This", key=f"btn_spot_{spot['id']}"):
                    st.session_state.pending = f"Tell me more details about {spot['name']} and how to plan a visit there."
                    st.session_state.page = "chat"
                    st.rerun()

    st.divider()
    if st.button("⬅ Back to Home Dashboard", use_container_width=True):
        st.session_state.page = "start"
        st.rerun()

    st.stop()

