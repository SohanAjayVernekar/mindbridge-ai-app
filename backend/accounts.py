import hashlib
import hmac
import logging
import re
import secrets
import sqlite3
from contextlib import closing
from threading import Lock, Semaphore
from time import monotonic, time
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from starlette.requests import HTTPConnection

from config import ACCOUNTS_PATH, ALLOWED_ORIGINS

router = APIRouter(prefix="/auth")
SESSION_COOKIE = "mindbridge_session"
SESSION_AGE = 7 * 24 * 60 * 60
SESSION_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
AUTH_WINDOW = 60
AUTH_LIMIT = 8
attempts = {}
attempts_lock = Lock()
hash_slots = Semaphore(2)
DUMMY_SALT = secrets.token_bytes(16)
logger = logging.getLogger("uvicorn.error")


class Credentials(BaseModel):
    email: str
    password: SecretStr


class Registration(Credentials):
    name: str


class DisplayNameUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class PasswordUpdate(BaseModel):
    current_password: SecretStr
    new_password: SecretStr


def check_origin(connection: HTTPConnection):
    origin = connection.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        raise HTTPException(403, "This origin cannot access the workspace.")


def throttle(request):
    host = request.client.host if request.client else "unknown"
    now = monotonic()
    with attempts_lock:
        for expired in [key for key, (start, _) in attempts.items() if now - start >= AUTH_WINDOW]:
            del attempts[expired]
        start, count = attempts.get(host, (now, 0))
        if count >= AUTH_LIMIT or (host not in attempts and len(attempts) >= 2048):
            raise HTTPException(429, "Too many sign-in attempts. Try again in a minute.", headers={"Retry-After": "60"})
        attempts[host] = (start, count + 1)


def connect():
    db = sqlite3.connect(ACCOUNTS_PATH, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS accounts (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            salt BLOB NOT NULL,
            password_hash BLOB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash BLOB PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id),
            expires_at INTEGER NOT NULL
        );
    """)


def password_hash(password, salt):
    with hash_slots:
        return hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=2**15, r=8, p=3,
            maxmem=64 * 1024 * 1024, dklen=32,
        )


def normalized_credentials(data):
    email = data.email.strip().casefold()
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise HTTPException(400, "Enter a valid email address.")
    password = data.password.get_secret_value()
    if not 12 <= len(password) <= 128:
        raise HTTPException(400, "Password must be 12 to 128 characters.")
    try:
        password.encode("utf-8")
    except UnicodeError:
        raise HTTPException(400, "Password contains invalid characters.") from None
    return email, password


def token_hash(token):
    if not token or not SESSION_TOKEN.fullmatch(token):
        return None
    return hashlib.sha256(token.encode("ascii")).digest()


def current_account(connection: HTTPConnection):
    digest = token_hash(connection.cookies.get(SESSION_COOKIE))
    if digest is None or not ACCOUNTS_PATH.is_file():
        return None
    with closing(connect()) as db:
        account = db.execute("""
            SELECT accounts.id, accounts.name, accounts.email
            FROM sessions JOIN accounts ON sessions.account_id = accounts.id
            WHERE sessions.token_hash = ? AND sessions.expires_at > ?
        """, (digest, int(time()))).fetchone()
    return dict(account) if account else None


def account_by_id(account_id):
    if not account_id or not ACCOUNTS_PATH.is_file():
        return None
    with closing(connect()) as db:
        row = db.execute(
            "SELECT id, name FROM accounts WHERE id = ?", (account_id,)
        ).fetchone()
    return dict(row) if row else None


def update_account_name(account_id, name):
    if not account_id or not isinstance(name, str) or not name.strip().isprintable():
        return False
    with closing(connect()) as db, db:
        cursor = db.execute(
            "UPDATE accounts SET name = ? WHERE id = ?",
            (name.strip(), account_id),
        )
    return cursor.rowcount == 1


def workspace_owner(request: Request):
    if request.method != "GET":
        check_origin(request)
    account = current_account(request)
    owner = account["id"] if account else None
    expected = request.headers.get("x-mindbridge-workspace")
    if expected is not None and expected != (owner or "guest"):
        raise HTTPException(409, "Your session changed. Reopen the workspace to continue.")
    return owner


@router.patch("/name")
def update_name(data: DisplayNameUpdate, request: Request):
    check_origin(request)
    account = current_account(request)
    if account is None:
        raise HTTPException(401, "Sign in to edit your account.")
    name = data.name.strip()
    if not name or not name.isprintable():
        raise HTTPException(400, "Enter a display name between 1 and 80 printable characters.")
    with closing(connect()) as db, db:
        cursor = db.execute(
            "UPDATE accounts SET name = ? WHERE id = ?",
            (name, account["id"]),
        )
    if cursor.rowcount != 1:
        raise HTTPException(404, "Account not found.")
    return {"name": name}


@router.post("/password")
def update_password(data: PasswordUpdate, request: Request):
    check_origin(request)
    account = current_account(request)
    if account is None:
        raise HTTPException(401, "Sign in to change your password.")
    current_password = data.current_password.get_secret_value()
    new_password = data.new_password.get_secret_value()
    if not 12 <= len(current_password) <= 128:
        raise HTTPException(400, "Current password must be 12 to 128 characters.")
    if not 12 <= len(new_password) <= 128:
        raise HTTPException(400, "New password must be 12 to 128 characters.")
    if not new_password.isprintable():
        raise HTTPException(400, "New password contains unsupported characters.")
    with closing(connect()) as db:
        row = db.execute(
            "SELECT salt, password_hash FROM accounts WHERE id = ?",
            (account["id"],),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Account not found.")
    attempted_hash = password_hash(current_password, row["salt"])
    if not hmac.compare_digest(attempted_hash, row["password_hash"]):
        raise HTTPException(403, "The current password is incorrect.")
    salt = secrets.token_bytes(16)
    digest = password_hash(new_password, salt)
    current_digest = token_hash(request.cookies.get(SESSION_COOKIE))
    with closing(connect()) as db, db:
        db.execute(
            "UPDATE accounts SET salt = ?, password_hash = ? WHERE id = ?",
            (salt, digest, account["id"]),
        )
        db.execute(
            "DELETE FROM sessions WHERE account_id = ? AND token_hash != ?",
            (account["id"], current_digest),
        )
    return {"status": "updated"}


def start_session(db, account, request, response):
    token = secrets.token_urlsafe(32)
    now = int(time())
    previous = token_hash(request.cookies.get(SESSION_COOKIE))
    db.execute("DELETE FROM sessions WHERE expires_at <= ? OR token_hash = ?", (now, previous))
    db.execute(
        "INSERT INTO sessions (token_hash, account_id, expires_at) VALUES (?, ?, ?)",
        (token_hash(token), account["id"], now + SESSION_AGE),
    )
    response.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_AGE, httponly=True,
        secure=request.url.scheme == "https", samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return {"account": account}


@router.get("/session")
def session(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"account": current_account(request)}


@router.post("/register", status_code=201)
def register(data: Registration, request: Request, response: Response):
    check_origin(request)
    throttle(request)
    email, password = normalized_credentials(data)
    name = data.name.strip()
    if not 1 <= len(name) <= 80 or not name.isprintable():
        raise HTTPException(400, "Enter a display name between 1 and 80 characters.")
    salt = secrets.token_bytes(16)
    digest = password_hash(password, salt)
    account = {"id": str(uuid4()), "name": name, "email": email}
    ACCOUNTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db, db:
        initialize(db)
        try:
            db.execute(
                "INSERT INTO accounts (id, name, email, salt, password_hash) VALUES (?, ?, ?, ?, ?)",
                (account["id"], name, email, salt, digest),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "An account already exists for this email.") from None
    try:
        from workspace_store import ensure_profile
        ensure_profile(account["id"], account["name"])
    except Exception:
        logger.exception("event=profile_initialization_failed account_id=%s", account["id"])
    with closing(connect()) as db, db:
        return start_session(db, account, request, response)


@router.post("/login")
def login(data: Credentials, request: Request, response: Response):
    check_origin(request)
    throttle(request)
    email, password = normalized_credentials(data)
    row = None
    if ACCOUNTS_PATH.is_file():
        with closing(connect()) as db:
            row = db.execute("SELECT * FROM accounts WHERE email = ?", (email,)).fetchone()
    attempted_hash = password_hash(password, row["salt"] if row else DUMMY_SALT)
    matches = hmac.compare_digest(attempted_hash, row["password_hash"] if row else bytes(32))
    if not row or not matches:
        raise HTTPException(401, "The email or password is incorrect.")
    account = {key: row[key] for key in ("id", "name", "email")}
    with closing(connect()) as db, db:
        return start_session(db, account, request, response)


@router.post("/logout")
def logout(request: Request, response: Response):
    check_origin(request)
    digest = token_hash(request.cookies.get(SESSION_COOKIE))
    if digest is not None and ACCOUNTS_PATH.is_file():
        with closing(connect()) as db, db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (digest,))
    response.delete_cookie(SESSION_COOKIE, httponly=True, secure=request.url.scheme == "https", samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return {"account": None}
