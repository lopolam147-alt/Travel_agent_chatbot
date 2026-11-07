"""Speech-to-text and text-to-speech helpers."""
from __future__ import annotations
import asyncio
import os
import tempfile
import time

import edge_tts
import speech_recognition as sr

# ---------------------------------------------------------------- TTS
VOICE_MAP = {
    "en": "en-US-JennyNeural",
    "zh-CN": "zh-CN-XiaoxiaoNeural",  # Mainland (Simplified)
    "zh-TW": "zh-TW-HsiaoChenNeural", # Taiwan (Traditional)
    "zh-HK": "zh-HK-HiuMaanNeural",   # Hong Kong (Traditional/Cantonese)
    "fr": "fr-FR-DeniseNeural",
    "es": "es-ES-ElviraNeural",
    "de": "de-DE-KatjaNeural",
    "ja": "ja-JP-NanamiNeural",
}

async def _synthesize(text: str, voice: str, path: str) -> None:
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(path)


def text_to_speech(text: str, language: str = "en") -> str:
    """Synthesize `text` and return the path to a temporary mp3 file."""
    voice = VOICE_MAP.get(language, VOICE_MAP["en"])
    path = os.path.join(tempfile.gettempdir(),
                        f"tts_{int(time.time() * 1000)}.mp3")
    asyncio.run(_synthesize(text, voice, path))
    return path

# ---------------------------------------------------------------- STT
def speech_to_text(audio_file_path: str, language: str = "en") -> str:
    """Transcribe an audio file to text. Uses Google's free STT."""
    r = sr.Recognizer()
    with sr.AudioFile(audio_file_path) as source:
        audio = r.record(source)
    try:
        return r.recognize_google(audio, language=language)
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as exc:
        return f"Speech recognition error: {exc}"

# May need to correct voice problem by here first