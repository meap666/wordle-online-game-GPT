import time
from flask import current_app, request, session
from flask_socketio import emit, join_room, leave_room as socket_leave_room
from app import socketio, db
from app.core.constants import GameConfig
from app.models.orm import GameRecord, Player
from app.services.battle_service import handle_battle_guess, next_battle_round
from app.services.game_service import check_wordle_guess, normalize_guess
from app.services.room_service import (
    add_player_guess,
    end_multiplayer_game,
    get_player_guesses,
    get_player_target,
    get_public_rooms,
    get_room,
    join_room as manager_join_room,
    create_room as manager_create_room,
    leave_room as manager_leave_room,
    player_scored,
    sanitize_room_id,
    scoreboard_for_room,
    skip_player_word,
    start_multiplayer_game,
)

online_connections: dict[str, dict] = {}


def _username(data: dict | None = None) -> str:
    data = data or {}
    return session.get("username") or str(data.get("username", "")).strip()


def _emit_rooms_list():
    socketio.emit("update_rooms_list", get_public_rooms())


def _emit_waiting_room(room_id: str):
    room = get_room(room_id)
    if not room:
        return
    socketio.emit("update_waiting_room", {
        "room_id": room_id,
        "players": list(room.get("players", {}).keys()),
        "host": room.get("host", ""),
        "is_playing": room.get("is_playing", False),
        "mode": room.get("mode", "lobby"),
    }, to=room_id)
    socketio.emit("update_scoreboard", scoreboard_for_room(room_id), to=room_id)


def _require_player(username: str) -> Player | None:
    if not username:
        return None
    return Player.query.filter_by(username=username).first()


@socketio.on("connect")
def on_connect():
    emit("connected", {"status": "ok"})


@socketio.on("disconnect")
def on_disconnect():
    sid = getattr(request, "sid", "")
    connection = online_connections.pop(sid, None)
    if not connection:
        return
    room_id = connection.get("room_id")
    username = connection.get("username")
    if room_id and username and not room_id.startswith("single_"):
        result = manager_leave_room(room_id, username)
        socket_leave_room(room_id)
        if result.is_success and result.data:
            _emit_waiting_room(room_id)
        _emit_rooms_list()


@socketio.on("get_rooms_list")
def handle_get_rooms_list():
    emit("update_rooms_list", get_public_rooms())


@socketio.on("join_single_player")
def handle_join_single(data):
    username = _username(data)
    player = _require_player(username)
    if not player:
        emit("join_error", {"message": "請先註冊並登入"})
        return
    room_id = f"single_{username}"
    result = manager_join_room(room_id, username)
    if not result.is_success:
        emit("join_error", {"message": result.error_message})
        return
    join_room(room_id)
    online_connections[getattr(request, "sid", "")] = {"room_id": room_id, "username": username}
    emit("single_ready", {"room_id": room_id, "total_score": player.total_score})
    emit("update_total_score", {"total_score": player.total_score})


@socketio.on("create_room")
def handle_create_room(data):
    username = _username(data)
    player = _require_player(username)
    if not player:
        emit("join_error", {"message": "請先登入帳號"})
        return

    room_id = sanitize_room_id(data.get("room_id", ""))
    result = manager_create_room(
        room_id=room_id,
        username=username,
        max_players=data.get("max_players", 10),
        is_private=bool(data.get("is_private", False)),
    )
    if not result.is_success:
        emit("join_error", {"message": result.error_message})
        return

    join_room(room_id)
    online_connections[getattr(request, "sid", "")] = {"room_id": room_id, "username": username}
    emit("create_success", {"room_id": room_id})
    _emit_waiting_room(room_id)
    _emit_rooms_list()


@socketio.on("join_game")
def handle_join_game(data):
    username = _username(data)
    player = _require_player(username)
    if not player:
        emit("join_error", {"message": "請先登入帳號"})
        return

    room_id = sanitize_room_id(data.get("room_id", ""))
    result = manager_join_room(room_id, username)
    if not result.is_success:
        emit("join_error", {"message": result.error_message})
        return

    join_room(room_id)
    online_connections[getattr(request, "sid", "")] = {"room_id": room_id, "username": username}
    emit("join_success", {"room_id": room_id})
    _emit_waiting_room(room_id)
    _emit_rooms_list()


@socketio.on("leave_room")
def handle_leave_room(data):
    room_id = sanitize_room_id(data.get("room_id", ""))
    username = _username(data)
    if not room_id or not username:
        return
    online_connections.pop(getattr(request, "sid", ""), None)
    result = manager_leave_room(room_id, username)
    socket_leave_room(room_id)
    emit("left_room", {"room_id": room_id})
    if result.is_success and result.data:
        _emit_waiting_room(room_id)
    _emit_rooms_list()


@socketio.on("start_multiplayer_game")
def handle_start_game(data):
    room_id = sanitize_room_id(data.get("room_id", ""))
    username = _username(data)
    mode = data.get("mode", "frenzy")
    result = start_multiplayer_game(room_id, username, mode)
    if not result.is_success:
        emit("game_error", {"message": result.error_message})
        return

    room = result.data
    duration = 300 if mode == "battle" else 180
    end_time = int((time.time() + duration) * 1000)
    emit("update_scoreboard", scoreboard_for_room(room_id), to=room_id)
    emit("game_started", {
        "room_id": room_id,
        "mode": mode,
        "current_round": room.get("current_round", 1),
        "end_time": end_time,
    }, to=room_id)
    app_obj = current_app._get_current_object()
    if mode == "battle":
        socketio.start_background_task(battle_round_timer_task, room_id, 1, room["session_id"], app_obj)
    else:
        socketio.start_background_task(frenzy_timer_task, room_id, room["session_id"], app_obj)
    _emit_rooms_list()


@socketio.on("submit_guess")
def handle_submit_guess(data):
    room_id = sanitize_room_id(data.get("room_id", ""))
    username = _username(data)
    guess_word = normalize_guess(data.get("guess", ""))

    player = _require_player(username)
    if not player:
        emit("guess_error", {"message": "請先登入帳號"})
        return
    if not room_id:
        emit("guess_error", {"message": "找不到房間代號"})
        return
    if not guess_word:
        emit("guess_error", {"message": "請輸入單字"})
        return

    room = get_room(room_id)
    if not room and room_id.startswith("single_"):
        result = manager_join_room(room_id, username)
        if result.is_success:
            join_room(room_id)
            online_connections[getattr(request, "sid", "")] = {"room_id": room_id, "username": username}
            room = result.data
    if not room:
        emit("guess_error", {"message": "找不到房間，請重新進入遊戲"})
        return

    if room.get("mode") == "battle":
        result = handle_battle_guess(room_id, username, guess_word)
        if not result.is_success:
            emit("guess_error", {"message": result.error_message})
            return
        emit("battle_update_grid", {
            "guesses": result.data["guesses"],
            "new_guess": result.data["new_guess"],
        }, to=room_id)
        emit("update_scoreboard", scoreboard_for_room(room_id), to=room_id)
        if result.data["round_over"]:
            emit("battle_round_over", {
                "winner": result.data["winner"],
                "target": result.data["target"],
                "next_round_delay": 5,
            }, to=room_id)
            app_obj = current_app._get_current_object()
            socketio.start_background_task(battle_round_delay_task, room_id, app_obj)
        return

    guesses = get_player_guesses(room_id, username)
    if len(guesses) >= GameConfig.MAX_GUESSES:
        skip_player_word(room_id, username)
        emit("guess_error", {"message": "已猜滿 6 次，系統已更換下一題"})
        return
    if guess_word in guesses:
        emit("guess_error", {"message": GameConfig.MSG_ALREADY_GUESSED})
        return

    target_word = get_player_target(room_id, username)
    judge = check_wordle_guess(target_word, guess_word)
    if not judge.is_success:
        emit("guess_error", {"message": judge.error_message})
        return

    add_player_guess(room_id, username, guess_word)
    guesses = get_player_guesses(room_id, username)
    payload = dict(judge.data)
    payload["guess_count"] = len(guesses)
    payload["max_guesses"] = GameConfig.MAX_GUESSES

    if payload["is_correct"]:
        player.total_score += 1
        player.games_played += 1
        player.games_won += 1
        record = GameRecord(player_id=player.id, score=1, wrong_count=max(0, len(guesses) - 1), mode=room.get("mode", "single"), is_win=True)
        db.session.add(record)
        db.session.commit()
        score_result = player_scored(room_id, username)
        if score_result.is_success:
            emit("update_scoreboard", scoreboard_for_room(room_id), to=room_id)
        emit("update_total_score", {"total_score": player.total_score})
    elif len(guesses) >= GameConfig.MAX_GUESSES:
        player.games_played += 1
        db.session.add(GameRecord(player_id=player.id, score=0, wrong_count=GameConfig.MAX_GUESSES, mode=room.get("mode", "single"), is_win=False))
        db.session.commit()
        skip_player_word(room_id, username)
        payload["guesses_exhausted"] = True
        payload["target"] = target_word

    emit("guess_result", payload)


@socketio.on("skip_word")
def handle_skip_word(data):
    room_id = sanitize_room_id(data.get("room_id", ""))
    username = _username(data)
    if room_id and username:
        skip_player_word(room_id, username)
        emit("word_skipped", {"message": "已換下一題"})


@socketio.on("get_admin_target")
def handle_get_admin_target(data):
    room_id = sanitize_room_id(data.get("room_id", ""))
    username = _username(data)
    if username == "will" and room_id:
        emit("admin_target_word", {"target": get_player_target(room_id, username)})


def frenzy_timer_task(room_id: str, session_id: str, app):
    socketio.sleep(180)
    with app.app_context():
        room = get_room(room_id)
        if not room or room.get("session_id") != session_id or room.get("mode") != "frenzy":
            return
        result = end_multiplayer_game(room_id)
        if not result.is_success:
            return
        final_scores = result.data["final_scores"]
        max_score = max([info.get("score", 0) for info in final_scores.values()] or [0])
        winners = [user for user, info in final_scores.items() if info.get("score", 0) == max_score and max_score > 0]

        for user, info in final_scores.items():
            player = Player.query.filter_by(username=user).first()
            if player:
                is_win = user in winners
                if is_win:
                    player.frenzy_wins += 1
                db.session.add(GameRecord(player_id=player.id, score=info.get("score", 0), mode="frenzy", is_win=is_win))
        db.session.commit()

        socketio.emit("frenzy_game_over", {"players": final_scores, "winners": winners}, to=room_id)
        _emit_waiting_room(room_id)
        _emit_rooms_list()


def battle_round_timer_task(room_id: str, round_number: int, session_id: str, app):
    socketio.sleep(300)
    with app.app_context():
        room = get_room(room_id)
        if not room:
            return
        if not (room.get("is_playing") and room.get("mode") == "battle" and room.get("current_round") == round_number and room.get("session_id") == session_id):
            return
        socketio.emit("battle_round_over", {
            "winner": None,
            "target": room.get("battle_target", ""),
            "next_round_delay": 5,
        }, to=room_id)
        socketio.start_background_task(battle_round_delay_task, room_id, app)


def battle_round_delay_task(room_id: str, app):
    socketio.sleep(5)
    with app.app_context():
        result = next_battle_round(room_id)
        if not result.is_success:
            return
        if result.data.get("game_over"):
            final_scores = result.data["final_scores"]
            winners = result.data["winners"]
            for user, info in final_scores.items():
                player = Player.query.filter_by(username=user).first()
                if player:
                    is_win = user in winners
                    if is_win:
                        player.battle_wins += 1
                    db.session.add(GameRecord(player_id=player.id, score=info.get("score", 0), mode="battle", is_win=is_win))
            db.session.commit()
            socketio.emit("battle_game_over", {"winners": winners, "final_scores": final_scores}, to=room_id)
            _emit_waiting_room(room_id)
            _emit_rooms_list()
            return

        room = result.data["room"]
        end_time = int((time.time() + 300) * 1000)
        socketio.emit("battle_next_round", {
            "current_round": result.data["current_round"],
            "end_time": end_time,
        }, to=room_id)
        socketio.emit("update_scoreboard", scoreboard_for_room(room_id), to=room_id)
        socketio.start_background_task(
            battle_round_timer_task,
            room_id,
            result.data["current_round"],
            room["session_id"],
            app,
        )
