import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(BACKEND_DIR / ".env")

MODEL = os.environ.get("GROQ_MODEL") or "openai/gpt-oss-20b"
index_setting = os.environ.get("DEVASSIST_INDEX_PATH")
INDEX_PATH = (BACKEND_DIR / Path(index_setting)).resolve() if index_setting else None
if INDEX_PATH is not None:
    INDEX_PATH = INDEX_PATH.with_name(
        INDEX_PATH.name + ".turbovec"
    )

ACCOUNTS_PATH = (BACKEND_DIR / os.environ.get("MINDBRIDGE_ACCOUNTS_PATH", "data/accounts.sqlite3")).resolve()
WORKSPACE_PATH = (BACKEND_DIR / os.environ.get("MINDBRIDGE_WORKSPACE_PATH", "data/workspace.sqlite3")).resolve()
ALLOWED_ORIGINS = {
    origin.strip()
    for origin in os.environ.get(
        "DEVASSIST_ALLOWED_ORIGINS",
        "http://localhost:7498,http://127.0.0.1:7498",
    ).split(",")
    if origin.strip()
}
