import random
import time
import uuid
from threading import RLock
from typing import Optional
from app.core.constants import GameConfig
from app.core.exceptions import Result

active_rooms: dict[str, dict] = {}
_room_lock = RLock()


def get_new_target(exclude_word: Optional[str] = None) -> str:
    pool = [w for w in GameConfig.WORD_BANK if w != exclude_word]
    return random.choice(pool or GameConfig.WORD_BANK)


def _new_player_state() -> dict:
    return {
        "score": 0,
        "current_target": get_new_target(),
        "guesses": [],
        "wrong_count": 0,
    }


def sanitize_room_id(room_id: str) -> str:
    room_id = str(room_id or "").strip()
    return "".join(ch for ch in room_id if ch.isalnum() or ch in "-_")[:24]


def get_public_rooms() -> list[dict]:
    with _room_lock:
        rooms = []
        for room_id, room in active_rooms.items():
            if room_id.startswith("single_") or room.get("is_private"):
                continue
            rooms.append({
                "room_id": room_id,
                "player_count": len(room.get("players", {})),
                "max_players": room.get("max_players", 10),
                "players": list(room.get("players", {}).keys()),
                "is_playing": room.get("is_playing", False),
                "host": room.get("host", ""),
                "mode": room.get("mode", "lobby"),
            })
        return rooms


def create_room(room_id: str, username: str, max_players: int = 10, is_private: bool = False) -> Result:
    room_id = sanitize_room_id(room_id)
    username = str(username or "").strip()
    if not username:
        return Result.failure("請先登入帳號")
    if not room_id:
        return Result.failure("房間號碼不能為空")
    if room_id.startswith("single_"):
        return Result.failure("不能使用 single_ 開頭的房號")
    try:
        max_players = int(max_players)
    except (TypeError, ValueError):
        max_players = 10
    if not 2 <= max_players <= 10:
        return Result.failure("人數上限必須在 2 到 10 人之間")

    with _room_lock:
        if room_id in active_rooms:
            return Result.failure("該房間已存在，請換一個房號")
        active_rooms[room_id] = {
            "players": {username: _new_player_state()},
            "host": username,
            "mode": "lobby",
            "is_playing": False,
            "max_players": max_players,
            "is_private": bool(is_private),
            "session_id": "",
            "created_at": time.time(),
        }
        return Result.success(active_rooms[room_id])


def join_room(room_id: str, username: str) -> Result:
    room_id = sanitize_room_id(room_id)
    username = str(username or "").strip()
    if not username:
        return Result.failure("請先登入帳號")
    if not room_id:
        return Result.failure("房間號碼不能為空")

    with _room_lock:
        if room_id not in active_rooms:
            if room_id.startswith("single_"):
                active_rooms[room_id] = {
                    "players": {},
                    "host": username,
                    "mode": "single",
                    "is_playing": True,
                    "max_players": 1,
                    "is_private": True,
                    "session_id": str(uuid.uuid4()),
                    "created_at": time.time(),
                }
            else:
                return Result.failure("房間不存在，請確認房號是否正確")

        room = active_rooms[room_id]
        if room.get("is_playing") and room.get("mode") in {"frenzy", "battle"} and username not in room["players"]:
            return Result.failure("該房間遊戲已經開始，請等待下一局")
        if username not in room["players"]:
            if len(room["players"]) >= room.get("max_players", 10):
                return Result.failure(f"該房間已滿（上限 {room.get('max_players', 10)} 人）")
            room["players"][username] = _new_player_state()
        return Result.success(room)


def leave_room(room_id: str, username: str) -> Result:
    room_id = sanitize_room_id(room_id)
    with _room_lock:
        if room_id not in active_rooms:
            return Result.failure("找不到房間")
        room = active_rooms[room_id]
        room.get("players", {}).pop(username, None)
        if not room.get("players"):
            del active_rooms[room_id]
            return Result.success(None)
        if room.get("host") == username:
            room["host"] = next(iter(room["players"].keys()))
        return Result.success(room)


def start_multiplayer_game(room_id: str, username: str, mode: str) -> Result:
    room_id = sanitize_room_id(room_id)
    mode = mode if mode in {"frenzy", "battle"} else "frenzy"
    with _room_lock:
        if room_id not in active_rooms:
            return Result.failure("找不到房間")
        room = active_rooms[room_id]
        if room.get("host") != username:
            return Result.failure("只有房主可以開始遊戲")
        if len(room.get("players", {})) < 1:
            return Result.failure("房間內沒有玩家")

        room["is_playing"] = True
        room["mode"] = mode
        room["session_id"] = str(uuid.uuid4())
        room["started_at"] = time.time()
        room["current_round"] = 1
        room["battle_target"] = get_new_target() if mode == "battle" else ""
        room["battle_guesses"] = []
        for p_state in room["players"].values():
            p_state.update(_new_player_state())
        return Result.success(room)


def end_multiplayer_game(room_id: str) -> Result:
    room_id = sanitize_room_id(room_id)
    with _room_lock:
        if room_id not in active_rooms:
            return Result.failure("找不到房間")
        room = active_rooms[room_id]
        final_scores = {user: dict(info) for user, info in room["players"].items()}
        room["is_playing"] = False
        room["mode"] = "lobby"
        room["session_id"] = str(uuid.uuid4())
        room["battle_guesses"] = []
        room["battle_target"] = ""
        for user in room["players"]:
            room["players"][user] = _new_player_state()
        return Result.success({"room": room, "final_scores": final_scores})


def get_room(room_id: str) -> Optional[dict]:
    return active_rooms.get(sanitize_room_id(room_id))


def get_player_target(room_id: str, username: str) -> str:
    room = get_room(room_id)
    if not room:
        return ""
    if room.get("mode") == "battle":
        return room.get("battle_target", "")
    return room.get("players", {}).get(username, {}).get("current_target", "")


def get_player_guesses(room_id: str, username: str) -> list[str]:
    room = get_room(room_id)
    if not room:
        return []
    return room.get("players", {}).get(username, {}).get("guesses", [])


def add_player_guess(room_id: str, username: str, guess: str) -> None:
    room = get_room(room_id)
    if room and username in room.get("players", {}):
        room["players"][username].setdefault("guesses", []).append(guess.upper())


def player_scored(room_id: str, username: str) -> Result:
    room = get_room(room_id)
    if not room or username not in room.get("players", {}):
        return Result.failure("找不到房間或玩家")
    p_state = room["players"][username]
    old_target = p_state.get("current_target")
    p_state["score"] = int(p_state.get("score", 0)) + 1
    p_state["current_target"] = get_new_target(old_target)
    p_state["guesses"] = []
    p_state["wrong_count"] = 0
    return Result.success(room["players"])


def skip_player_word(room_id: str, username: str) -> Result:
    room = get_room(room_id)
    if not room or username not in room.get("players", {}):
        return Result.failure("找不到房間或玩家")
    p_state = room["players"][username]
    old_target = p_state.get("current_target")
    p_state["current_target"] = get_new_target(old_target)
    p_state["guesses"] = []
    p_state["wrong_count"] = 0
    return Result.success(room["players"])


def scoreboard_for_room(room_id: str) -> dict:
    room = get_room(room_id)
    if not room:
        return {}
    if room.get("mode") == "battle":
        guesses = room.get("battle_guesses", [])
        return {
            user: {
                "score": info.get("score", 0),
                "guess_count": sum(1 for g in guesses if g.get("username") == user),
            }
            for user, info in room.get("players", {}).items()
        }
    return {
        user: {"score": info.get("score", 0)}
        for user, info in room.get("players", {}).items()
    }
