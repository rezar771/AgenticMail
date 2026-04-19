import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
ALLOWED_USER_ID = int(os.getenv("ALLOWED_USER_ID", "0"))

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CRED_FILE = os.path.join(BASE_DIR, "credentials.json")
TOKEN_FILE = os.path.join(BASE_DIR, "token.json")
SENT_LOG = os.path.join(BASE_DIR, "sent.log")
ATTACH_DIR = os.path.join(BASE_DIR, "attachments")
os.makedirs(ATTACH_DIR, exist_ok=True)

GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",
]

OLLAMA_OPTIONS = {
    "temperature": 0.3,
    "num_ctx": 4096,
    "num_predict": 512,
}
OLLAMA_KEEP_ALIVE = "30m"

MAX_FETCH = 30
IMPORTANCE_THRESHOLD = 4

if not TELEGRAM_TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN missing in .env")
if not ALLOWED_USER_ID:
    raise RuntimeError("ALLOWED_USER_ID missing in .env")
