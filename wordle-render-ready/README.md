# Wordle 多人線上猜字遊戲 Render 版

這份資料夾已整理成 Render 可直接部署的 Flask-SocketIO 專案。

## 已處理的部署重點

- `Procfile`：Render 可用 `gunicorn --worker-class eventlet -w 1 run:app` 啟動。
- `runtime.txt`：固定 Python 3.11.9，避免 Python 3.13 與 eventlet 相容性問題。
- `requirements.txt`：補齊 Flask、Flask-SocketIO、SQLAlchemy、eventlet、gunicorn、psycopg2-binary。
- `DATABASE_URL`：支援 PostgreSQL；沒有設定時會使用本機 SQLite。
- 靜態檔案：CSS/JS 使用 Flask 的 `url_for('static', ...)`，避免 Render 上 MIME type / Not Found 問題。
- SocketIO：前後端事件重新整理，包含建立房間、加入房間、單人模式 Enter 送出、多人計分板、Battle 同題搶答。

## Render 設定

Build Command：

```bash
pip install -r requirements.txt
```

Start Command：

```bash
gunicorn --worker-class eventlet -w 1 run:app
```

Environment Variables 建議設定：

```text
SECRET_KEY=任意一串很長的亂數
FLASK_ENV=production
DATABASE_URL=你的 PostgreSQL 連線字串（可選）
```

沒有 `DATABASE_URL` 也可以跑，但 Render 免費 Web Service 的檔案系統可能會在重啟或重新部署後遺失 SQLite 資料；正式展示建議接 PostgreSQL、Supabase 或 Neon。

## 本機測試

Windows PowerShell：

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py
```

macOS / Linux：

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python run.py
```

打開：

```text
http://127.0.0.1:5000
```

## 增加合法單字

- `app/data/answers.txt`：會被抽成答案的單字。
- `app/data/valid_words.txt`：允許玩家猜的合法單字。

格式一行一個即可，例如：

```text
APPLE
ZONES
CRANE
```

只接受 5 個英文字母，系統會自動轉成大寫。
