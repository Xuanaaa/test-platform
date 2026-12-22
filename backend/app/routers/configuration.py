"""Encrypted endpoints. See docs/configuration.md for the inner JSON schemas."""

import secrets
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config_keys import Keys, digest
from app.database import get_db
from app.models import ConfigGitlab, ConfigToken, Project, utcnow
from app.services.config_permissions import ConfigPermissions, get_config_permissions
from app.services.config_security import (
    Envelope,
    Exchange,
    Principal,
    StrictModel,
    authenticate,
    exchange,
    server_keys,
)
from app.services.variables import (
    Definition,
    Edit,
    Environment,
    Key,
    Value,
    decrypt,
    definitions,
    effective,
    encrypt,
    environments,
    find_item,
    metadata,
    runtime_values,
    save_definition,
    validate_value,
)

router = APIRouter(prefix="/api/v1/config", tags=["Encrypted configuration"])
project = "/projects/{project_id}"

PlatformAccess = Annotated[ConfigPermissions, Depends(get_config_permissions)]
Machine = Annotated[Principal, Depends(authenticate)]
Encrypted = Annotated[Exchange, Depends(exchange)]


class GitlabBinding(StrictModel):
    gitlab_id: str = Field(pattern=r"^[1-9][0-9]{0,31}$")
    env_name: str = Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_./-]{0,63}$")
    protected_only: bool = True


def bind_gitlab(db: Session, project_id: str, req: GitlabBinding):
    existing = db.get(ConfigGitlab, (req.gitlab_id, req.env_name))
    if existing:
        if existing.project_id != project_id or existing.protected_only != req.protected_only:
            raise HTTPException(409, "该 GitLab 项目环境已有其他授权，请先撤销原授权")
        return
    db.add(ConfigGitlab(project_id=project_id, **req.model_dump()))
    db.flush()


class Onboard(StrictModel):
    project_key: str = Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    gitlab: list[GitlabBinding] = Field(default_factory=list, max_length=100)
    variables: list[Definition] = Field(default_factory=list, max_length=500)


class Ref(StrictModel):
    id: str
    revision: int = Field(ge=1)


class EnvironmentRequest(StrictModel):
    env_name: Environment


class Issue(EnvironmentRequest):
    name: str = Field(min_length=1, max_length=80)
    purpose: Literal["sync", "runtime"]
    protected: bool = False
    days: int = Field(default=30, ge=1, le=365)


class TokenId(StrictModel):
    id: str


class Change(StrictModel):
    var_key: Key
    value: Value
    id: str | None = None
    revision: int | None = None
    visibility: Literal["visible", "masked", "masked_and_hidden"] = "masked"


class Push(EnvironmentRequest):
    changes: list[Change] = Field(max_length=500)


def require_project(db: Session, project_id: str):
    p = db.get(Project, project_id)
    if not p or p.id != project_id:
        raise HTTPException(404, "项目不存在")
    return p


@router.get("/public-key")
def public_key(keys: Keys = Depends(server_keys)):
    return keys.transport.export_public(as_dict=True)


@router.post("/onboard")
def onboard(actor: Machine, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    """Create a project and declare required variables atomically. Retries never replace values."""
    actor.require("provision")
    req = x.read(Onboard)
    if req.gitlab:
        raise HTTPException(403, "请在项目的访问令牌面板单独授权 GitLab 作业")
    p = db.scalar(select(Project).where(Project.project_key == req.project_key).with_for_update())
    created = p is None
    if created:
        p = Project(project_key=req.project_key, name=req.name, description=req.description)
        db.add(p)
        db.flush()
    elif p.project_key != req.project_key:
        raise HTTPException(409, "项目标识与已有项目大小写不一致")
    existing = definitions(db, p.id, include_global=False)
    slots = {(v.var_key, env): v for v in existing for env in environments(v)}
    added, skipped = [], []
    for var in req.variables:
        matches = [slots.get((var.var_key, env)) for env in var.environments]
        if any(matches):
            if (
                not all(matches)
                or len(set(matches)) != 1
                or environments(matches[0]) != sorted(var.environments)
            ):
                raise HTTPException(409, f"{var.var_key} 环境范围与已有变量重叠")
            skipped.append(var.var_key)
            continue
        item = save_definition(db, x.keys.storage, p.id, var)
        for env in var.environments:
            slots[(var.var_key, env)] = item
        added.append(var.var_key)
        existing.append(item)
    result = {
        "project_id": p.id,
        "project_key": p.project_key,
        "created": created,
        "added": added,
        "skipped": skipped,
        "missing": [v.var_key for v in existing if v.required and not v.encrypted_value],
    }
    db.commit()
    return x.reply(result)


@router.post(project + "/variables/list")
def list_variables(
    project_id: str, access: PlatformAccess, x: Encrypted, db: Session = Depends(get_db)
) -> Envelope:
    access.require(access.read)
    require_project(db, project_id)
    data = []
    for v in definitions(db, project_id):
        row = metadata(v)
        if v.visibility == "visible":
            row["value"] = decrypt(x.keys.storage, v)
        data.append(row)
    return x.reply({"variables": data, "permissions": access.model_dump()})


@router.post(project + "/variables/save")
def save(project_id: str, access: PlatformAccess, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    require_project(db, project_id)
    req = x.read(Edit)
    access.require_write(is_global=req.scope == "global")
    if (req.id is None) != (req.revision is None):
        raise HTTPException(422, "更新时需同时提供 id 和 revision")
    current = find_item(db, project_id, req.id, req.revision) if req.id is not None else None
    if current is not None:
        access.require_write(is_global=current.project_id is None)
    item = save_definition(db, x.keys.storage, project_id if req.scope == "project" else None, req, current)
    result = metadata(item)
    db.commit()
    return x.reply(result)


@router.post(project + "/variables/delete")
def delete(project_id: str, access: PlatformAccess, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    req = x.read(Ref)
    require_project(db, project_id)
    item = find_item(db, project_id, req.id, req.revision)
    access.require_write(is_global=item.project_id is None)
    db.delete(item)
    db.commit()
    return x.reply({"deleted": req.id})


@router.post(project + "/variables/reveal")
def reveal(project_id: str, access: PlatformAccess, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    req = x.read(Ref)
    require_project(db, project_id)
    item = find_item(db, project_id, req.id, req.revision)
    access.require(access.reveal_global if item.project_id is None else access.reveal_project)
    if item.visibility != "masked":
        raise HTTPException(403, "只有设为“点击后查看”的变量可以临时查看")
    return x.reply({"value": decrypt(x.keys.storage, item)})


@router.post(project + "/gitlab/bind")
def bind(project_id: str, access: PlatformAccess, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    access.require(access.manage_access)
    require_project(db, project_id)
    bind_gitlab(db, project_id, x.read(GitlabBinding))
    db.commit()
    return x.reply({"bound": True})


@router.post(project + "/gitlab/unbind")
def unbind(project_id: str, access: PlatformAccess, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    access.require(access.manage_access)
    req = x.read(GitlabBinding)
    grant = db.get(ConfigGitlab, (req.gitlab_id, req.env_name))
    if not grant or grant.project_id != project_id:
        raise HTTPException(404, "GitLab 授权不存在")
    db.delete(grant)
    db.commit()
    return x.reply({"bound": False})


@router.post(project + "/tokens/issue")
def issue_token(project_id: str, access: PlatformAccess, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    access.require(access.manage_access)
    require_project(db, project_id)
    req = x.read(Issue)
    if (req.purpose == "sync" and req.protected) or (req.purpose == "runtime" and req.env_name == "*"):
        raise HTTPException(422, "同步令牌不能访问受保护值，运行令牌必须指定单个环境")
    raw = secrets.token_urlsafe(32)
    grant = ConfigToken(
        project_id=project_id,
        name=req.name,
        purpose=req.purpose,
        protected=req.protected,
        digest=digest(raw),
        env_name=req.env_name,
        expires_at=utcnow() + timedelta(days=req.days),
    )
    db.add(grant)
    db.flush()
    result = {"token": raw, "id": grant.id}
    db.commit()
    return x.reply(result)


@router.post(project + "/tokens/list")
def list_tokens(project_id: str, access: PlatformAccess, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    access.require(access.manage_access)
    require_project(db, project_id)
    tokens = db.scalars(select(ConfigToken).where(ConfigToken.project_id == project_id))
    bindings = db.scalars(select(ConfigGitlab).where(ConfigGitlab.project_id == project_id))
    return x.reply(
        {
            "gitlab": [
                {"gitlab_id": b.gitlab_id, "env_name": b.env_name, "protected_only": b.protected_only}
                for b in bindings
            ],
            "tokens": [
                {
                    "id": t.id,
                    "name": t.name,
                    "purpose": t.purpose,
                    "env_name": t.env_name,
                    "protected": t.protected,
                    "expires_at": t.expires_at.isoformat() + "Z",
                }
                for t in tokens
            ],
        }
    )


@router.post(project + "/tokens/revoke")
def revoke(project_id: str, access: PlatformAccess, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    access.require(access.manage_access)
    req = x.read(TokenId)
    grant = db.get(ConfigToken, req.id)
    if not grant or grant.project_id != project_id:
        raise HTTPException(404, "令牌不存在")
    db.delete(grant)
    db.commit()
    return x.reply({"revoked": req.id})


def sync_items(db: Session, actor: Principal, project_id: str, env: str):
    actor.require("sync")
    actor.check_target(project_id, env)
    require_project(db, project_id)
    items = definitions(db, project_id, include_global=False)
    return effective(items, env, protected=True)


@router.post(project + "/sync/pull")
def pull(project_id: str, actor: Machine, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    req = x.read(EnvironmentRequest)
    items = sync_items(db, actor, project_id, req.env_name)
    data = []
    for v in items.values():
        row = metadata(v)
        row["writable"] = environments(v) == [req.env_name] and not v.protected
        if not v.protected and v.visibility != "masked_and_hidden":
            row["value"] = decrypt(x.keys.storage, v)
        elif v.encrypted_value is not None:
            row["writable"] = False
        data.append(row)
    return x.reply({"variables": data})


@router.post(project + "/sync/push")
def push(project_id: str, actor: Machine, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    req = x.read(Push)
    items = sync_items(db, actor, project_id, req.env_name)
    seen = set()
    for change in req.changes:
        key = change.var_key
        if key in seen:
            raise HTTPException(409, f"{key} 重复提交")
        seen.add(key)
        item = items.get(key)
        if item is None:
            if change.id is not None or change.revision is not None:
                raise HTTPException(409, f"{key} 已被删除")
            save_definition(
                db,
                x.keys.storage,
                project_id,
                Definition(
                    var_key=key,
                    value=change.value,
                    environments=[req.env_name],
                    visibility=change.visibility,
                ),
            )
        else:
            if item.id != change.id or item.revision != change.revision:
                raise HTTPException(409, f"{key} 已变更，请重新同步")
            if (
                item.protected
                or environments(item) != [req.env_name]
                or (item.visibility == "masked_and_hidden" and item.encrypted_value is not None)
            ):
                raise HTTPException(403, f"{key} 不能从此环境覆盖，请在平台维护")
            validate_value(key, change.value, item.visibility, item.required)
            encrypt(x.keys.storage, item, change.value)
    db.commit()
    return x.reply({"updated": sorted(seen)})


@router.post(project + "/runtime")
def runtime(project_id: str, actor: Machine, x: Encrypted, db: Session = Depends(get_db)) -> Envelope:
    actor.require("runtime")
    req = x.read(EnvironmentRequest)
    actor.check_target(project_id, req.env_name)
    if req.env_name == "*":
        raise HTTPException(422, "运行时必须指定环境")
    p = require_project(db, project_id)
    items = effective(definitions(db, project_id), req.env_name, protected=actor.protected)
    return x.reply(
        {"project_id": p.id, "project_key": p.project_key, "variables": runtime_values(x.keys.storage, items)}
    )
