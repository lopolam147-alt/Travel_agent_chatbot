"""Speech-to-text and text-to-speech helpers."""
from __future__ import annotations
import asyncio
import os
import tempfile
import threading
import re
import difflib

import edge_tts
import speech_recognition as sr

# ---------------------------------------------------------------- TTS
VOICE_MAP = {
    "en": "en-US-AnaNeural",       # Young girl, very cute and lively
    "zh-CN": "zh-CN-XiaoyiNeural", # Lively, young female voice
    "zh-TW": "zh-TW-HsiaoYuNeural",# Energetic young female voice
    "zh-HK": "zh-HK-HiuGaaiNeural",# Younger sounding Cantonese voice
    "fr": "fr-FR-EloiseNeural",    # Child/Young girl voice in French
    "es": "es-ES-AbrilNeural",     # Young female voice in Spanish
    "de": "de-DE-AmalaNeural",     # Younger sounding German voice
    "ja": "ja-JP-MayuNeural",      # Young, soft-spoken Japanese voice
}

async def _synthesize(text: str, voice: str, path: str) -> None:
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(path)


def text_to_speech(text: str, language: str = "en"):
    """
    Synthesize `text` and return the path to a temporary mp3 file.
    Returns None if synthesis fails or produces an empty file.
    """
    if not text or not text.strip():
        print("[TTS ERROR] Empty text, nothing to synthesize.")
        return None

    voice = VOICE_MAP.get(language, VOICE_MAP["en"])
    fd, path = tempfile.mkstemp(suffix=".mp3")
    os.close(fd)

    error_holder = {}

    def run_in_thread():
        # Windows 专用：修复 asyncio 事件循环策略
        if os.name == "nt":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

        new_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(new_loop)
        try:
            new_loop.run_until_complete(_synthesize(text, voice, path))
        except Exception as e:
            error_holder["error"] = e
        finally:
            new_loop.close()

    t = threading.Thread(target=run_in_thread)
    t.start()
    t.join()

    if "error" in error_holder:
        print(f"[TTS ERROR] Synthesis failed: {error_holder['error']}")
        if os.path.exists(path):
            os.remove(path)
        return None

    if not os.path.exists(path):
        print("[TTS ERROR] Output file was not created.")
        return None

    size = os.path.getsize(path)
    if size == 0:
        print("[TTS ERROR] Output file is 0 bytes (no audio). Possible network issue.")
        os.remove(path)
        return None

    print(f"[TTS OK] {size} bytes written to {path} (voice={voice})")
    return path


# ---------------------------------------------------------------- STT 香港地名词典
HK_PLACE_ALIASES = {
    # 尖沙咀
    "尖沙嘴": "尖沙咀", "尖吵咀": "尖沙咀", "煎沙咀": "尖沙咀",
    "tsim sha tsui": "尖沙咀", "tsim sha zui": "尖沙咀",
    "chim sha tsui": "尖沙咀", "chim sha chui": "尖沙咀",
    # 旺角
    "王角": "旺角", "网角": "旺角",
    "mong kok": "旺角", "wang jiao": "旺角",
    # 铜锣湾
    "同罗湾": "銅鑼灣", "铜罗湾": "銅鑼灣",
    "causeway bay": "銅鑼灣", "cow loon bay": "銅鑼灣",
    # 中环
    "中環": "中環", "中环": "中環",
    "central": "中環", "jing wan": "中環",
    # 油麻地
    "油马地": "油麻地",
    "yau ma tei": "油麻地", "yau ma di": "油麻地",
    # 九龙
    "九龍": "九龍", "九龙": "九龍",
    "kowloon": "九龍", "gao lung": "九龍",
    # 香港站/机场
    "赤鱲角": "赤鱲角", "赤腊角": "赤鱲角",
    "chek lap kok": "赤鱲角",
    "西九": "西九龍", "西九龙": "西九龍",
    # 启德
    "啟德": "啟德", "启德": "啟德",
    "kai tak": "啟德",
    # 将军澳
    "將軍澳": "將軍澳", "将军澳": "將軍澳",
    "tsing yi": "青衣", "ting yi": "青衣",
}

HK_CANONICAL_PLACES = [
    "尖沙咀", "旺角", "銅鑼灣", "中環", "金鐘", "灣仔", "油麻地", "佐敦",
    "深水埗", "九龍塘", "黃大仙", "觀塘", "西營盤", "上環", "堅尼地城",
    "筲箕灣", "杏花邨", "將軍澳", "調景嶺", "青衣", "荃灣", "屯門",
    "元朗", "天水圍", "大埔", "沙田", "馬鞍山", "啟德", "西九龍", "赤鱲角", "顯徑"
]


def _fix_hk_places(text: str) -> str:
    """把误听的香港地名纠正为标准写法"""
    if not text:
        return text
    lowered = text.lower()

    # 1. 直接别名替换
    for wrong, right in HK_PLACE_ALIASES.items():
        if wrong.lower() in lowered:
            text = re.sub(re.escape(wrong), right, text, flags=re.IGNORECASE)
            lowered = text.lower()

    # 2. 模糊匹配：如果句子里出现近似音节，替成标准地名
    for place in HK_CANONICAL_PLACES:
        for token in re.findall(r"[\u4e00-\u9fffA-Za-z]+", text):
            if 2 <= len(token) <= 4 and token != place:
                ratio = difflib.SequenceMatcher(None, token, place).ratio()
                if ratio > 0.6 and ratio < 1.0:
                    text = text.replace(token, place)
                    break
    return text


# ---------------------------------------------------------------- STT 主函数
def speech_to_text(audio_file_path: str, language: str = "en") -> str:
    """
    英文界面强制中文识别；其他语言使用对应语言识别。
    """
    r = sr.Recognizer()
    with sr.AudioFile(audio_file_path) as source:
        audio = r.record(source)

    raw = ""
    if language == "en":
        candidates = ["yue-HK", "zh-HK", "zh-CN", "en-US"]
        for lang_code in candidates:
            try:
                raw = r.recognize_google(audio, language=lang_code)
                print(f"[STT EN] {lang_code} -> {raw}")
                break
            except sr.UnknownValueError:
                continue
            except sr.RequestError:
                continue
    else:
        try:
            raw = r.recognize_google(audio, language=language)
            print(f"[STT {language}] -> {raw}")
        except sr.UnknownValueError:
            print(f"[STT {language}] -> (no result)")
        except sr.RequestError as exc:
            print(f"[STT ERROR] {exc}")
    return raw