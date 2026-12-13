# abchat (Python Edition)

Full-stack Python conversion of `abchat` built with **FastAPI**, **SQLite**, **Jinja2**, and **WebSockets**.

## Run Locally

```bash
cd abchat-python
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000** in your browser.

### Demo Login
- **Email:** `demo@abchat.local`
- **Password:** `abchat123`

Or create a new account on `/auth`.

### Optional AI Keys
Set `OPENAI_API_KEY` or `GEMINI_API_KEY` in `abchat-python/.env` for cloud LLM translation/transcription. Without keys, the app uses its built-in offline translation and speech synthesis fallback.

## Run Tests

```bash
python -m pytest -v
```
