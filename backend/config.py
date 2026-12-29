import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
KB_DIR = BASE_DIR / "recb_knowledge_base"
UPLOADED_NOTICES_DIR = KB_DIR / "uploaded_notices"
DATA_DIR = Path(__file__).resolve().parent / "data"

load_dotenv(Path(__file__).resolve().parent / ".env", override=True)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001").strip()
ENABLE_GEMINI_EMBEDDINGS = os.getenv("ENABLE_GEMINI_EMBEDDINGS", "false").strip().lower() == "true"

AGENTROUTER_API_KEY = os.getenv("AGENTROUTER_API_KEY", "").strip()
AGENTROUTER_BASE_URL = os.getenv("AGENTROUTER_BASE_URL", "https://agentrouter.org/v1").strip()
AGENTROUTER_MODEL = os.getenv("AGENTROUTER_MODEL", "gpt-4o-mini").strip()

ADMIN_KEY = os.getenv("ADMIN_KEY", "").strip()
GOOGLE_SHEET_WEBHOOK_URL = os.getenv("GOOGLE_SHEET_WEBHOOK_URL", "").strip()

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
GITHUB_REPO = os.getenv("GITHUB_REPO", "").strip()
GITHUB_BRANCH = os.getenv("GITHUB_BRANCH", "main").strip()

_raw_origins = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,https://recb-ai-assistant.onrender.com",
)
ALLOWED_ORIGINS = [o.strip() for o in _raw_origins.split(",") if o.strip()]
