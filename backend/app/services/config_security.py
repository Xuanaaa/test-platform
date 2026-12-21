"""Require TLS and an authenticated principal before processing configuration envelopes."""

import hmac
import json
from dataclasses import dataclass
from functools import lru_cache
from typing import TypeVar

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwcrypto import jwe, jwk
from jwcrypto.common import base64url_decode
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.config_keys import Keys, digest, load_keys
from app.database import get_db
from app.models import ConfigGitlab, ConfigToken, utcnow


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Envelope(StrictModel):
    sealed: str = Field(max_length=4_000_000, description="Compact JWE (RSA-OAEP-256 / A256GCM)")


def server_keys(request: Request) -> Keys:
    local = {"127.0.0.1", "::1", "localhost"}
    if request.url.scheme != "https" and not (
        settings.config_allow_local_http
        and request.client
        and request.client.host in local
        and request.url.hostname in local
    ):
        raise HTTPException(403, "变量服务仅允许 HTTPS")
    try:
        path = settings.config_key_file.resolve()
        if path.is_relative_to(settings.storage_path):
            raise ValueError()
        return load_keys(path)
    except Exception:
        raise HTTPException(503, "变量服务密钥未初始化或不可用") from None


@dataclass(frozen=True)
class Principal:
    role: str
    project_id: str = ""
    env_name: str = ""
    protected: bool = False

    def require(self, *roles: str):
        if self.role not in roles:
            raise HTTPException(403, "令牌没有此操作权限")

    def check_target(self, project_id: str, env_name: str):
        if self.role != "admin" and (self.project_id != project_id or self.env_name != env_name):
            raise HTTPException(403, "令牌与项目或环境不匹配")


@lru_cache(maxsize=2)
def gitlab_keys(issuer: str):
    return jwt.PyJWKClient(issuer + "/oauth/discovery/keys", timeout=5)


def gitlab_principal(db: Session, token: str) -> Principal:
    issuer = settings.config_gitlab_issuer.rstrip("/")
    if not issuer.startswith("https://"):
        raise HTTPException(401, "未启用 GitLab ID token")
    try:
        key = gitlab_keys(issuer).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=settings.config_gitlab_audience,
            options={"require": ["exp", "iat", "sub", "project_id", "ref_protected", "environment"]},
        )
        gitlab_id = str(claims["project_id"])
        if str(claims.get("job_project_id", gitlab_id)) != gitlab_id:
            raise ValueError()
        env = claims["environment"]
        if not isinstance(env, str):
            raise ValueError()
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        raise HTTPException(401, "GitLab 作业身份无效或未绑定该环境") from None
    binding = db.get(ConfigGitlab, (gitlab_id, env))
    protected = claims["ref_protected"] is True or claims["ref_protected"] == "true"
    if not binding or binding.env_name != env or (binding.protected_only and not protected):
        raise HTTPException(403, "此作业无权读取项目环境")
    return Principal("runtime", binding.project_id, binding.env_name, protected)


def authenticate(
    keys: Keys = Depends(server_keys),
    auth: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False)),
    db: Session = Depends(get_db),
) -> Principal:
    if not auth or len(auth.credentials) > 16384:
        raise HTTPException(401, "需要有效的 Bearer 令牌")
    raw = auth.credentials
    hashed = digest(raw)
    if hmac.compare_digest(hashed, keys.admin_hash):
        return Principal("admin")
    if hmac.compare_digest(hashed, keys.provision_hash):
        return Principal("provision")
    if raw.count(".") == 2:
        return gitlab_principal(db, raw)
    grant = db.scalar(select(ConfigToken).where(ConfigToken.digest == hashed))
    if not grant or grant.expires_at <= utcnow():
        raise HTTPException(401, "令牌无效或已过期")
    return Principal(grant.purpose, grant.project_id, grant.env_name, grant.protected)


T = TypeVar("T", bound=BaseModel)


@dataclass
class Exchange:
    actor: Principal
    keys: Keys
    data: dict
    reply_key: jwk.JWK

    def read(self, schema: type[T]) -> T:
        try:
            return schema.model_validate(self.data)
        except ValidationError as exc:
            # Do not include inputs, custom messages, or unknown field names.
            fields = {str(e["loc"][0]) for e in exc.errors() if e["loc"]}
            names = ", ".join(sorted(fields.intersection(schema.model_fields)))
            raise HTTPException(422, f"请求字段不合法 {names}".rstrip()) from None

    def reply(self, data: dict) -> Envelope:
        msg = jwe.JWE(
            json.dumps(data, ensure_ascii=False).encode(),
            protected={"alg": "dir", "enc": "A256GCM"},
            recipient=self.reply_key,
        )
        return Envelope.model_construct(sealed=msg.serialize(compact=True))


def exchange(
    request: Request,
    body: Envelope,
    actor: Principal = Depends(authenticate),
    keys: Keys = Depends(server_keys),
) -> Exchange:
    try:
        msg = jwe.JWE(algs=["RSA-OAEP-256", "A256GCM"])
        msg.deserialize(body.sealed)
        if msg.jose_header != {"alg": "RSA-OAEP-256", "enc": "A256GCM"}:
            raise ValueError()
        msg.decrypt(keys.transport)
        obj = json.loads(msg.payload)
        if obj["path"] != request.url.path or not isinstance(obj["data"], dict):
            raise ValueError()
        secret = obj["reply_key"]
        if not isinstance(secret, str) or len(base64url_decode(secret)) != 32:
            raise ValueError()
        return Exchange(actor, keys, obj["data"], jwk.JWK(kty="oct", k=secret))
    except Exception:
        raise HTTPException(400, "配置请求必须使用有效的加密信封") from None
