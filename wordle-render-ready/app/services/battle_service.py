from app.core.exceptions import Result
from app.services.game_service import check_wordle_guess, normalize_guess
from app.services.room_service import active_rooms, get_new_target, sanitize_room_id


def handle_battle_guess(room_id: str, username: str, guess_word: str) -> Result:
    room_id = sanitize_room_id(room_id)
    guess = normalize_guess(guess_word)
    if room_id not in active_rooms:
        return Result.failure("找不到房間")
    room = active_rooms[room_id]
    if not room.get("is_playing") or room.get("mode") != "battle":
        return Result.failure("大亂鬥尚未開始")
    if username not in room.get("players", {}):
        return Result.failure("你不在這個房間內")

    guesses = room.setdefault("battle_guesses", [])
    if any(g.get("word") == guess for g in guesses):
        return Result.failure("這個單字本回合已經被猜過了")

    target = room.get("battle_target", "")
    judge = check_wordle_guess(target, guess)
    if not judge.is_success:
        return judge

    entry = {
        "username": username,
        "word": guess,
        "details": judge.data["details"],
        "is_correct": judge.data["is_correct"],
    }
    guesses.append(entry)

    data = {
        "guesses": guesses,
        "new_guess": entry,
        "round_over": False,
        "winner": None,
        "target": target,
    }
    if judge.data["is_correct"]:
        room["players"][username]["score"] = int(room["players"][username].get("score", 0)) + 1
        data["round_over"] = True
        data["winner"] = username
    return Result.success(data)


def next_battle_round(room_id: str) -> Result:
    room_id = sanitize_room_id(room_id)
    if room_id not in active_rooms:
        return Result.failure("找不到房間")
    room = active_rooms[room_id]
    current_round = int(room.get("current_round", 1))

    if current_round >= 3:
        final_scores = {user: dict(info) for user, info in room.get("players", {}).items()}
        max_score = max([info.get("score", 0) for info in final_scores.values()] or [0])
        winners = [user for user, info in final_scores.items() if info.get("score", 0) == max_score and max_score > 0]
        room["is_playing"] = False
        room["mode"] = "lobby"
        room["battle_guesses"] = []
        room["battle_target"] = ""
        room["current_round"] = 1
        for info in room.get("players", {}).values():
            info["score"] = 0
            info["guesses"] = []
        return Result.success({"game_over": True, "winners": winners, "final_scores": final_scores})

    room["current_round"] = current_round + 1
    room["battle_guesses"] = []
    room["battle_target"] = get_new_target(room.get("battle_target"))
    return Result.success({"game_over": False, "current_round": room["current_round"], "room": room})
