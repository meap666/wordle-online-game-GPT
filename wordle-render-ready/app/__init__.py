from pathlib import Path
import os
from flask import Flask
from flask_socketio import SocketIO
from app.core.config import AppConfig
from app.models.orm import db

BASE_DIR = Path(__file__).resolve().parent

socketio = SocketIO(
    cors_allowed_origins="*",
    async_mode=os.getenv("SOCKETIO_ASYNC_MODE", "eventlet"),
    ping_timeout=60,
    ping_interval=25,
)


def create_app() -> Flask:
    flask_app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
        static_url_path="/static",
    )
    flask_app.config.from_object(AppConfig)

    db.init_app(flask_app)
    socketio.init_app(flask_app)

    from app.api.routes import main_bp
    flask_app.register_blueprint(main_bp)

    with flask_app.app_context():
        db.create_all()

    return flask_app
