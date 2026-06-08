from flask import Blueprint, jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash
from app.models.orm import GameRecord, Player, db

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    return render_template("index.html")


@main_bp.route("/healthz")
def healthz():
    return "ok", 200


@main_bp.route("/api/current_user")
def current_user():
    username = session.get("username")
    if not username:
        return jsonify({"status": "guest"}), 200
    player = Player.query.filter_by(username=username).first()
    if not player:
        session.pop("username", None)
        return jsonify({"status": "guest"}), 200
    return jsonify({
        "status": "success",
        "username": player.username,
        "total_score": player.total_score,
    }), 200


@main_bp.route("/api/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    if len(username) < 2 or len(username) > 30:
        return jsonify({"status": "error", "message": "帳號長度需為 2 到 30 字"}), 400
    if len(password) < 4:
        return jsonify({"status": "error", "message": "密碼至少 4 個字"}), 400
    if Player.query.filter_by(username=username).first():
        return jsonify({"status": "error", "message": "此帳號已經被註冊"}), 400

    player = Player(
        username=username,
        password_hash=generate_password_hash(password, method="pbkdf2:sha256"),
    )
    db.session.add(player)
    db.session.commit()
    return jsonify({"status": "success", "message": "註冊成功，請登入"}), 201


@main_bp.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    player = Player.query.filter_by(username=username).first()
    if not player or not check_password_hash(player.password_hash, password):
        return jsonify({"status": "error", "message": "帳號或密碼錯誤"}), 401

    session["username"] = player.username
    return jsonify({
        "status": "success",
        "message": "登入成功",
        "username": player.username,
        "total_score": player.total_score,
    }), 200


@main_bp.route("/api/logout", methods=["POST"])
def logout():
    session.pop("username", None)
    return jsonify({"status": "success", "message": "已登出"}), 200


@main_bp.route("/api/leaderboard")
def leaderboard():
    board_type = request.args.get("type", "total_score")
    column = Player.total_score
    if board_type == "frenzy_wins":
        column = Player.frenzy_wins
    elif board_type == "battle_wins":
        column = Player.battle_wins
    players = Player.query.order_by(column.desc(), Player.username.asc()).limit(10).all()
    return jsonify([
        {
            "username": p.username,
            "score": getattr(p, board_type if board_type in {"frenzy_wins", "battle_wins"} else "total_score"),
        }
        for p in players
    ]), 200


@main_bp.route("/api/account_info")
def account_info():
    username = request.args.get("username") or session.get("username")
    if not username:
        return jsonify({"status": "error", "message": "請先登入"}), 401
    player = Player.query.filter_by(username=username).first()
    if not player:
        return jsonify({"status": "error", "message": "找不到玩家"}), 404

    records = GameRecord.query.filter_by(player_id=player.id).order_by(GameRecord.created_at.desc()).limit(10).all()
    return jsonify({
        "status": "success",
        "username": player.username,
        "total_score": player.total_score,
        "games_played": player.games_played,
        "games_won": player.games_won,
        "frenzy_wins": player.frenzy_wins,
        "battle_wins": player.battle_wins,
        "recent_games": [
            {
                "mode": r.mode,
                "score": r.score,
                "is_win": r.is_win,
                "date": r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else "",
            }
            for r in records
        ],
    }), 200
