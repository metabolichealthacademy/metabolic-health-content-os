"""Authenticated review-only API; no publishing endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from content_os.persistence.database import get_engine
from content_os.social.approvals import ApprovalCenter, authenticate

router = APIRouter(prefix="/social/approvals", tags=["social approvals"])
bearer = HTTPBearer(auto_error=False)


def reviewer_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    try:
        token = credentials.credentials if credentials else ""
        authenticate(token)
        return token
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail="Reviewer authentication required") from exc


Token = Annotated[str, Depends(reviewer_token)]


class ScriptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(min_length=1, max_length=128)
    brief: dict


class PackageRequest(ScriptRequest):
    package: dict
    script_id: str = Field(min_length=36, max_length=36)


class PreviewRequest(ScriptRequest):
    package: dict
    package_id: str = Field(min_length=36, max_length=36)


class RevokeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=500)


def _run(operation, *args):
    try:
        return operation(*args)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="Approval denied") from exc
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail="Invalid review input") from exc


@router.post("/script", status_code=201)
def approve_script(request: ScriptRequest, token: Token) -> dict:
    center = ApprovalCenter(get_engine())
    return {"id": _run(center.approve_script, token, request.revision, request.brief)}


@router.post("/package", status_code=201)
def approve_package(request: PackageRequest, token: Token) -> dict:
    center = ApprovalCenter(get_engine())
    identifier = _run(
        center.approve_package, token, request.revision, request.brief,
        request.package, request.script_id,
    )
    return {"id": identifier}


@router.post("/preview")
def preview(request: PreviewRequest, token: Token) -> dict:
    return _run(
        ApprovalCenter(get_engine()).preview, token, request.revision,
        request.brief, request.package, request.package_id,
    )


@router.post("/{approval_id}/revoke")
def revoke(approval_id: str, request: RevokeRequest, token: Token) -> dict:
    _run(ApprovalCenter(get_engine()).revoke, token, approval_id, request.reason)
    return {"status": "revoked"}


@router.get("/history/{revision}")
def history(revision: str, token: Token) -> list[dict]:
    return _run(ApprovalCenter(get_engine()).history, token, revision)
