# Render / Gunicorn 使用這個檔案內的 app 變數：run:app
# eventlet 必須盡量早一點 monkey_patch，WebSocket 在 Render 才比較穩。
try:
    import eventlet
    eventlet.monkey_patch()
except Exception:
    pass

import os
from app import create_app, socketio
from app.sockets import events  # noqa: F401  確保 SocketIO 事件有被註冊

app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    socketio.run(
        app,
        host="0.0.0.0",
        port=port,
        debug=os.getenv("FLASK_ENV") != "production",
    )
