import logging
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

from accounts import (
    account_by_id,
    router as accounts_router,
    update_account_name,
    workspace_owner,
)
from chat import router as chat_router
from rag import (
    add_document,
    clear_documents,
    delete_document,
    get_document,
    get_original,
    list_documents,
    restore_document,
    store_original,
    trash_document,
    update_document_metadata,
    unassign_project,
)
from workspace_store import (
    artifact_versions,
    create_share,
    delete_artifact,
    delete_project,
    get_artifact,
    get_project,
    list_artifacts,
    list_projects,
    list_shares_received,
    list_shares_sent,
    delete_item_shares,
    revoke_share,
    save_artifact,
    save_project,
    get_profile,
    get_public_profile,
    get_user_preferences,
    leave_share,
    save_user_preferences,
    shared_document_owners,
    shared_item_owner,
    trash_artifact,
    restore_artifact,
    duplicate_artifact,
    update_artifact_metadata,
    update_profile,
)

app = FastAPI(title="MindBridge AI", version="3.0.0")
app.include_router(chat_router)
app.include_router(accounts_router)
logger = logging.getLogger("uvicorn.error")

MAX_FILE_SIZE = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}


class ProjectPayload(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    preferences: dict | None = None


class ArtifactPayload(BaseModel):
    kind: str
    filename: str
    content: str
    project_id: str | None = None


class ProfilePayload(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)
    username: str = Field(min_length=3, max_length=30)
    bio: str = Field(default="", max_length=500)
    is_public: bool = False
    project_ids: list[str] = Field(default_factory=list, max_length=12)


class PreferencesPayload(BaseModel):
    preferences: dict


class ArtifactMetadataPayload(BaseModel):
    filename: str = Field(min_length=1, max_length=160)
    project_id: str | None = None


class SharePayload(BaseModel):
    item_type: str
    item_id: str = Field(min_length=1, max_length=64)
    username: str = Field(min_length=3, max_length=30)


class DuplicatePayload(BaseModel):
    project_id: str | None = None


class DocumentMetadataPayload(BaseModel):
    filename: str | None = Field(default=None, max_length=255)
    project_id: str | None = None


def _authorized_document_owner(document_id, owner, include_trashed=False):
    if get_document(document_id, owner, include_trashed=include_trashed):
        return owner
    shared_owner = shared_item_owner(owner, "document", document_id)
    if shared_owner and get_document(document_id, shared_owner):
        return shared_owner
    return None


def _authorized_artifact_owner(artifact_id, owner):
    if get_artifact(artifact_id, owner):
        return owner
    shared_owner = shared_item_owner(owner, "artifact", artifact_id)
    if shared_owner:
        artifact = get_artifact(artifact_id, shared_owner)
        if artifact and not artifact.get("deleted_at"):
            return shared_owner
    return None


@app.get("/")
async def home():
    return {"message": "Welcome to DevAssist Chatbot", "status": "Backend is running"}


@app.get("/health")
def health():
    return {"status": "ok", "version": app.version}


@app.get("/profile")
def read_profile(owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to view your profile.")
    account = account_by_id(owner)
    if account is None:
        raise HTTPException(status_code=401, detail="Your account is no longer available.")
    return get_profile(owner, account["name"])


@app.patch("/profile")
def edit_profile(payload: ProfilePayload, owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to edit your profile.")
    try:
        profile = update_profile(
            owner,
            payload.display_name,
            payload.username,
            payload.bio,
            payload.is_public,
            payload.project_ids,
        )
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    update_account_name(owner, payload.display_name.strip())
    return get_profile(owner, payload.display_name.strip())


@app.get("/profiles/{username}")
def read_public_profile(username: str):
    profile = get_public_profile(username)
    if profile is None:
        raise HTTPException(status_code=404, detail="Public profile not found.")
    account = account_by_id(profile.pop("owner_id"))
    if account is None:
        raise HTTPException(status_code=404, detail="Public profile not found.")
    return {**profile, "display_name": account["name"]}


@app.get("/settings/preferences")
def read_preferences(owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to access account settings.")
    return {"preferences": get_user_preferences(owner)}


@app.put("/settings/preferences")
def edit_preferences(
    payload: PreferencesPayload,
    owner: str | None = Depends(workspace_owner),
):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to save account settings.")
    try:
        return {"preferences": save_user_preferences(owner, payload.preferences)}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.get("/documents")
def get_documents(
    project_id: str | None = None,
    view: str = Query(default="all", pattern="^(all|trash)$"),
    owner: str | None = Depends(workspace_owner),
):
    if project_id and not get_project(project_id, owner):
        raise HTTPException(status_code=404, detail="Project not found.")
    return list_documents(owner, project_id, trashed_only=view == "trash")


@app.get("/documents/{document_id}")
def get_document_details(
    document_id: str,
    project_id: str | None = None,
    owner: str | None = Depends(workspace_owner),
):
    document_owner = _authorized_document_owner(document_id, owner)
    document = get_document(document_id, document_owner) if document_owner else None
    if (
        document is None
        or (project_id and (document_owner != owner or document.get("project_id") != project_id))
    ):
        raise HTTPException(status_code=404, detail="Document not found.")
    if document_owner != owner:
        document.pop("project_id", None)
    return document


@app.get("/documents/{document_id}/content")
def get_document_content(
    document_id: str,
    download: bool = Query(default=False),
    project_id: str | None = None,
    owner: str | None = Depends(workspace_owner),
):
    document_owner = _authorized_document_owner(document_id, owner)
    document = get_document(document_id, document_owner) if document_owner else None
    if (
        document is None
        or (project_id and (document_owner != owner or document.get("project_id") != project_id))
    ):
        raise HTTPException(status_code=404, detail="Document not found.")
    original = get_original(document_id, document_owner)
    if original is None:
        raise HTTPException(
            status_code=404,
            detail="Original file is unavailable. Re-upload this document to preview it.",
        )
    extension = Path(document["filename"]).suffix.lower()
    media_type = {
        ".pdf": "application/pdf",
        ".txt": "text/plain; charset=utf-8",
        ".md": "text/markdown; charset=utf-8",
    }.get(extension, "application/octet-stream")
    filename = quote(document["filename"])
    disposition = "attachment" if download else "inline"
    return Response(
        content=original["content"],
        media_type=media_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{filename}",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.delete("/documents/{document_id}")
def remove_document(document_id: str, owner: str | None = Depends(workspace_owner)):
    try:
        snapshot = delete_document(document_id, owner)
    except Exception:
        logger.exception("event=document_delete_failed")
        raise HTTPException(status_code=500, detail="Unable to delete the document.")
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    delete_item_shares(owner, "document", document_id)
    logger.info("event=document_deleted document_id=%s", document_id)
    return snapshot


@app.post("/documents/{document_id}/trash")
def move_document_to_trash(document_id: str, owner: str | None = Depends(workspace_owner)):
    snapshot = trash_document(document_id, owner)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    delete_item_shares(owner, "document", document_id)
    return snapshot


@app.post("/documents/{document_id}/restore")
def restore_document_from_trash(document_id: str, owner: str | None = Depends(workspace_owner)):
    document = restore_document(document_id, owner)
    if document is None:
        raise HTTPException(status_code=404, detail="Trashed document not found.")
    return document


@app.patch("/documents/{document_id}")
def move_document(
    document_id: str,
    payload: DocumentMetadataPayload,
    owner: str | None = Depends(workspace_owner),
):
    if payload.project_id and not get_project(payload.project_id, owner):
        raise HTTPException(status_code=404, detail="Project not found.")
    try:
        document = update_document_metadata(
            document_id, owner, payload.project_id, payload.filename
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return document


@app.post("/documents/{document_id}/duplicate", status_code=201)
async def duplicate_document(
    document_id: str,
    payload: DuplicatePayload,
    owner: str | None = Depends(workspace_owner),
):
    if payload.project_id and not get_project(payload.project_id, owner):
        raise HTTPException(status_code=404, detail="Project not found.")
    source_owner = _authorized_document_owner(document_id, owner)
    if source_owner is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    original = get_original(document_id, source_owner)
    document = get_document(document_id, source_owner)
    if original is None or document is None:
        raise HTTPException(
            status_code=404,
            detail="Original file is unavailable. Re-upload this document to duplicate it.",
        )
    duplicate = await run_in_threadpool(
        add_document, document["filename"], original["content"], owner, payload.project_id
    )
    try:
        await run_in_threadpool(
            store_original, duplicate["id"], owner, document["filename"], original["content"]
        )
    except Exception:
        logger.exception("event=document_duplicate_store_failed document_id=%s", duplicate["id"])
        await run_in_threadpool(delete_document, duplicate["id"], owner)
        raise HTTPException(status_code=500, detail="Unable to duplicate the document.")
    return {
        "id": duplicate["id"],
        "filename": duplicate["filename"],
        "chunks": duplicate["chunks"],
        "project_id": duplicate.get("project_id"),
    }


@app.get("/space/shared")
def get_shared_items(owner: str | None = Depends(workspace_owner)):
    items = []
    for share in list_shares_received(owner):
        if share["item_type"] == "document":
            document = get_document(share["item_id"], share["owner_id"])
            if document is None:
                continue
            items.append({
                "id": document["id"],
                "filename": document["filename"],
                "chunks": document["chunks"],
                "page_count": document.get("page_count", 1),
                "project_id": None,
                "kind": "document",
                "is_shared": True,
                "shared_by": share["shared_by"],
                "shared_at": share["created_at"],
                "share_id": share["id"],
            })
        else:
            artifact = get_artifact(share["item_id"], share["owner_id"])
            if artifact is None or artifact.get("deleted_at"):
                continue
            items.append({
                "id": artifact["id"],
                "filename": artifact["filename"],
                "kind": artifact["kind"],
                "item_type": "artifact",
                "is_shared": True,
                "project_id": None,
                "created_at": artifact["created_at"],
                "updated_at": artifact["updated_at"],
                "shared_by": share["shared_by"],
                "shared_at": share["created_at"],
                "share_id": share["id"],
            })
    return {"items": items}


@app.get("/space/shares")
def get_sent_shares(owner: str | None = Depends(workspace_owner)):
    if owner is None:
        return {"shares": []}
    return {"shares": list_shares_sent(owner)}


@app.post("/space/shares", status_code=201)
def share_space_item(payload: SharePayload, owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to share workspace items.")
    if payload.item_type == "document" and get_document(payload.item_id, owner) is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    try:
        return create_share(owner, payload.username, payload.item_type, payload.item_id)
    except PermissionError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.delete("/space/shares/{share_id}")
def remove_space_share(share_id: str, owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to manage shared items.")
    if not revoke_share(share_id, owner):
        raise HTTPException(status_code=404, detail="Share not found.")
    return {"status": "revoked"}


@app.delete("/space/shared/{share_id}")
def leave_shared_item(share_id: str, owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to manage shared items.")
    if not leave_share(share_id, owner):
        raise HTTPException(status_code=404, detail="Shared item not found.")
    return {"status": "removed"}


@app.delete("/documents")
def remove_all_documents(confirm: bool = False, owner: str | None = Depends(workspace_owner)):
    if not confirm:
        raise HTTPException(status_code=400, detail="Set confirm=true to clear all documents.")
    try:
        return clear_documents(owner)
    except Exception:
        logger.exception("event=document_clear_failed")
        raise HTTPException(status_code=500, detail="Unable to clear the document library.")


@app.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    project_id: str | None = Form(default=None, max_length=64),
    owner: str | None = Depends(workspace_owner),
):
    try:
        if project_id and not get_project(project_id, owner):
            raise HTTPException(status_code=404, detail="Project not found.")
        filename = file.filename or ""
        if len(filename) > 255:
            raise HTTPException(status_code=400, detail="The filename must be 255 characters or fewer.")
        if Path(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Only PDF, TXT and MD files are allowed.")

        content = await file.read(MAX_FILE_SIZE)
        if len(content) >= MAX_FILE_SIZE:
            raise HTTPException(status_code=413, detail="File must be smaller than 5 MB.")

        document = await run_in_threadpool(add_document, filename, content, owner, project_id)
        try:
            await run_in_threadpool(store_original, document["id"], owner, filename, content)
        except Exception:
            logger.exception("event=document_content_store_failed document_id=%s", document["id"])
            await run_in_threadpool(delete_document, document["id"], owner)
            raise
        logger.info("event=document_uploaded document_id=%s chunks=%d", document["id"], document["chunks"])
        return {
            "status": "success",
            "chunks_processed": document["chunks"],
            "filename": filename,
            "document_id": document["id"],
            "project_id": document.get("project_id"),
            "page_count": document.get("page_count", 1),
        }
    except HTTPException:
        raise
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception:
        logger.exception("event=document_upload_failed")
        raise HTTPException(status_code=500, detail="Unable to process document.")
    finally:
        await file.close()


@app.get("/projects")
def get_projects(owner: str | None = Depends(workspace_owner)):
    return {"projects": list_projects(owner)}


@app.post("/projects", status_code=201)
def create_project(payload: ProjectPayload, owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to create a project.")
    try:
        return save_project(owner, payload.name, preferences=payload.preferences)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.patch("/projects/{project_id}")
def update_project(
    project_id: str,
    payload: ProjectPayload,
    owner: str | None = Depends(workspace_owner),
):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to manage projects.")
    current = get_project(project_id, owner)
    if current is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    try:
        return save_project(
            owner,
            payload.name,
            project_id,
            payload.preferences,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.delete("/projects/{project_id}")
def remove_project(project_id: str, owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to manage projects.")
    if not get_project(project_id, owner):
        raise HTTPException(status_code=404, detail="Project not found.")
    unassign_project(owner, project_id)
    if not delete_project(project_id, owner):
        raise HTTPException(status_code=404, detail="Project not found.")
    return {"status": "deleted", "project_id": project_id}


@app.get("/artifacts")
def get_artifacts(
    project_id: str | None = None,
    view: str = Query(default="all", pattern="^(all|trash)$"),
    owner: str | None = Depends(workspace_owner),
):
    if project_id and not get_project(project_id, owner):
        raise HTTPException(status_code=404, detail="Project not found.")
    return {"artifacts": list_artifacts(owner, project_id, trashed_only=view == "trash")}


@app.post("/artifacts", status_code=201)
def create_artifact(payload: ArtifactPayload, owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to save workspace artifacts.")
    try:
        return save_artifact(
            owner,
            payload.kind,
            payload.filename,
            payload.content,
            payload.project_id,
        )
    except PermissionError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.get("/artifacts/{artifact_id}")
def get_artifact_content(
    artifact_id: str,
    project_id: str | None = None,
    owner: str | None = Depends(workspace_owner),
):
    artifact_owner = _authorized_artifact_owner(artifact_id, owner)
    artifact = get_artifact(artifact_id, artifact_owner) if artifact_owner else None
    if (
        artifact is None
        or artifact.get("deleted_at")
        or (project_id and (artifact_owner != owner or artifact.get("project_id") != project_id))
    ):
        raise HTTPException(status_code=404, detail="Artifact not found.")
    if artifact_owner != owner:
        artifact["project_id"] = None
    artifact.pop("owner_id", None)
    return artifact


@app.put("/artifacts/{artifact_id}")
def update_artifact(
    artifact_id: str,
    payload: ArtifactPayload,
    owner: str | None = Depends(workspace_owner),
):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to save workspace artifacts.")
    try:
        artifact = save_artifact(
            owner,
            payload.kind,
            payload.filename,
            payload.content,
            payload.project_id,
            artifact_id,
        )
    except PermissionError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    return artifact


@app.patch("/artifacts/{artifact_id}")
def update_artifact_metadata_route(
    artifact_id: str,
    payload: ArtifactMetadataPayload,
    owner: str | None = Depends(workspace_owner),
):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to manage workspace artifacts.")
    try:
        artifact = update_artifact_metadata(
            artifact_id, owner, payload.filename, payload.project_id
        )
    except PermissionError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    return artifact


@app.post("/artifacts/{artifact_id}/duplicate", status_code=201)
def duplicate_artifact_route(
    artifact_id: str,
    payload: DuplicatePayload,
    owner: str | None = Depends(workspace_owner),
):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to manage workspace artifacts.")
    if payload.project_id and not get_project(payload.project_id, owner):
        raise HTTPException(status_code=404, detail="Project not found.")
    try:
        artifact = duplicate_artifact(artifact_id, owner, payload.project_id)
    except PermissionError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    artifact.pop("owner_id", None)
    return artifact


@app.post("/artifacts/{artifact_id}/trash")
def move_artifact_to_trash(artifact_id: str, owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to manage workspace artifacts.")
    if not trash_artifact(artifact_id, owner):
        raise HTTPException(status_code=404, detail="Artifact not found.")
    return {"status": "trashed", "artifact_id": artifact_id}


@app.post("/artifacts/{artifact_id}/restore")
def restore_artifact_from_trash(artifact_id: str, owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to manage workspace artifacts.")
    if not restore_artifact(artifact_id, owner):
        raise HTTPException(status_code=404, detail="Trashed artifact not found.")
    return {"status": "restored", "artifact_id": artifact_id}


@app.get("/artifacts/{artifact_id}/versions")
def get_artifact_versions(
    artifact_id: str,
    project_id: str | None = None,
    owner: str | None = Depends(workspace_owner),
):
    artifact = get_artifact(artifact_id, owner)
    if artifact is None or (project_id and artifact.get("project_id") != project_id):
        raise HTTPException(status_code=404, detail="Artifact not found.")
    versions = artifact_versions(artifact_id, owner)
    if versions is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    return {"versions": versions}


@app.delete("/artifacts/{artifact_id}")
def remove_artifact(artifact_id: str, owner: str | None = Depends(workspace_owner)):
    if owner is None:
        raise HTTPException(status_code=401, detail="Sign in to manage workspace artifacts.")
    if not delete_artifact(artifact_id, owner):
        raise HTTPException(status_code=404, detail="Artifact not found.")
    return {"status": "deleted", "artifact_id": artifact_id}
