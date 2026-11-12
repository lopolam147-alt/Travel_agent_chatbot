"""Username & Password Authentication."""
import hashlib
import json
from pathlib import Path

PROFILES = Path("data/users.json")

def _load_all() -> dict:
    if not PROFILES.exists(): 
        return {}
    try:
        return json.loads(PROFILES.read_text(encoding="utf-8"))
    except Exception:
        return {}

def _save_all(data: dict):
    PROFILES.parent.mkdir(parents=True, exist_ok=True)
    PROFILES.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()

def get_username(uid: str) -> str | None:
    """通过 uid 找回用户名"""
    all_users = _load_all()
    for username, data in all_users.items():
        if data["uid"] == uid:
            return username
    return None

def register_user(username: str, password: str) -> dict:
    username = username.strip().lower()
    if not username or not password:
        return {"ok": False, "error": "Username and password cannot be empty."}
    
    all_users = _load_all()
    if username in all_users:
        return {"ok": False, "error": "Username already exists. Please login."}
    
    uid = _hash(username)[:8]
    all_users[username] = {
        "uid": uid,
        "password": _hash(password),
        "prefs": None
    }
    _save_all(all_users)
    return {"ok": True, "uid": uid, "username": username}

def login_user(username: str, password: str) -> dict:
    username = username.strip().lower()
    all_users = _load_all()
    
    if username not in all_users:
        return {"ok": False, "error": "User not found."}
    
    user_data = all_users[username]
    if user_data["password"] != _hash(password):
        return {"ok": False, "error": "Incorrect password."}
    
    return {"ok": True, "uid": user_data["uid"], "prefs": user_data.get("prefs"), "username": username}

def save_profile(uid: str, prefs: dict):
    all_users = _load_all()
    for username, data in all_users.items():
        if data["uid"] == uid:
            all_users[username]["prefs"] = prefs
            _save_all(all_users)
            return

def load_profile(uid: str) -> dict | None:
    all_users = _load_all()
    for username, data in all_users.items():
        if data["uid"] == uid:
            return data.get("prefs")
    return None

def save_gps(uid: str, gps_data: dict):
    """Saves the user's GPS coordinates to the database."""
    all_users = _load_all()
    for username, data in all_users.items():
        if data["uid"] == uid:
            all_users[username]["gps"] = gps_data
            _save_all(all_users)
            return

def load_gps(uid: str) -> dict | None:
    """Loads the user's saved GPS coordinates."""
    all_users = _load_all()
    for username, data in all_users.items():
        if data["uid"] == uid:
            return data.get("gps")
    return None