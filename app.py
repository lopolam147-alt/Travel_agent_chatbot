"""Travel Agent Chatbot — Streamlit front-end."""
from __future__ import annotations
import os
import tempfile
import json  # 新增
import streamlit as st
import folium
import sys
import datetime
import time
import streamlit.components.v1 as components
import base64
from streamlit_folium import st_folium
from tools import geoapify_forward_geocode
from agent import run_agent, translate_to_english, generate_thinking_phrase, extract_destination, generate_real_attractions
from config import DEFAULT_LANG
from voice import text_to_speech, speech_to_text
from auth import login_user, register_user, save_profile, load_profile, get_username, save_gps, load_gps
from kb import recommend_attractions, random_attractions


# Chat transcripts live under data/ (gitignored), not the project root.
HISTORY_DIR = os.path.join("data", "chat_history")

def get_history_filename(uid):
    name = f"{uid}_history.json" if uid else "guest_history.json"
    return os.path.join(HISTORY_DIR, name)

def load_chat_history(uid):
    if not uid:
        return []
    file_name = get_history_filename(uid)
    if os.path.exists(file_name):
        try:
            with open(file_name, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

# 防抖写盘：只在消息发生“追加/删尾/改尾”时才写文件
if "_last_saved_hash" not in st.session_state:
    st.session_state._last_saved_hash = {}

def save_chat_history(uid, messages):
    """防抖版 save_chat_history，避免频繁写盘"""
    if not uid:
        return
    # 指纹 = (消息数量, 最后一条的 role, content, timestamp)
    if messages:
        last = messages[-1]
        fp = (len(messages), last.get("role"), last.get("content"), last.get("timestamp"))
    else:
        fp = (0,)
    if st.session_state._last_saved_hash.get(uid) == fp:
        return
    st.session_state._last_saved_hash[uid] = fp
    os.makedirs(HISTORY_DIR, exist_ok=True)
    with open(get_history_filename(uid), "w", encoding="utf-8") as f:
        json.dump(messages, f, ensure_ascii=False, indent=4)
# --------------------------

def _log(*a):
    ts = datetime.datetime.now().strftime('%H:%M:%S.%f')[:-3]
    print(f"[AVATAR {ts}]", *a, file=sys.stderr, flush=True)

@st.fragment(run_every=2)
def avatar_panel():
    """只刷新头像 + 超时检查，不触发全页 rerun"""
    # 超时检查（原来在主流程的那段）
    if st.session_state.get("avatar_state") == "speaking":
        if time.time() > (st.session_state.get("speaking_until") or 0):
            st.session_state.avatar_state = "idle"
            st.session_state.speaking_until = None
            # ★ 不调 st.rerun()，fragment 下次 run 自然显示 idle 图片
    
    # 选图 + 渲染（原来 sidebar 里的 5 行）
    avatar_file = {
        "idle": "static/2d.png",
        "listening": "static/2d_l.png",
        "speaking": "static/2d_s.png",
    }.get(st.session_state.get("avatar_state", "idle"), "static/2d.png")
    st.image(avatar_file, use_container_width=True)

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
            gps_data = st.session_state.gps.copy()
            gps_data["updated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            save_gps(st.session_state.user_id, gps_data)

        st.success(f"📍 Location pinned: {new_lat:.4f}, {new_lon:.4f}")
        st.rerun()

st.markdown("""
    <style>
        /* =========================================================
           1. LAYOUT & BACKGROUND
           ========================================================= */
        div.block-container { 
            max-width: 1400px !important;     
            margin: 0 auto !important;        
            padding-top: 3rem !important; 
            padding-bottom: 3rem !important;
            padding-left: 2rem !important;
            padding-right: 2rem !important;
        }
        
        /* Transparent Header */
        [data-testid="stHeader"] {
            background: transparent !important;
            background-color: transparent !important;
        }
        
        /* RGB Gradient Background */
        .stApp {
            background: linear-gradient(135deg, #FFDEE9 0%, #B5FFFC 50%, #A1C4FD 100%) !important;
        }

        /* =========================================================
           2. CHAT BUBBLES & TEXT
           ========================================================= */
        /* Default Bubble - White Glass */
        div[data-testid="stChatMessage"] {
            width: 100% !important;
            max-width: 100% !important;       
            background-color: rgba(255, 255, 255, 0.85) !important; 
            backdrop-filter: blur(12px) !important; 
            border-radius: 16px;
            padding: 1.2rem;
            border: 1px solid rgba(255, 255, 255, 0.8);
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.05); 
            margin-bottom: 1.2rem;
        }

        /* 👇 FORCE ALL CHAT TEXT (including tables) TO BE DARK GRAY 👇 */
        div[data-testid="stChatMessage"] p, 
        div[data-testid="stChatMessage"] span, 
        div[data-testid="stChatMessage"] li,
        div[data-testid="stChatMessage"] table,
        div[data-testid="stChatMessage"] th,
        div[data-testid="stChatMessage"] td,
        div[data-testid="stChatMessage"] strong,
        div[data-testid="stChatMessage"] em,
        .stMarkdown p, .stMarkdown h1, .stMarkdown h2, .stMarkdown h3 {
            color: #2D3748 !important; 
        }

        /* 👇 FORCE MAIN PAGE HEADINGS TO BE DARK GRAY 👇 */
        div.block-container h1,
        div.block-container h2,
        div.block-container h3,
        div.block-container h4,
        div.block-container p {
            color: #1E293B !important;
        }

        /* Keep Sidebar Text White */
        [data-testid="stSidebar"] .stMarkdown p, 
        [data-testid="stSidebar"] h1, 
        [data-testid="stSidebar"] h2, 
        [data-testid="stSidebar"] h3,
        [data-testid="stSidebar"] span {
            color: #FFFFFF !important;
        }
        /* =========================================================
           3. CHAT INPUT & TEXT INPUTS
           ========================================================= */
        div[data-testid="stChatInput"] {
            width: 100% !important;
            max-width: 100% !important;
            background-color: rgba(255, 255, 255, 0.9) !important;
            border: 1px solid rgba(255, 255, 255, 1) !important;
            border-radius: 12px !important;
        }
        
        div[data-testid="stChatInput"] textarea {
            color: #2D3748 !important; 
            caret-color: #BE1E2D !important; 
            background-color: transparent !important;
        }
        
        div[data-testid="stChatInput"] textarea::placeholder {
            color: #718096 !important; 
            opacity: 1 !important;
        }

        div[data-testid="stChatInput"] button {
            background-color: #00C9FF !important; 
            color: white !important;
        }

        .stTextInput input {
            font-size: 1.15rem !important;     
            padding: 0.75rem !important;
            background-color: rgba(255, 255, 255, 0.9) !important;
            color: #2D3748 !important;
            border-radius: 8px !important;
        }

        /* =========================================================
           4. SIDEBAR (Deep Ruby Red)
           ========================================================= */
        [data-testid="stSidebar"] {
            background-color: rgba(190, 30, 45, 0.92) !important; 
            backdrop-filter: blur(10px) !important;
            border-right: 1px solid rgba(255, 255, 255, 0.4);
            min-width: 350px !important; 
        }
        
        [data-testid="stSidebar"] .stMarkdown p, 
        [data-testid="stSidebar"] h1, 
        [data-testid="stSidebar"] h2, 
        [data-testid="stSidebar"] h3 {
            color: #FFFFFF !important;
            text-shadow: 0 1px 3px rgba(0,0,0,0.2); 
        }

        /* =========================================================
           5. GLOBAL BUTTON SIZING & DEFAULT STYLES
           ========================================================= */
        div.stButton > button, 
        div[data-testid="stFormSubmitButton"] > button {
            height: 48px !important;          
            border-radius: 10px !important;    
            font-size: 0.95rem !important;    
            transition: all 0.2s ease;
        }

        /* Main Area Default (White Glass) */
        div.stButton > button, 
        div[data-testid="stFormSubmitButton"] > button {
            background: rgba(255, 255, 255, 0.85) !important;
            color: #2D3748 !important; 
            border: 1px solid rgba(255, 255, 255, 1) !important;
            box-shadow: 0 4px 6px rgba(0,0,0,0.05) !important;
            background-image: none !important;
        }

        /* Sidebar Default (Solid White, Red Text) */
        [data-testid="stSidebar"] div.stButton > button {
            background: #FFFFFF !important;
            border: 1px solid #FFFFFF !important;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1) !important;
        }
        [data-testid="stSidebar"] div.stButton > button * {
            color: #BE1E2D !important; 
            font-weight: 600 !important;
        }

        /* =========================================================
           6. UNIQUE BUTTON COLORS (Targeted by Python Keys)
           ========================================================= */
        /* 🔴 Login / Register (Start Page Button) */
        div[class*="st-key-btn_login_register"] button {
            background: #BE1E2D !important;
            background-color: #BE1E2D !important;
            background-image: none !important;
            color: #FFFFFF !important;
            border: none !important;
            box-shadow: 0 4px 15px rgba(190, 30, 45, 0.4) !important;
            font-weight: 700 !important;
        }

        /* 🟠 Top Bar Buttons (Search & GPS) - Light Red/Orange */
        div[class*="st-key-top_gps_btn"] button {
            background: #3AFA99 !important; /* Light red-orange */
            background-color: #3AFA99 !important;
            background-image: none !important;
            color: #FFFFFF !important;
            border: none !important;
            box-shadow: 0 4px 6px rgba(255, 138, 101, 0.3) !important;
            font-weight: 600 !important;
        }
        div[class*="st-key-top_map_btn"] button
        {
            background: #FF6655 !important; /* Light red-orange */
            background-color: #FF6655 !important;
            background-image: none !important;
            color: #FFFFFF !important;
            border: none !important;
            box-shadow: 0 4px 6px rgba(255, 138, 101, 0.3) !important;
            font-weight: 600 !important;
        }
        

        /* ⚪ Edit Preferences - Light Gray */
        div[class*="st-key-btn_edit_preferences"] button {
            background: #E2E8F0 !important; /* Light Gray */
            background-color: #E2E8F0 !important;
            background-image: none !important;
            color: #2D3748 !important; /* Dark text */
            border: 1px solid #CBD5E0 !important;
            box-shadow: 0 2px 4px rgba(0,0,0,0.05) !important;
            font-weight: 600 !important;
        }

        /* 🔴 Login (Deep Ruby Red like Sidebar) */
        div[class*="st-key-btn_login_submit"] button {
            background: #BE1E2D !important;
            background-color: #BE1E2D !important;
            background-image: none !important;
            color: #FFFFFF !important; 
            border: none !important;
            box-shadow: 0 4px 15px rgba(190, 30, 45, 0.4) !important;
            font-weight: 700 !important;
        }

        /* 🔴 Register (Deep Ruby Red like Sidebar) */
        div[class*="st-key-btn_register_submit"] button {
            background: #BE1E2D !important;
            background-color: #BE1E2D !important;
            background-image: none !important;
            color: #FFFFFF !important; 
            border: none !important;
            box-shadow: 0 4px 15px rgba(190, 30, 45, 0.4) !important;
            font-weight: 700 !important;
        }

        /* 🟢 Create New Account (Green) */
        div[class*="st-key-btn_create_account"] button {
            background: linear-gradient(135deg, #11998E 0%, #38EF7D 100%) !important;
            background-image: linear-gradient(135deg, #11998E 0%, #38EF7D 100%) !important;
            color: #1A202C !important;
            border: none !important;
            box-shadow: 0 4px 15px rgba(56, 239, 125, 0.4) !important;
            font-weight: 700 !important;
        }

        /* 🟣 Enter Chatbot Page (Light Purple Gradient) */
        div[class*="st-key-btn_enter_chatbot"] button {
            background: linear-gradient(135deg, #C084FC 0%, #8B5CF6 100%) !important;
            background-image: linear-gradient(135deg, #C084FC 0%, #8B5CF6 100%) !important;
            border: none !important;
            box-shadow: 0 4px 15px rgba(139, 92, 246, 0.4) !important; /* Soft purple glow */
        }

        /* 🟠 Book Hotels (Orange/Red) */
        div[class*="st-key-btn_book_hotels"] button {
            background: linear-gradient(135deg, #FF512F 0%, #DD2476 100%) !important;
            background-image: linear-gradient(135deg, #FF512F 0%, #DD2476 100%) !important;
            color: #FFFFFF !important; 
            border: none !important;
            box-shadow: 0 4px 15px rgba(221, 36, 118, 0.4) !important;
            font-weight: 700 !important;
        }

        /* 🔵 Book Flights (Deep Blue/Cyan) */
        div[class*="st-key-btn_book_flights"] button {
            background: linear-gradient(135deg, #00B4DB 0%, #0083B0 100%) !important;
            background-image: linear-gradient(135deg, #00B4DB 0%, #0083B0 100%) !important;
            color: #FFFFFF !important; 
            border: none !important;
            box-shadow: 0 4px 15px rgba(0, 131, 176, 0.4) !important;
            font-weight: 700 !important;
        }
        /* =========================================================
           9. FORCE SOLID WHITE BOXES (The Grid Fix)
           ========================================================= */
           
                /* =========================================================
           9. FORCE SOLID WHITE BOXES FOR HOTSPOTS
           ========================================================= */
           
        /* 1. Target the outer container */
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background-color: #FFFFFF !important;
            background: #FFFFFF !important;
            border: 1px solid #E2E8F0 !important;
            border-radius: 16px !important;
            box-shadow: 0 8px 24px rgba(0, 0, 0, 0.08) !important;
            padding: 1.5rem !important;
            margin-bottom: 1.5rem !important;
        }

        /* 2. Force the inner divs to be transparent so the white shows through */
        div[data-testid="stVerticalBlockBorderWrapper"] > div,
        div[data-testid="stVerticalBlockBorderWrapper"] > div > div {
            background-color: transparent !important;
            border: none !important;
        }
        
        /* 3. Login & Register Forms (Keeping this as it was) */
        div[data-testid="stForm"] {
            background-color: #FFFFFF !important; 
            border: 1px solid #E2E8F0 !important;
            border-radius: 16px !important;
            padding: 2rem !important;
            box-shadow: 0 10px 25px rgba(0, 0, 0, 0.08) !important;
        }

        /* 4. Text Inputs (Visible on white) */
        .stTextInput input {
            background-color: #F8FAFC !important; 
            border: 1px solid #CBD5E0 !important;
            color: #2D3748 !important;
            box-shadow: inset 0 1px 2px rgba(0,0,0,0.05) !important;
        }

        /* =========================================================
           10. FIX LOGIN & REGISTER BUTTONS
           ========================================================= */
        /* Deep Ruby Red Background */
        div[class*="st-key-btn_login_submit"] button,
        div[class*="st-key-btn_register_submit"] button,
        div[class*="st-key-btn_login_register"] button {
            background: #BE1E2D !important;
            background-color: #BE1E2D !important;
            background-image: none !important;
            border: none !important;
            box-shadow: 0 4px 15px rgba(190, 30, 45, 0.4) !important;
        }
        
        /* Force ALL text inside these buttons to be Pure White */
        div[class*="st-key-btn_login_submit"] button *,
        div[class*="st-key-btn_register_submit"] button *,
        div[class*="st-key-btn_login_register"] button * {
            color: #FFFFFF !important;
            font-weight: 700 !important;
        }
                /* =========================================================
           11. CUSTOM AUDIO PLAYER (Native Styling)
           ========================================================= */
        
        /* Target the native audio player */
        div[data-testid="stAudio"] audio {
            width: 100% !important;
            height: 40px !important;
            border-radius: 20px !important; /* Rounds the edges */
            outline: none !important;
            margin-top: 8px !important;
            margin-bottom: 8px !important;
        }

        /* 👇 MAGIC TRICK: Invert the colors inside the RED AI bubble 👇 */
        div[data-testid="stChatMessage"]:has(img[src*="2d.png"]) div[data-testid="stAudio"] audio {
            /* This turns the white player dark, and the black icons white */
            filter: invert(0.9) hue-rotate(180deg) contrast(1.2) !important;
            box-shadow: 0 4px 10px rgba(0,0,0,0.2) !important;
        }
    </style>
""", unsafe_allow_html=True)

LANGS = {
    "en": "English", "zh-CN": "简体中文 (Simplified)", "zh-TW": "繁體中文 (Traditional)",
    "fr": "Français", "es": "Español", "de": "Deutsch", 
}

# ---------------------------------------------------------------- state
defaults = {
    "messages": [{"role": "assistant", "content": f"👋 Hi!", "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}], 
    "prefs": None, "language": DEFAULT_LANG,
    "pending": None, "gps": None, "voice_enabled": True,
    "requesting_gps": False, "page": "start", "user_id": None, 
    "username": None, "history_loaded": False, 
    "top_gps_toggle": False,
    "avatar_state": "idle", 
}

for k, v in defaults.items():
    st.session_state.setdefault(k, v)
# ★ 显式初始化（防止 get 兜底失效）
if "pending_input" not in st.session_state:
    st.session_state.pending_input = None
if "speaking_until" not in st.session_state:
    st.session_state.speaking_until = None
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
                gps_data = st.session_state.gps.copy()
                gps_data["updated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                save_gps(st.session_state.user_id, gps_data)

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
            avatar_panel()
        st.markdown("<h3 style='text-align: center; margin-top: 8px;'>Travel Agent</h3>", unsafe_allow_html=True)
            
        st.divider()
        
        st.subheader("Quick Actions")
        if st.button("📍 Nearby Places", use_container_width=True, key="btn_nearby_places"):
            if st.session_state.gps:
                st.session_state.pending = f"What are the top attractions near my location (lat={st.session_state.gps['lat']:.4f}, lon={st.session_state.gps['lon']:.4f})?"
            else:
                st.session_state.pending = "Suggest top attractions near a city — which city?"
            st.rerun()

        
                    
        if st.button("🗓️ Plan Itinerary", use_container_width=True, key="btn_plan_itinerary"):
            st.session_state.pending = "Please plan a day-by-day itinerary based on my profile. Ask me for the destination if I haven't provided one."
            st.rerun()

        st.divider()
        st.subheader("Booking")
        if st.button("🏨 Book and Compare Hotels", use_container_width=True, key="btn_book_hotels"):
            st.session_state.pending = "I'd like to book a hotel. Please recommend options and then guide me to the booking partner."
            st.rerun()
        if st.button("✈️ Book and Compare Flight Tickets", use_container_width=True, key="btn_book_flights"):
            st.session_state.pending = "I'd like to book a flight or attraction ticket. Please guide me."
            st.rerun()

        st.divider()
        # --- 新增：清空對話紀錄按鈕 ---
        if st.button("🗑️ Clear Chat History", use_container_width=True, key="btn_clear_chat"):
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
        if st.button("⬅ Back to Background Page", use_container_width=True, key="btn_back_to_start"):
            st.session_state.page = "start"
            st.rerun()

        if st.session_state.user_id:
            if st.button("🚪 Log Out", use_container_width=True, key="btn_logout"):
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
        st.image("static/logo.png   ", width=200)
        st.title("Welcome to TripMate")
        
        col1, col2 = st.columns(2)
        with col1:
            st.subheader("Account")
            b1, _ = st.columns([1, 2])
            with b1:
                if st.button("🔑 Login / Register", use_container_width=True, key="btn_login_register"):
                    st.session_state.page = "login"
                    st.rerun()
        with col2:
            st.subheader("Guest Mode")
            b2, _ = st.columns([1, 2])
            with b2:
                if st.button("👤 Enter without Account", use_container_width=True, key="btn_enter_guest"):
                    st.session_state.user_id = None      
                    st.session_state.page = "prefs"      
                    st.rerun()
                
    # 情況 B：已登入 或 Guest 已填偏好 (Hotspot 頁面)
    else:
        # 動態獲取顯示名稱
        display_name = st.session_state.username or st.session_state.user_id or "Guest"
        st.logo("static/logo.png", size="large")
        st.title("Welcome Back!!!")
        st.write(f"Ready for your next adventure, **{display_name}**?")
        st.subheader("🔥 Recently / Hotspots")
        
        # 1. Retrieve current user preferences from session state
        user_prefs = st.session_state.prefs or {}
        user_interests = user_prefs.get("interests", [])
        travel_style = user_prefs.get("travel_style", "budget")
        
        # Display custom profile badge matching their entry answers
        style_display = f"`{travel_style.capitalize()}`" if travel_style else "Not specified"
        interests_display = f"`{', '.join(user_interests)}`" if user_interests else "None"

        # ── 規則 2：判斷使用者是否已開始對話（出現任何 user 訊息即代表已開聊）──
        if st.session_state.history_loaded:
            chat_msgs = st.session_state.messages
        else:
            chat_msgs = load_chat_history(st.session_state.user_id)
        has_chatted = any(m.get("role") == "user" for m in chat_msgs)

        recommended_spots = []
        recommendation_note = ""
        detected_destination = ""

        if not has_chatted:
            # 規則 3 / 6：尚未對話 → 有勾興趣就取「這些興趣中評分最高」的 4 個；沒勾就隨機 4 個全球景點
            if user_interests:
                recommended_spots = recommend_attractions(user_interests)
                recommendation_note = "⭐ Top-rated picks for your interests (no destination detected yet)"
            else:
                if "_random_spots" not in st.session_state:
                    st.session_state._random_spots = random_attractions()
                recommended_spots = st.session_state._random_spots
                recommendation_note = "🎲 Random global picks — select interests or start chatting to personalise"
        else:
            # 規則 4：已開始對話 → 用 LLM 從聊天紀錄解析目的地（結果依訊息數快取，避免每次重算）
            dest_cache = st.session_state.get("_dest_cache") or {}
            if dest_cache.get("msg_count") != len(chat_msgs):
                with st.spinner("🔍 Analysing your chat to detect the destination…"):
                    detected_destination = extract_destination(chat_msgs)
                st.session_state._dest_cache = {
                    "msg_count": len(chat_msgs),
                    "destination": detected_destination,
                }
            else:
                detected_destination = dest_cache.get("destination", "")

            if detected_destination:
                # 規則 5：目的地 + 興趣 → 取資料庫中評分最高的 4 個
                matched = recommend_attractions(user_interests, detected_destination)
                if len(matched) >= 4:
                    recommended_spots = matched
                    recommendation_note = f"⭐ Top-rated spots in {detected_destination} matching your interests"
                else:
                    # 規則 7：32 個景點中沒有（或不足）符合目的地者 → LLM 立即生成 4 個真實景點
                    gen_cache = st.session_state.get("_llm_spots_cache") or {}
                    cache_key = (detected_destination, tuple(user_interests), len(chat_msgs))
                    if gen_cache.get("cache_key") == cache_key:
                        recommended_spots = gen_cache.get("spots", [])
                    else:
                        with st.spinner(f"✨ Finding real attractions in {detected_destination} for you…"):
                            recommended_spots = generate_real_attractions(detected_destination, user_interests)
                        st.session_state._llm_spots_cache = {"cache_key": cache_key, "spots": recommended_spots}
                    recommendation_note = f"✨ Real recommended spots in {detected_destination}"
            else:
                # 規則 6：有對話但尚未提到目的地 → 依興趣取評分最高的 4 個
                if user_interests:
                    recommended_spots = recommend_attractions(user_interests)
                    recommendation_note = "⭐ Top-rated picks for your interests (mention a destination in chat to localise them)"
                else:
                    if "_random_spots" not in st.session_state:
                        st.session_state._random_spots = random_attractions()
                    recommended_spots = st.session_state._random_spots
                    recommendation_note = "🎲 Random global picks — tell the chatbot your destination to personalise"

        st.markdown(
            f"**Tailored for your profile:** Style: {style_display} | Interests: {interests_display}"
            + (f" | 🎯 Destination: `{detected_destination}`" if detected_destination else "")
        )

        # 2. Render the dynamic responsive grid layout
        st.caption(recommendation_note)
        if not recommended_spots:
            st.info("No attractions matched yet — try selecting some interests or chatting about your destination!")
        cols = st.columns(2)
        for idx, spot in enumerate(recommended_spots):
            with cols[idx % 2]:
                with st.container(border=True):
                    st.markdown(f"### {spot['image']} {spot['name']}")
                    st.write(spot['description'])
                    st.caption(f"📍 {spot['location']} | Category: {spot['category'].capitalize()} | Rating: ⭐ {spot['rating']}")
                    
                    # Action button to trigger chat or add context
                    if st.button(f"Ask Chatbot About This", key=f"btn_spot_{spot['id']}"):
                        st.session_state.pending = f"Tell me more details about {spot['name']} in {spot['location']} and how to plan a visit there."
                        st.session_state.page = "chat"
                        st.rerun()

        st.divider()
        
        _, colA, _, colB, _, colC, _= st.columns([1, 2, 1, 2, 1, 2, 1])
        with colA:
            if st.button("💬 Enter Chatbot Page", use_container_width=True, type="primary", key="btn_enter_chatbot"):
                if st.session_state.prefs is None:
                    st.session_state.page = "prefs"
                else:
                    st.session_state.page = "chat"
                st.rerun()
        with colB:
            if st.button("⚙️ Edit Preferences", use_container_width=True, key="btn_edit_preferences"):
                st.session_state.page = "prefs"
                st.rerun()
        with colC:
            if st.button("🚪 Log Out / Exit", use_container_width=True, key="btn_log_out"):
                st.query_params.clear()
                st.session_state.clear()
                st.rerun()

    st.stop()

# ---------------------------------------------------------------- PAGE 2: LOGIN
elif st.session_state.page == "login":
    _, center_col1, _ = st.columns([1, 2, 1])
    
    with center_col1:
        st.title("🔑 Login")
        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            b1, _ = st.columns([1, 3])
            with b1:
                if st.form_submit_button("Login", use_container_width=True, key="btn_login_submit"):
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
    _, col_a, _, col_b, _ = st.columns([1, 2, 1, 2, 1])
    with col_a:
        if st.button("➕ Create New Account", use_container_width=True, key="btn_create_account"):
            st.session_state.page = "register"
            st.rerun()
    with col_b:
        if st.button("⬅ Back to Start", use_container_width=True, key="btn_back_to_start"):
            st.session_state.page = "start"
            st.rerun()
    st.stop()

# ---------------------------------------------------------------- PAGE 3: REGISTER
elif st.session_state.page == "register":
    _, center_col2, _ = st.columns([1, 2, 1])
    
    with center_col2:
        st.title("➕ Create New Account")
        with st.form("register_form"):
            new_user = st.text_input("Username")
            new_pass = st.text_input("Password", type="password")
            confirm_pass = st.text_input("Confirm Password", type="password")
            b1, _ = st.columns([1, 3])
        with b1:
            if st.form_submit_button("Register", use_container_width=True, key="btn_register_submit"):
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
    _, b_col= st.columns([2, 1])
    with b_col:
        if st.button("⬅ Back to Login", use_container_width=True, key="btn_back_to_login"):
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
            st.session_state.messages = [{
                "role": "assistant", 
                "content": f"👋 Hi! I'll plan your trips with a *{st.session_state.prefs['travel_style']}* style. Where would you like to go?",
                "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }]
        st.session_state.history_loaded = True

    # ★ 按钮文案跟随语言
    lang = st.session_state.language
    tts_btn_text = {
        "en": "🔊 Play Voice", "zh-CN": "🔊 播放语音", "zh-TW": "🔊 播放語音",
        "fr": "🔊 Écouter", "es": "🔊 Escuchar", "de": "🔊 Vorlesen", 
    }.get(lang, "🔊 Play Voice")
    send_voice_text = {
        "en": "📤 Send Voice", "zh-CN": "📤 发送语音", "zh-TW": "📤 發送語音",
        "fr": "📤 Envoyer", "es": "📤 Enviar", "de": "📤 Senden", 
    }.get(lang, "📤 Send Voice")
    record_prompt = {
        "en": "🎤 Record your question", "zh-CN": "🎤 录制你的问题", "zh-TW": "🎤 錄製你的問題",
        "fr": "🎤 Enregistrez votre question", "es": "🎤 Graba tu pregunta", "de": "🎤 Zeichne deine Frage auf",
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
        text = re.sub(r'[\*\_\`\~\#]', '', text)
        text = re.sub(r'[\/\\\|]', ' ', text)
        text = re.sub(r'`+', '', text)
        text = re.sub(r'\s+', ' ', text).strip()
        
        print(f"[TTS DEBUG] Lang={lang} | Original: {original}")
        print(f"[TTS DEBUG] Lang={lang} | Cleaned: {text}")

        if len(text) < 2:
            print("[TTS DEBUG] Text too short after cleaning, falling back to original.")
            return original
        return text
    
    def custom_audio_player(audio_path, is_ai=False):
        if not os.path.exists(audio_path):
            return
            
        with open(audio_path, "rb") as f:
            audio_bytes = f.read()
        b64 = base64.b64encode(audio_bytes).decode()
        
        # Theme colors based on whether it's inside the Red AI bubble or not
        bg_color = "rgba(0,0,0,0.2)" if is_ai else "rgba(255,255,255,0.8)"
        btn_color = "white" if is_ai else "#00C9FF"
        btn_icon_color = "#BE1E2D" if is_ai else "white"
        track_color = "rgba(255,255,255,0.3)" if is_ai else "#E2E8F0"
        
        # Unique ID for this specific player instance
        player_id = f"player_{abs(hash(audio_path))}"

        html = f"""
        <div style="display: flex; align-items: center; background: {bg_color}; border-radius: 30px; padding: 6px 12px; width: 280px; margin-top: 8px;">
            <audio id="{player_id}" src="data:audio/mp3;base64,{b64}"></audio>
            
            <!-- Play/Pause Button -->
            <button onclick="var a=document.getElementById('{player_id}'); var b=document.getElementById('{player_id}_btn'); if(a.paused){{ a.play(); b.innerHTML='⏸'; }} else {{ a.pause(); b.innerHTML='▶'; }}" 
                id="{player_id}_btn"
                style="background: {btn_color}; color: {btn_icon_color}; border: none; border-radius: 50%; width: 32px; height: 32px; cursor: pointer; display: flex; align-items: center; justify-content: center; margin-right: 12px; font-size: 14px; outline: none;">
                ▶
            </button>
            
            <!-- Progress Bar -->
            <input type="range" id="{player_id}_seek" value="0" max="100" 
                style="flex-grow: 1; height: 4px; -webkit-appearance: none; background: {track_color}; border-radius: 2px; cursor: pointer; outline: none;" 
                oninput="var a=document.getElementById('{player_id}'); a.currentTime = a.duration * (this.value / 100);">
        </div>
        <script>
            var a_{player_id} = document.getElementById('{player_id}');
            var seek_{player_id} = document.getElementById('{player_id}_seek');
            a_{player_id}.addEventListener('timeupdate', function() {{
                if (!isNaN(a_{player_id}.duration)) {{
                    seek_{player_id}.value = (a_{player_id}.currentTime / a_{player_id}.duration) * 100;
                }}
            }});
            a_{player_id}.addEventListener('ended', function() {{
                document.getElementById('{player_id}_btn').innerHTML = '▶';
                seek_{player_id}.value = 0;
            }});
        </script>
        """
        components.html(html, height=50)
    

    def process_and_reply(text):
        _log("enter, text=", repr(text)[:60], "msgs_len=", len(st.session_state.messages))
        st.session_state.avatar_state = "listening"
        reply = "Sorry, I encountered an error. Please try again."  # 兜底
        try:
            now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            st.session_state.messages.append({
                "role": "user", 
                "content": text,
                "timestamp": now
            })
            save_chat_history(st.session_state.user_id, st.session_state.messages)
            _log("user appended, msgs_len=", len(st.session_state.messages))
            
            # 👇 AI GENERATED THINKING VOICE 👇
            if st.session_state.get("voice_enabled", False):
                try:
                    think_text = generate_thinking_phrase(text, st.session_state.language)
                    think_audio_path = text_to_speech(think_text, language=st.session_state.language)
                    
                    if think_audio_path and os.path.exists(think_audio_path):
                        with open(think_audio_path, "rb") as f:
                            b64_audio = base64.b64encode(f.read()).decode()
                        
                        st.markdown(
                            f'<audio autoplay style="display:none;"><source src="data:audio/mp3;base64,{b64_audio}"></audio>',
                            unsafe_allow_html=True
                        )
                        
                        try:
                            os.remove(think_audio_path)
                        except:
                            pass
                except Exception as e:
                    print(f"WARNING: Thinking voice failed: {e}")
            # 👆 -------------------------------------------------- 👆
            
            _log("before run_agent, msgs_len=", len(st.session_state.messages))
            with st.spinner("Thinking…"):
                reply = run_agent(
                    messages=st.session_state.messages,
                    prefs=st.session_state.prefs,
                    language=st.session_state.language,
                    gps=st.session_state.gps, 
                )
            _log("after run_agent, reply=", repr(reply)[:120])
        except Exception as e:
            import traceback
            traceback.print_exc()
            _log("EXCEPTION:", repr(e))
            st.error(f"⚠️ AI 回复出错: {e}")
        finally:
            # ★ 无论 try 是否成功，都推进到 speaking
            st.session_state.avatar_state = "speaking"
            st.session_state.speaking_until = time.time() + 10
            _log("finally, reply=", repr(reply)[:120],
                "msgs_len=", len(st.session_state.messages))
            # ★ 只保存非兜底回复（避免错误消息写入历史）
            if reply and not reply.startswith("Sorry, I encountered an error"):
                try:
                    now_reply = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    st.session_state.messages.append({
                        "role": "assistant", 
                        "content": reply,
                        "timestamp": now_reply
                    })
                    save_chat_history(st.session_state.user_id, st.session_state.messages)
                    _log("appended, msgs_len now=", len(st.session_state.messages))
                except Exception as e:
                    _log("EXCEPTION append:", repr(e))
            else:
                _log("reply filtered/empty, NOT appended")
            # ★ 不在这里 rerun，由主流程统一 rerun
    # ★ 检查 speaking 是否超时，超时则切回 idle
    # ★ 检查 speaking 是否超时，超时则切回 idle（or 0 兜底 None）

    # ★ 消费 pending（来自侧边栏按钮等）
    if st.session_state.pending:
        text_to_send = st.session_state.pending
        st.session_state.pending = None
        process_and_reply(text_to_send)
        st.rerun()

    # ★ 消费 pending_input（来自 chat_input 的两段式）
    if st.session_state.get("pending_input"):
        text_to_process = st.session_state.pending_input
        st.session_state.pending_input = None
        _log("consume pending_input:", repr(text_to_process)[:60])
        process_and_reply(text_to_process)
        _log("returned, avatar=", st.session_state.get("avatar_state"),
            "until=", st.session_state.get("speaking_until"))
        st.rerun()

    _log("render, msgs_len=", len(st.session_state.messages),
     "roles=", [m["role"] for m in st.session_state.messages][-4:])

    for i, m in enumerate(st.session_state.messages):
        is_user = (m["role"] == "user")
        
        if is_user:
            # User message: pushed right, takes 70% width
            _, msg_col = st.columns([1, 2.5]) 
        else:
            # AI message: pushed left, takes 70% width
            msg_col, _ = st.columns([2.5, 1])
            
        with msg_col:
            assistant_avatar = {
                "idle": "static/2d.png",
                "listening": "static/2d_l.png",
                "speaking": "static/2d_s.png",
            }.get(st.session_state.get("avatar_state", "idle"), "static/2d.png")
            with st.chat_message(m["role"], avatar=assistant_avatar if m["role"] == "assistant" else None):
                st.markdown(m["content"])
                
                if m.get("timestamp"):
                    st.caption(f"🕒 {m['timestamp']}")
                    
                if m["role"] == "assistant":
                    if m.get("audio") is not None:
                        custom_audio_player(m["audio"], is_ai=True)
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

    chat_val = st.chat_input("Ask about hotels, flights, places, itineraries…", accept_audio=True)
    
    # ★ 处理新的用户输入：先存到 pending_input，设 listening，然后 rerun
    if chat_val:
        if chat_val.audio:
            audio_bytes = chat_val.audio.read()
            with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as f:
                f.write(audio_bytes)
                tmp_path = f.name
            
            with st.spinner("Transcribing…"):
                text = speech_to_text(tmp_path, language=st.session_state.language)
            
            os.unlink(tmp_path)
            
            if text:
                if st.session_state.language == "en":
                    text = translate_to_english(text)
                st.session_state.pending_input = text
                st.session_state.avatar_state = "listening"
                st.rerun()
            else:
                st.warning("Couldn't understand the audio.")   # ★ 补了 else 提示
        else:
            # 文本输入
            st.session_state.pending_input = chat_val.text
            st.session_state.avatar_state = "listening"
            st.rerun()