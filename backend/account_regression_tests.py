"""Account and workspace tests using temporary databases and local TurboVec."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

with patch.dict("os.environ", {"GROQ_API_KEY": "local-account-tests", "DEVASSIST_INDEX_PATH": ""}):
    import accounts
    import chat
    import document_store
    import rag
    import workspace_store
    from main import app
    from regression_tests import FixedEmbeddings


class AccountTests(unittest.TestCase):
    def setUp(self):
        storage = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.accounts_path = storage / "accounts.sqlite3"
        self.index_path = storage / "documents.sqlite3"
        self.workspace_path = storage / "workspace.sqlite3"
        self.enterContext(patch.multiple(accounts, ACCOUNTS_PATH=self.accounts_path, attempts={}))
        self.enterContext(patch.object(document_store, "INDEX_PATH", self.index_path))
        self.enterContext(patch.object(workspace_store, "WORKSPACE_PATH", self.workspace_path))
        self.enterContext(patch.multiple(
            rag, vector_index=None, documents={}, indexed_chunks={},
            embedding_model=FixedEmbeddings(), INDEX_PATH=self.index_path,
        ))
        self.client = self.enterContext(TestClient(app))
        self.other = self.enterContext(TestClient(app))
        self.password = "Fixture passphrase 41"

    def register(self, client, email):
        response = client.post("/auth/register", json={
            "name": "Workspace fixture", "email": email, "password": self.password,
        })
        self.assertEqual(response.status_code, 201)
        account = response.json()["account"]
        self.assertEqual(set(account), {"id", "name", "email"})
        return account

    def upload(self, client, filename, content):
        response = client.post("/upload", files={"file": (filename, content)})
        self.assertEqual(response.status_code, 200)
        return response.json()["document_id"]

    def test_registration_login_logout_and_cookie(self):
        self.assertIsNone(self.client.get("/auth/session").json()["account"])
        response = self.client.post("/auth/register", json={
            "name": "Local account", "email": "  TEST@example.invalid", "password": self.password,
        })
        self.assertEqual(response.status_code, 201)
        account = response.json()["account"]
        cookie = response.headers["set-cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=strict", cookie)
        self.assertEqual(account["email"], "test@example.invalid")
        with closing(sqlite3.connect(self.accounts_path)) as db:
            salt, digest = db.execute("SELECT salt, password_hash FROM accounts").fetchone()
            self.assertEqual((len(salt), len(digest)), (16, 32))
            self.assertNotIn(self.password.encode(), digest)
        original = self.client.cookies[accounts.SESSION_COOKIE]
        self.assertEqual(self.client.get("/auth/session").json()["account"], account)
        self.assertEqual(self.client.post("/auth/logout").status_code, 200)
        self.other.cookies.set(accounts.SESSION_COOKIE, original)
        self.assertIsNone(self.other.get("/auth/session").json()["account"])
        self.assertEqual(self.client.post("/auth/login", json={
            "email": account["email"], "password": "Wrong password 45",
        }).status_code, 401)
        self.assertEqual(self.client.post("/auth/login", json={
            "email": account["email"], "password": self.password,
        }).json()["account"], account)
        self.assertNotEqual(self.client.cookies[accounts.SESSION_COOKIE], original)

    def test_document_listing_deletion_and_chat_retrieval_are_account_scoped(self):
        guest_id = self.upload(self.other, "guest.txt", "Python decorator.")
        first = self.register(self.client, "first@example.invalid")
        first_id = self.upload(self.client, "first.txt", "Python decorator " * 40)
        self.register(self.other, "other@example.invalid")
        other_id = self.upload(self.other, "other.txt", "Python decorator.")

        self.assertEqual([row["id"] for row in self.client.get("/documents").json()["documents"]], [first_id])
        self.assertEqual([row["id"] for row in self.other.get("/documents").json()["documents"]], [other_id])
        self.assertEqual(self.other.delete(f"/documents/{first_id}").status_code, 404)
        self.assertEqual(self.client.get("/documents", headers={"X-MindBridge-Workspace": "guest"}).status_code, 409)

        async def simulated_response(*args, **kwargs):
            yield {"status": "streaming", "token": "Test"}

        with patch.object(chat, "generate_response", simulated_response):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({"message": "Python?", "workspace_id": "guest"})
                self.assertEqual(socket.receive_json()["status"], "error")
                socket.send_json({"message": "Python decorator", "workspace_id": first["id"], "options": {"metadata": True}})
                self.assertEqual({source["document_id"] for source in socket.receive_json()["sources"]}, {first_id})
                self.assertEqual(socket.receive_json()["status"], "streaming")
                self.assertEqual(socket.receive_json()["status"], "done")
                socket.send_json({
                    "message": "Python decorator", "workspace_id": first["id"],
                    "options": {"metadata": True, "filename_filter": "other.txt"},
                })
                self.assertEqual(socket.receive_json()["sources"], [])
                self.assertEqual(socket.receive_json()["status"], "streaming")
                self.assertEqual(socket.receive_json()["status"], "done")
                socket.send_json({
                    "message": "Compare this document",
                    "workspace_id": first["id"],
                    "options": {
                        "metadata": True,
                        "selected_document_ids": [other_id],
                    },
                })
                inaccessible = socket.receive_json()
                self.assertEqual(inaccessible["status"], "error")
                self.assertIn("selected documents", inaccessible["message"])

        self.assertEqual(self.client.delete("/documents?confirm=true").json()["document_count"], 0)
        self.assertEqual(self.other.get("/documents").json()["documents"][0]["id"], other_id)
        self.client.post("/auth/logout")
        self.assertEqual(self.client.get("/documents").json()["documents"][0]["id"], guest_id)
        index, metadata, _ = document_store.load_snapshot(rag.MODEL_NAME)
        self.assertEqual(len(index), 2)
        self.assertEqual(set(metadata), {guest_id, other_id})

    def test_browser_origin_and_sign_in_rate_limit(self):
        data = {"email": "fixture@example.invalid", "password": self.password}
        self.assertEqual(self.client.post("/auth/login", json=data, headers={"Origin": "http://external.invalid"}).status_code, 403)
        with patch.object(accounts, "AUTH_LIMIT", 1):
            self.assertEqual(self.client.post("/auth/login", json=data).status_code, 401)
            self.assertEqual(self.client.post("/auth/login", json=data).status_code, 429)

    def test_password_change_requires_current_password_and_revokes_other_sessions(self):
        account = self.register(self.client, "password-owner@example.invalid")
        self.assertEqual(self.other.post("/auth/login", json={
            "email": "password-owner@example.invalid",
            "password": self.password,
        }).status_code, 200)

        rejected = self.client.post("/auth/password", json={
            "current_password": "Incorrect passphrase 41",
            "new_password": "Replacement passphrase 82",
        })
        self.assertEqual(rejected.status_code, 403)

        changed = self.client.post("/auth/password", json={
            "current_password": self.password,
            "new_password": "Replacement passphrase 82",
        })
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(self.client.get("/auth/session").json()["account"], account)
        self.assertIsNone(self.other.get("/auth/session").json()["account"])

        fresh_client = self.enterContext(TestClient(app))
        self.assertEqual(fresh_client.post("/auth/login", json={
            "email": "password-owner@example.invalid",
            "password": self.password,
        }).status_code, 401)
        self.assertEqual(fresh_client.post("/auth/login", json={
            "email": "password-owner@example.invalid",
            "password": "Replacement passphrase 82",
        }).status_code, 200)

    def test_projects_original_documents_and_artifacts_are_account_scoped(self):
        self.assertEqual(self.other.get("/projects").json()["projects"], [])
        self.assertEqual(self.other.post("/projects", json={"name": "Guest"}).status_code, 401)

        first = self.register(self.client, "project-owner@example.invalid")
        project = self.client.post("/projects", json={
            "name": "Research",
            "preferences": {"response_length": "long", "rag": True},
        }).json()
        self.assertEqual(project["name"], "Research")
        self.assertEqual(project["preferences"]["response_length"], "long")
        self.assertTrue(project["preferences"]["rag"])
        self.assertEqual(self.other.get(f"/projects").status_code, 200)
        self.register(self.other, "different-owner@example.invalid")
        self.assertEqual(self.other.get(f"/documents?project_id={project['id']}").status_code, 404)

        other_project = self.client.post("/projects", json={"name": "Private notes"}).json()
        upload = self.client.post(
            "/upload",
            data={"project_id": project["id"]},
            files={"file": ("guide.md", b"# Secure project document\n" + b"Python decorator " * 40)},
        )
        self.assertEqual(upload.status_code, 200)
        document_id = upload.json()["document_id"]
        self.assertEqual(upload.json()["page_count"], 1)
        self.assertEqual(
            self.client.get(f"/documents?project_id={project['id']}").json()["document_count"],
            1,
        )
        content = self.client.get(f"/documents/{document_id}/content")
        self.assertEqual(content.content, b"# Secure project document\n" + b"Python decorator " * 40)
        self.assertIn("no-store", content.headers["cache-control"])
        self.assertEqual(
            self.client.get(f"/documents/{document_id}/content?project_id={other_project['id']}").status_code,
            404,
        )
        self.assertEqual(self.other.get(f"/documents/{document_id}/content").status_code, 404)

        captured = {}

        async def simulated_response(*args, **kwargs):
            captured.update(kwargs)
            yield {"status": "streaming", "token": "Project-scoped"}

        with patch.object(chat, "generate_response", simulated_response):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({
                    "message": "Python decorator",
                    "workspace_id": first["id"],
                    "project_id": project["id"],
                    "options": {"metadata": True},
                })
                metadata = socket.receive_json()
                self.assertEqual(metadata["status"], "metadata")
                self.assertEqual(
                    {source["document_id"] for source in metadata["sources"]},
                    {document_id},
                )
                self.assertEqual(socket.receive_json()["status"], "streaming")
                self.assertEqual(socket.receive_json()["status"], "done")
        self.assertEqual(captured["response_length"], "long")

        invalid_preferences = self.client.patch(f"/projects/{project['id']}", json={
            "name": "Research", "preferences": {"response_length": "verbose"},
        })
        self.assertEqual(invalid_preferences.status_code, 400)

        artifact = self.client.post("/artifacts", json={
            "kind": "code",
            "filename": "..\\safe.py",
            "content": "print('v1')",
            "project_id": project["id"],
        })
        self.assertEqual(artifact.status_code, 201)
        self.assertEqual(artifact.json()["filename"], "safe.py")
        updated = self.client.put(f"/artifacts/{artifact.json()['id']}", json={
            "kind": "code",
            "filename": "safe.py",
            "content": "print('v2')",
            "project_id": project["id"],
        })
        self.assertEqual(updated.json()["content"], "print('v2')")
        self.assertEqual(len(self.client.get(
            f"/artifacts/{artifact.json()['id']}/versions"
        ).json()["versions"]), 1)
        self.assertEqual(
            self.other.get(f"/artifacts/{artifact.json()['id']}").status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f"/artifacts/{artifact.json()['id']}?project_id={other_project['id']}").status_code,
            404,
        )

        renamed = self.client.patch(f"/projects/{project['id']}", json={"name": "Research 2"})
        self.assertEqual(renamed.json()["name"], "Research 2")
        self.assertEqual(self.other.delete(f"/projects/{project['id']}").status_code, 404)
        self.assertEqual(self.client.delete(f"/projects/{project['id']}").status_code, 200)
        self.assertIsNone(rag.get_document(document_id, first["id"])["project_id"])
        self.assertEqual(self.client.get("/documents").json()["document_count"], 1)

    def test_profile_settings_usage_and_public_privacy(self):
        account = self.register(self.client, "profile-owner@example.invalid")
        initial = self.client.get("/profile").json()
        self.assertFalse(initial["is_public"])
        self.assertEqual(initial["usage"]["lifetime_tokens"], 0)
        self.assertEqual(self.client.get(f"/profiles/{initial['username']}").status_code, 404)
        project = self.client.post("/projects", json={"name": "Showcase"}).json()

        async def answer(*args, **kwargs):
            yield {
                "status": "metadata",
                "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
            }
            yield {"status": "streaming", "token": "Usage tracked"}

        with patch.object(chat, "generate_response", answer):
            with self.client.websocket_connect("/ws/chat") as socket:
                socket.send_json({
                    "message": "Explain a decorator",
                    "workspace_id": account["id"],
                    "options": {"metadata": True, "rag": False},
                })
                self.assertEqual(socket.receive_json()["status"], "metadata")
                self.assertEqual(socket.receive_json()["status"], "metadata")
                self.assertEqual(socket.receive_json()["status"], "streaming")
                self.assertEqual(socket.receive_json()["status"], "done")

        updated = self.client.patch("/profile", json={
            "display_name": "Updated Name",
            "username": "profile_owner",
            "bio": "Programming notes",
            "is_public": True,
            "project_ids": [project["id"]],
        })
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["usage"]["lifetime_tokens"], 18)
        self.assertEqual(updated.json()["usage"]["today_tokens"], 18)
        self.assertEqual(updated.json()["usage"]["peak_daily_tokens"], 18)
        self.assertEqual(updated.json()["projects"][0]["id"], project["id"])
        public = self.client.get("/profiles/profile_owner")
        self.assertEqual(public.status_code, 200)
        self.assertNotIn("email", public.json())
        self.assertNotIn("owner_id", public.json())
        self.assertEqual(public.json()["display_name"], "Updated Name")
        self.assertEqual(public.json()["usage"]["lifetime_tokens"], 18)

        invalid = self.client.patch("/profile", json={
            "display_name": "Updated Name",
            "username": "not valid",
            "bio": "",
            "is_public": False,
            "project_ids": [],
        })
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.other.get("/profile").status_code, 401)

        saved = self.client.put("/settings/preferences", json={"preferences": {
            "model": None,
            "response_length": "long",
            "temperature": None,
            "memory_turns": 5,
            "rag": False,
            "filename_filter": None,
            "provider_retry_after": True,
        }})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.client.get("/settings/preferences").json()["preferences"]["memory_turns"], 5)
        self.assertEqual(self.other.get("/settings/preferences").status_code, 401)

    def test_profile_and_artifact_migrations_are_additive(self):
        with closing(sqlite3.connect(self.workspace_path)) as db:
            db.execute("""CREATE TABLE artifacts (
                id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, project_id TEXT,
                kind TEXT NOT NULL, filename TEXT NOT NULL, content TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )""")
            db.commit()
        workspace_store.list_projects("migration-owner")
        with closing(sqlite3.connect(self.workspace_path)) as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(artifacts)")}
            versions = {row[0] for row in db.execute("SELECT version FROM schema_migrations")}
        self.assertIn("deleted_at", columns)
        self.assertTrue({1, 2}.issubset(versions))

    def test_space_trash_sharing_and_retrieval_are_owner_scoped(self):
        owner = self.register(self.client, "space-owner@example.invalid")
        document_id = self.upload(self.client, "shared.txt", "PostgreSQL index " * 40)
        self.register(self.other, "space-recipient@example.invalid")
        recipient = self.other.get("/profile").json()

        share = self.client.post("/space/shares", json={
            "item_type": "document",
            "item_id": document_id,
            "username": recipient["username"],
        })
        self.assertEqual(share.status_code, 201)
        shared = self.other.get("/space/shared").json()["items"]
        self.assertEqual([item["id"] for item in shared], [document_id])
        self.assertEqual(
            self.other.get(f"/documents/{document_id}/content").content,
            b"PostgreSQL index " * 40,
        )
        self.assertEqual(self.other.delete(f"/documents/{document_id}").status_code, 404)

        async def answer(*args, **kwargs):
            yield {"status": "streaming", "token": "Shared evidence"}

        with patch.object(chat, "generate_response", answer):
            with self.other.websocket_connect("/ws/chat") as socket:
                socket.send_json({
                    "message": "PostgreSQL",
                    "workspace_id": self.other.get("/auth/session").json()["account"]["id"],
                    "options": {"metadata": True, "selected_document_ids": [document_id]},
                })
                metadata = socket.receive_json()
                self.assertEqual(metadata["status"], "metadata")
                self.assertEqual(
                    {source["document_id"] for source in metadata["sources"]},
                    {document_id},
                )
                self.assertEqual(socket.receive_json()["status"], "streaming")
                self.assertEqual(socket.receive_json()["status"], "done")

        self.assertEqual(
            self.client.delete(f"/space/shares/{share.json()['id']}").status_code,
            200,
        )
        self.assertEqual(self.other.get(f"/documents/{document_id}").status_code, 404)
        share = self.client.post("/space/shares", json={
            "item_type": "document",
            "item_id": document_id,
            "username": recipient["username"],
        })
        self.assertEqual(share.status_code, 201)
        trashed = self.client.post(f"/documents/{document_id}/trash")
        self.assertEqual(trashed.status_code, 200)
        self.assertEqual(self.client.get("/documents").json()["documents"], [])
        self.assertEqual(
            [item["id"] for item in self.client.get("/documents?view=trash").json()["documents"]],
            [document_id],
        )
        self.assertEqual(self.other.get("/space/shared").json()["items"], [])
        self.assertEqual(self.client.post(f"/documents/{document_id}/restore").status_code, 200)
        self.assertEqual(self.client.get("/documents").json()["document_count"], 1)
        self.assertEqual(self.other.get(f"/documents/{document_id}").status_code, 404)

        artifact = self.client.post("/artifacts", json={
            "kind": "writing", "filename": "report.md", "content": "# Notes",
        }).json()
        renamed = self.client.patch(f"/artifacts/{artifact['id']}", json={
            "filename": "updated.md", "project_id": None,
        })
        self.assertEqual(renamed.json()["filename"], "updated.md")
        duplicate = self.client.post(f"/artifacts/{artifact['id']}/duplicate", json={})
        self.assertEqual(duplicate.status_code, 201)
        self.assertEqual(duplicate.json()["content"], "# Notes")
        self.assertEqual(self.client.post(f"/artifacts/{artifact['id']}/trash").status_code, 200)
        self.assertEqual(
            [item["id"] for item in self.client.get("/artifacts").json()["artifacts"]],
            [duplicate.json()["id"]],
        )
        self.assertEqual(
            self.client.get("/artifacts?view=trash").json()["artifacts"][0]["id"],
            artifact["id"],
        )
        self.assertEqual(self.client.post(f"/artifacts/{artifact['id']}/restore").status_code, 200)
        self.assertEqual(self.other.get(f"/artifacts/{artifact['id']}").status_code, 404)
