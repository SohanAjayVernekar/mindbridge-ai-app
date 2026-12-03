import json
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4

from config import WORKSPACE_PATH

lock = RLock()


def _connect():
    WORKSPACE_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(WORKSPACE_PATH, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 5000")
    return db


def _initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            name TEXT NOT NULL,
            preferences TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS projects_owner ON projects(owner_id, updated_at);
        CREATE TABLE IF NOT EXISTS artifacts (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
            kind TEXT NOT NULL CHECK (kind IN ('code', 'writing')),
            filename TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT
        );
        CREATE INDEX IF NOT EXISTS artifacts_owner ON artifacts(owner_id, updated_at);
        CREATE TABLE IF NOT EXISTS artifact_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            artifact_id TEXT NOT NULL REFERENCES artifacts(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS profiles (
            owner_id TEXT PRIMARY KEY,
            username TEXT NOT NULL COLLATE NOCASE UNIQUE,
            bio TEXT NOT NULL DEFAULT '',
            is_public INTEGER NOT NULL DEFAULT 0 CHECK (is_public IN (0, 1)),
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS profile_projects (
            owner_id TEXT NOT NULL,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            PRIMARY KEY (owner_id, project_id)
        );
        CREATE TABLE IF NOT EXISTS user_preferences (
            owner_id TEXT PRIMARY KEY,
            preferences TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS usage_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            model TEXT NOT NULL,
            prompt_tokens INTEGER NOT NULL CHECK (prompt_tokens >= 0),
            completion_tokens INTEGER NOT NULL CHECK (completion_tokens >= 0),
            total_tokens INTEGER NOT NULL CHECK (total_tokens >= 0)
        );
        CREATE INDEX IF NOT EXISTS usage_events_owner_date
            ON usage_events(owner_id, created_at);
        CREATE TABLE IF NOT EXISTS space_shares (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            shared_with TEXT NOT NULL,
            item_type TEXT NOT NULL CHECK (item_type IN ('document', 'artifact')),
            item_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (shared_with, item_type, item_id)
        );
        CREATE INDEX IF NOT EXISTS space_shares_recipient
            ON space_shares(shared_with, created_at);
    """)
    artifact_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(artifacts)").fetchall()
    }
    if "deleted_at" not in artifact_columns:
        db.execute("ALTER TABLE artifacts ADD COLUMN deleted_at TEXT")
    db.execute(
        "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (1, ?)",
        (_now(),),
    )
    db.execute(
        "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (2, ?)",
        (_now(),),
    )
    db.commit()


def _now():
    return datetime.now(timezone.utc).isoformat()


def _validate_preferences(preferences):
    if not isinstance(preferences, dict):
        raise ValueError("Project preferences must be an object.")
    allowed = {"model", "response_length", "temperature", "memory_turns", "rag"}
    if set(preferences) - allowed:
        raise ValueError("Project preferences contain unsupported settings.")
    if "model" in preferences and (
        not isinstance(preferences["model"], str)
        or not 1 <= len(preferences["model"]) <= 100
    ):
        raise ValueError("Project model setting is invalid.")
    if "response_length" in preferences and preferences["response_length"] not in {
        "short", "standard", "long",
    }:
        raise ValueError("Project response length is invalid.")
    if "temperature" in preferences and (
        isinstance(preferences["temperature"], bool)
        or not isinstance(preferences["temperature"], (int, float))
        or not 0 <= preferences["temperature"] <= 1
    ):
        raise ValueError("Project temperature must be between 0 and 1.")
    if "memory_turns" in preferences and (
        type(preferences["memory_turns"]) is not int
        or not 0 <= preferences["memory_turns"] <= 8
    ):
        raise ValueError("Project memory turns must be between 0 and 8.")
    if "rag" in preferences and type(preferences["rag"]) is not bool:
        raise ValueError("Project retrieval setting must be a boolean.")
    return preferences


def _validate_profile(username, bio, is_public):
    if not isinstance(username, str):
        raise ValueError("Username must be text.")
    username = username.strip().casefold()
    if not re.fullmatch(r"[a-z0-9_]{3,30}", username):
        raise ValueError("Username must be 3 to 30 letters, numbers, or underscores.")
    if not isinstance(bio, str) or len(bio) > 500:
        raise ValueError("Biography must be 500 characters or fewer.")
    if not bio.isprintable() and bio:
        raise ValueError("Biography contains unsupported characters.")
    if type(is_public) is not bool:
        raise ValueError("Profile visibility must be a boolean.")
    return username, bio.strip(), is_public


def _validate_user_preferences(preferences):
    if not isinstance(preferences, dict):
        raise ValueError("Preferences must be an object.")
    allowed = {
        "model", "response_length", "temperature", "memory_turns", "rag",
        "filename_filter", "provider_retry_after",
    }
    if set(preferences) - allowed:
        raise ValueError("Preferences contain unsupported settings.")
    validated = {
        key: value for key, value in preferences.items()
        if key in {"model", "response_length", "temperature", "memory_turns", "rag"}
        and not (key in {"model", "temperature"} and value is None)
    }
    _validate_preferences(validated)
    if "filename_filter" in preferences and preferences["filename_filter"] is not None and (
        not isinstance(preferences["filename_filter"], str)
        or len(preferences["filename_filter"]) > 255
    ):
        raise ValueError("Filename filter is invalid.")
    if "provider_retry_after" in preferences and type(preferences["provider_retry_after"]) is not bool:
        raise ValueError("Provider retry preference must be a boolean.")
    if len(json.dumps(preferences, ensure_ascii=False)) > 4000:
        raise ValueError("Preferences are too large.")
    return preferences


def ensure_profile(owner_id, display_name):
    if not owner_id:
        return None
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        row = db.execute("SELECT * FROM profiles WHERE owner_id = ?", (owner_id,)).fetchone()
        if row is None:
            base = re.sub(r"[^a-z0-9_]", "_", (display_name or "").casefold()).strip("_")
            base = re.sub(r"_+", "_", base)[:22]
            if len(base) < 3:
                base = "user"
            username = base
            suffix = 1
            while db.execute(
                "SELECT 1 FROM profiles WHERE username = ? COLLATE NOCASE", (username,)
            ).fetchone():
                suffix_text = f"_{suffix}"
                username = f"{base[:30 - len(suffix_text)]}{suffix_text}"
                suffix += 1
            db.execute(
                """INSERT INTO profiles (owner_id, username, updated_at)
                   VALUES (?, ?, ?)""",
                (owner_id, username, _now()),
            )
            row = db.execute("SELECT * FROM profiles WHERE owner_id = ?", (owner_id,)).fetchone()
    return dict(row)


def update_profile(owner_id, display_name, username, bio, is_public, project_ids=None):
    if not owner_id:
        raise PermissionError("Sign in to edit your profile.")
    username, bio, is_public = _validate_profile(username, bio, is_public)
    if not isinstance(display_name, str) or not 1 <= len(display_name.strip()) <= 80:
        raise ValueError("Display name must be 1 to 80 characters.")
    if not display_name.strip().isprintable():
        raise ValueError("Display name contains unsupported characters.")
    project_ids = list(dict.fromkeys(project_ids or []))
    if len(project_ids) > 12 or any(not isinstance(item, str) for item in project_ids):
        raise ValueError("Choose up to 12 showcase projects.")
    now = _now()
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        invalid = db.execute(
            f"""SELECT id FROM projects WHERE owner_id = ? AND id IN
                ({",".join("?" for _ in project_ids)})""",
            (owner_id, *project_ids),
        ).fetchall() if project_ids else []
        if len(invalid) != len(project_ids):
            raise PermissionError("One or more selected projects are unavailable.")
        collision = db.execute(
            "SELECT owner_id FROM profiles WHERE username = ? COLLATE NOCASE AND owner_id != ?",
            (username, owner_id),
        ).fetchone()
        if collision:
            raise ValueError("That username is already in use.")
        db.execute(
            """INSERT INTO profiles (owner_id, username, bio, is_public, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(owner_id) DO UPDATE SET username = excluded.username,
                   bio = excluded.bio, is_public = excluded.is_public,
                   updated_at = excluded.updated_at""",
            (owner_id, username, bio, int(is_public), now),
        )
        db.execute("DELETE FROM profile_projects WHERE owner_id = ?", (owner_id,))
        db.executemany(
            """INSERT INTO profile_projects (owner_id, project_id, created_at)
               VALUES (?, ?, ?)""",
            [(owner_id, project_id, now) for project_id in project_ids],
        )
        projects = db.execute(
            """SELECT p.id, p.name, p.updated_at FROM projects p
               JOIN profile_projects s ON s.project_id = p.id
               WHERE s.owner_id = ? ORDER BY s.created_at""",
            (owner_id,),
        ).fetchall()
        profile = db.execute(
            "SELECT * FROM profiles WHERE owner_id = ?", (owner_id,)
        ).fetchone()
    return {**dict(profile), "is_public": bool(profile["is_public"]), "projects": [dict(row) for row in projects]}


def _usage_summary(db, owner_id):
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=364)
    rows = db.execute(
        """SELECT substr(created_at, 1, 10) AS day, SUM(total_tokens) AS tokens
           FROM usage_events WHERE owner_id = ? AND created_at >= ?
           GROUP BY day""",
        (owner_id, datetime.combine(start, datetime.min.time(), timezone.utc).isoformat()),
    ).fetchall()
    daily = {row["day"]: row["tokens"] for row in rows}
    all_days = db.execute(
        """SELECT DISTINCT substr(created_at, 1, 10) AS day
           FROM usage_events WHERE owner_id = ? ORDER BY day""",
        (owner_id,),
    ).fetchall()
    all_day_set = {date.fromisoformat(row["day"]) for row in all_days}
    all_time = db.execute(
        """SELECT COALESCE(SUM(total_tokens), 0) AS total,
                  COALESCE(MAX(day_total), 0) AS peak
           FROM (
               SELECT total_tokens, SUM(total_tokens) OVER (PARTITION BY substr(created_at, 1, 10)) AS day_total
               FROM usage_events WHERE owner_id = ?
           )""",
        (owner_id,),
    ).fetchone()
    today_key = today.isoformat()
    weekly_tokens = sum(daily.get((today - timedelta(days=offset)).isoformat(), 0) for offset in range(7))
    day = today if today in all_day_set else today - timedelta(days=1)
    current_streak = 0
    while day in all_day_set:
        current_streak += 1
        day -= timedelta(days=1)
    longest_streak = 0
    streak = 0
    previous = None
    for row in all_days:
        current = date.fromisoformat(row["day"])
        streak = streak + 1 if previous and current == previous + timedelta(days=1) else 1
        longest_streak = max(longest_streak, streak)
        previous = current
    heatmap = [
        {"date": (start + timedelta(days=offset)).isoformat(),
         "tokens": daily.get((start + timedelta(days=offset)).isoformat(), 0)}
        for offset in range(365)
    ]
    return {
        "lifetime_tokens": all_time["total"],
        "peak_daily_tokens": all_time["peak"],
        "today_tokens": daily.get(today_key, 0),
        "weekly_tokens": weekly_tokens,
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "heatmap": heatmap,
    }


def get_profile(owner_id, display_name):
    if not owner_id:
        return None
    profile = ensure_profile(owner_id, display_name)
    with lock, closing(_connect()) as db:
        _initialize(db)
        projects = db.execute(
            """SELECT p.id, p.name, p.updated_at FROM projects p
               JOIN profile_projects s ON s.project_id = p.id
               WHERE s.owner_id = ? ORDER BY s.created_at""",
            (owner_id,),
        ).fetchall()
        usage = _usage_summary(db, owner_id)
    return {
        "username": profile["username"],
        "display_name": display_name,
        "bio": profile["bio"],
        "is_public": bool(profile["is_public"]),
        "projects": [dict(row) for row in projects],
        "usage": usage,
    }


def get_public_profile(username):
    with lock, closing(_connect()) as db:
        _initialize(db)
        row = db.execute(
            """SELECT profiles.owner_id, profiles.username, profiles.bio
               FROM profiles
               WHERE profiles.username = ? COLLATE NOCASE AND profiles.is_public = 1""",
            (username,),
        ).fetchone()
        if row is None:
            return None
        projects = db.execute(
            """SELECT p.name, p.updated_at FROM projects p
               JOIN profile_projects s ON s.project_id = p.id
               WHERE s.owner_id = ? ORDER BY s.created_at""",
            (row["owner_id"],),
        ).fetchall()
        usage = _usage_summary(db, row["owner_id"])
    return {
        "owner_id": row["owner_id"],
        "username": row["username"],
        "bio": row["bio"],
        "projects": [dict(project) for project in projects],
        "usage": usage,
    }


def record_usage(owner_id, model, usage):
    if not owner_id or not isinstance(usage, dict):
        return False
    values = (usage.get("prompt_tokens"), usage.get("completion_tokens"), usage.get("total_tokens"))
    if any(type(value) is not int or value < 0 for value in values):
        raise ValueError("Provider usage metadata is invalid.")
    if not isinstance(model, str) or not model:
        raise ValueError("Provider model metadata is invalid.")
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        db.execute(
            """INSERT INTO usage_events
               (owner_id, created_at, model, prompt_tokens, completion_tokens, total_tokens)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (owner_id, _now(), model, *values),
        )
    return True


def get_user_preferences(owner_id):
    if not owner_id:
        return {}
    with lock, closing(_connect()) as db:
        _initialize(db)
        row = db.execute(
            "SELECT preferences FROM user_preferences WHERE owner_id = ?", (owner_id,)
        ).fetchone()
    return json.loads(row["preferences"]) if row else {}


def save_user_preferences(owner_id, preferences):
    if not owner_id:
        raise PermissionError("Sign in to save account preferences.")
    _validate_user_preferences(preferences)
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        db.execute(
            """INSERT INTO user_preferences (owner_id, preferences, updated_at)
               VALUES (?, ?, ?)
               ON CONFLICT(owner_id) DO UPDATE SET preferences = excluded.preferences,
                   updated_at = excluded.updated_at""",
            (owner_id, json.dumps(preferences, ensure_ascii=False), _now()),
        )
    return preferences


def _project(row):
    if row is None:
        return None
    return {
        "id": row["id"],
        "name": row["name"],
        "preferences": json.loads(row["preferences"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_projects(owner_id):
    if not owner_id:
        return []
    with lock, closing(_connect()) as db:
        _initialize(db)
        rows = db.execute(
            "SELECT * FROM projects WHERE owner_id = ? ORDER BY updated_at DESC",
            (owner_id,),
        ).fetchall()
    return [_project(row) for row in rows]


def get_project(project_id, owner_id):
    if not owner_id or not project_id:
        return None
    with lock, closing(_connect()) as db:
        _initialize(db)
        row = db.execute(
            "SELECT * FROM projects WHERE id = ? AND owner_id = ?",
            (project_id, owner_id),
        ).fetchone()
    return _project(row)


def save_project(owner_id, name, project_id=None, preferences=None):
    if not owner_id:
        raise PermissionError("Sign in to manage projects.")
    name = name.strip()
    if not 1 <= len(name) <= 80 or not name.isprintable():
        raise ValueError("Project name must be 1 to 80 printable characters.")
    if preferences is not None:
        _validate_preferences(preferences)
        if len(json.dumps(preferences, ensure_ascii=False)) > 4000:
            raise ValueError("Project preferences are invalid or too large.")
    now = _now()
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        if project_id:
            cursor = db.execute(
                """UPDATE projects SET name = ?, preferences = COALESCE(?, preferences),
                   updated_at = ? WHERE id = ? AND owner_id = ?""",
                (
                    name,
                    json.dumps(preferences, ensure_ascii=False) if preferences is not None else None,
                    now,
                    project_id,
                    owner_id,
                ),
            )
            if cursor.rowcount == 0:
                return None
            row = db.execute(
                "SELECT * FROM projects WHERE id = ? AND owner_id = ?",
                (project_id, owner_id),
            ).fetchone()
        else:
            project_id = str(uuid4())
            db.execute(
                """INSERT INTO projects (id, owner_id, name, preferences, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    project_id,
                    owner_id,
                    name,
                    json.dumps(preferences or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            row = db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return _project(row)


def delete_project(project_id, owner_id):
    if not owner_id:
        return False
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        cursor = db.execute(
            "DELETE FROM projects WHERE id = ? AND owner_id = ?",
            (project_id, owner_id),
        )
    return cursor.rowcount > 0


def list_artifacts(owner_id, project_id=None, trashed_only=False):
    if not owner_id:
        return []
    with lock, closing(_connect()) as db:
        _initialize(db)
        deleted_filter = "AND deleted_at IS NOT NULL" if trashed_only else "AND deleted_at IS NULL"
        if project_id:
            rows = db.execute(
                """SELECT id, project_id, kind, filename, created_at, updated_at
                   FROM artifacts WHERE owner_id = ? AND project_id = ? """
                + deleted_filter + " ORDER BY updated_at DESC",
                (owner_id, project_id),
            ).fetchall()
        else:
            rows = db.execute(
                """SELECT id, project_id, kind, filename, created_at, updated_at
                   FROM artifacts WHERE owner_id = ? """
                + deleted_filter + " ORDER BY updated_at DESC",
                (owner_id,),
            ).fetchall()
    return [dict(row) for row in rows]


def save_artifact(owner_id, kind, filename, content, project_id=None, artifact_id=None):
    if not owner_id:
        raise PermissionError("Sign in to save workspace artifacts.")
    if kind not in {"code", "writing"}:
        raise ValueError("Artifact type must be code or writing.")
    filename = Path(filename).name.strip()
    if not filename or len(filename) > 160 or not filename.isprintable():
        raise ValueError("Artifact filename is invalid.")
    if not isinstance(content, str) or len(content.encode("utf-8")) > 1_000_000:
        raise ValueError("Artifact content must be under 1 MiB.")
    if project_id and not get_project(project_id, owner_id):
        raise PermissionError("The selected project is not available in this account.")
    now = _now()
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        if artifact_id:
            row = db.execute(
                """SELECT content FROM artifacts
                   WHERE id = ? AND owner_id = ? AND deleted_at IS NULL""",
                (artifact_id, owner_id),
            ).fetchone()
            if row is None:
                return None
            db.execute(
                """INSERT INTO artifact_versions (artifact_id, owner_id, content, created_at)
                   VALUES (?, ?, ?, ?)""",
                (artifact_id, owner_id, row["content"], now),
            )
            db.execute(
                """UPDATE artifacts SET project_id = ?, kind = ?, filename = ?, content = ?,
                   updated_at = ? WHERE id = ? AND owner_id = ?""",
                (project_id, kind, filename, content, now, artifact_id, owner_id),
            )
        else:
            artifact_id = str(uuid4())
            db.execute(
                """INSERT INTO artifacts
                   (id, owner_id, project_id, kind, filename, content, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (artifact_id, owner_id, project_id, kind, filename, content, now, now),
            )
        result = db.execute(
            "SELECT * FROM artifacts WHERE id = ? AND owner_id = ?",
            (artifact_id, owner_id),
        ).fetchone()
    return dict(result)


def get_artifact(artifact_id, owner_id):
    if not owner_id:
        return None
    with lock, closing(_connect()) as db:
        _initialize(db)
        row = db.execute(
            "SELECT * FROM artifacts WHERE id = ? AND owner_id = ?",
            (artifact_id, owner_id),
        ).fetchone()
    return dict(row) if row else None


def update_artifact_metadata(artifact_id, owner_id, filename, project_id):
    if not owner_id:
        raise PermissionError("Sign in to manage workspace artifacts.")
    filename = Path(filename).name.strip()
    if not filename or len(filename) > 160 or not filename.isprintable():
        raise ValueError("Artifact filename is invalid.")
    if project_id and not get_project(project_id, owner_id):
        raise PermissionError("The selected project is not available in this account.")
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        cursor = db.execute(
            """UPDATE artifacts SET filename = ?, project_id = ?, updated_at = ?
               WHERE id = ? AND owner_id = ? AND deleted_at IS NULL""",
            (filename, project_id, _now(), artifact_id, owner_id),
        )
        if not cursor.rowcount:
            return None
        row = db.execute(
            "SELECT id, project_id, kind, filename, created_at, updated_at FROM artifacts WHERE id = ?",
            (artifact_id,),
        ).fetchone()
    return dict(row)


def duplicate_artifact(artifact_id, owner_id, project_id=None):
    artifact = get_artifact(artifact_id, owner_id)
    if artifact is None or artifact.get("deleted_at"):
        return None
    filename = Path(artifact["filename"])
    duplicate_name = f"{filename.stem} copy{filename.suffix}"
    return save_artifact(
        owner_id,
        artifact["kind"],
        duplicate_name,
        artifact["content"],
        artifact["project_id"] if project_id is None else project_id,
    )


def trash_artifact(artifact_id, owner_id):
    if not owner_id:
        return False
    now = _now()
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        cursor = db.execute(
            """UPDATE artifacts SET deleted_at = ?, updated_at = ?
               WHERE id = ? AND owner_id = ? AND deleted_at IS NULL""",
            (now, now, artifact_id, owner_id),
        )
        if cursor.rowcount:
            db.execute(
                "DELETE FROM space_shares WHERE owner_id = ? AND item_type = 'artifact' AND item_id = ?",
                (owner_id, artifact_id),
            )
    return cursor.rowcount > 0


def restore_artifact(artifact_id, owner_id):
    if not owner_id:
        return False
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        cursor = db.execute(
            """UPDATE artifacts SET deleted_at = NULL, updated_at = ?
               WHERE id = ? AND owner_id = ? AND deleted_at IS NOT NULL""",
            (_now(), artifact_id, owner_id),
        )
    return cursor.rowcount > 0


def delete_artifact_shares(owner_id, artifact_id):
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        db.execute(
            "DELETE FROM space_shares WHERE owner_id = ? AND item_type = 'artifact' AND item_id = ?",
            (owner_id, artifact_id),
        )


def artifact_versions(artifact_id, owner_id):
    if not get_artifact(artifact_id, owner_id):
        return None
    with lock, closing(_connect()) as db:
        _initialize(db)
        rows = db.execute(
            """SELECT id, content, created_at FROM artifact_versions
               WHERE artifact_id = ? AND owner_id = ? ORDER BY id DESC""",
            (artifact_id, owner_id),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_artifact(artifact_id, owner_id):
    if not owner_id:
        return False
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        cursor = db.execute(
            "DELETE FROM artifacts WHERE id = ? AND owner_id = ?",
            (artifact_id, owner_id),
        )
        if cursor.rowcount:
            db.execute(
                "DELETE FROM space_shares WHERE owner_id = ? AND item_type = 'artifact' AND item_id = ?",
                (owner_id, artifact_id),
            )
    return cursor.rowcount > 0


def create_share(owner_id, username, item_type, item_id):
    if not owner_id:
        raise PermissionError("Sign in to share workspace items.")
    username = username.strip()
    if item_type not in {"document", "artifact"} or not item_id:
        raise ValueError("The item to share is invalid.")
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        target = db.execute(
            "SELECT owner_id FROM profiles WHERE username = ? COLLATE NOCASE",
            (username,),
        ).fetchone()
        if target is None:
            raise ValueError("No account has that username.")
        if target["owner_id"] == owner_id:
            raise ValueError("You cannot share an item with yourself.")
        if item_type == "artifact":
            item = db.execute(
                """SELECT 1 FROM artifacts WHERE id = ? AND owner_id = ?
                   AND deleted_at IS NULL""",
                (item_id, owner_id),
            ).fetchone()
            if item is None:
                raise PermissionError("The artifact is not available in this account.")
        share_id = str(uuid4())
        try:
            db.execute(
                """INSERT INTO space_shares
                   (id, owner_id, shared_with, item_type, item_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (share_id, owner_id, target["owner_id"], item_type, item_id, _now()),
            )
        except sqlite3.IntegrityError:
            raise ValueError("This item is already shared with that user.") from None
        return {"id": share_id, "username": username, "item_type": item_type, "item_id": item_id}


def list_shares_received(owner_id):
    if not owner_id:
        return []
    with lock, closing(_connect()) as db:
        _initialize(db)
        rows = db.execute(
            """SELECT s.id, s.owner_id, s.item_type, s.item_id, s.created_at,
                      p.username AS shared_by
               FROM space_shares s LEFT JOIN profiles p ON p.owner_id = s.owner_id
               WHERE s.shared_with = ? ORDER BY s.created_at DESC""",
            (owner_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def list_shares_sent(owner_id):
    if not owner_id:
        return []
    with lock, closing(_connect()) as db:
        _initialize(db)
        rows = db.execute(
            """SELECT s.id, s.shared_with, s.item_type, s.item_id, s.created_at,
                      p.username AS shared_with_username
               FROM space_shares s LEFT JOIN profiles p ON p.owner_id = s.shared_with
               WHERE s.owner_id = ? ORDER BY s.created_at DESC""",
            (owner_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_item_shares(owner_id, item_type, item_id):
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        db.execute(
            """DELETE FROM space_shares
               WHERE owner_id = ? AND item_type = ? AND item_id = ?""",
            (owner_id, item_type, item_id),
        )


def shared_item_owner(owner_id, item_type, item_id):
    if not owner_id:
        return None
    with lock, closing(_connect()) as db:
        _initialize(db)
        row = db.execute(
            """SELECT s.owner_id FROM space_shares s
               WHERE s.shared_with = ? AND s.item_type = ? AND s.item_id = ?""",
            (owner_id, item_type, item_id),
        ).fetchone()
    return row["owner_id"] if row else None


def shared_document_owners(owner_id):
    if not owner_id:
        return {}
    with lock, closing(_connect()) as db:
        _initialize(db)
        rows = db.execute(
            """SELECT item_id, owner_id FROM space_shares
               WHERE shared_with = ? AND item_type = 'document'""",
            (owner_id,),
        ).fetchall()
    return {row["item_id"]: row["owner_id"] for row in rows}


def revoke_share(share_id, owner_id):
    if not owner_id:
        return False
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        cursor = db.execute(
            "DELETE FROM space_shares WHERE id = ? AND owner_id = ?",
            (share_id, owner_id),
        )
    return cursor.rowcount > 0


def leave_share(share_id, recipient_id):
    if not recipient_id:
        return False
    with lock, closing(_connect()) as db, db:
        _initialize(db)
        cursor = db.execute(
            "DELETE FROM space_shares WHERE id = ? AND shared_with = ?",
            (share_id, recipient_id),
        )
    return cursor.rowcount > 0
