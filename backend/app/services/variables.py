"""Variable definitions, project overlays, and runtime-only expansion."""

import json
import re
from collections.abc import Iterable
from typing import Annotated, Literal

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import MetaData, Table, inspect, or_, select
from sqlalchemy.orm import Session

from app.models import ConfigTarget, ConfigVariable, new_id, utcnow
from app.services.config_security import StrictModel

Key = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")]
Environment = Annotated[str, Field(pattern=r"^(\*|[a-zA-Z0-9_][a-zA-Z0-9_./-]{0,63})$")]
Visibility = Literal["visible", "masked", "masked_and_hidden"]
Value = Annotated[str, Field(max_length=10000)]


class Definition(StrictModel):
    var_key: Key
    environments: list[Environment] = Field(default_factory=lambda: ["*"], min_length=1, max_length=64)
    visibility: Visibility = "masked"
    variable_type: Literal["env_var", "file"] = "env_var"
    protected: bool = False
    expand: bool = False
    required: bool = False
    description: str = Field(default="", max_length=300)
    value: Value | None = None

    @model_validator(mode="after")
    def validate_definition(self):
        if self.var_key in {"TP_TOKEN", "TP_TOKEN_FILE", "TP_PROJECT_ID", "TP_PROJECT_KEY"}:
            raise HTTPException(422, "该键名为平台接入工具保留")
        envs = self.environments
        if len(set(envs)) != len(envs) or ("*" in envs and len(envs) != 1):
            raise HTTPException(422, "环境不能重复或混用通配符")
        if self.expand and self.visibility != "visible":
            raise HTTPException(422, "只有设为“直接显示”的变量才能引用其他变量")
        if self.value is not None:
            validate_value(self.var_key, self.value, self.visibility, self.required)
        return self


class Edit(Definition):
    scope: Literal["global", "project"] = "project"
    id: str | None = None
    revision: int | None = None


def validate_value(key: str, value: str, visibility: str, required: bool):
    if "\x00" in value or (required and not value):
        raise HTTPException(422, f"{key} 的值含空字符或缺少必填值")
    if visibility != "visible" and (len(value) < 8 or re.search(r"\s", value) or key == value):
        raise HTTPException(422, f"{key} 的值至少需要 8 个字符，不能包含空白字符或与变量名相同")


def environments(item: ConfigVariable) -> list[str]:
    return sorted(t.env_name for t in item.targets)


def encrypt(storage: Fernet, item: ConfigVariable, value: str):
    # Bind each ciphertext to its record, so swapping database values fails closed.
    item.encrypted_value = storage.encrypt(json.dumps([item.id, value]).encode()).decode()


def decrypt(storage: Fernet, item: ConfigVariable) -> str | None:
    if item.encrypted_value is None:
        return None
    try:
        record, value = json.loads(storage.decrypt(item.encrypted_value.encode()))
        if record != item.id:
            raise ValueError()
        return value
    except (InvalidToken, ValueError):
        raise HTTPException(503, "变量解密失败，请检查存储密钥") from None


def metadata(item: ConfigVariable) -> dict:
    return {
        "id": item.id,
        "scope": "project" if item.project_id else "global",
        "var_key": item.var_key,
        "environments": environments(item),
        "variable_type": item.variable_type,
        "visibility": item.visibility,
        "protected": item.protected,
        "expand": item.expand,
        "required": item.required,
        "description": item.description,
        "configured": item.encrypted_value is not None,
        "revision": item.revision,
        "updated_at": item.updated_at.isoformat() + "Z",
    }


def find_item(db: Session, project_id: str, item_id: str, revision: int) -> ConfigVariable:
    item = db.get(ConfigVariable, item_id)
    if not item or item.project_id not in (None, project_id):
        raise HTTPException(404, "变量不存在")
    if item.revision != revision:
        raise HTTPException(409, "变量已变更，请刷新后重试")
    return item


def save_definition(
    db: Session,
    storage: Fernet,
    owner: str | None,
    definition: Definition,
    item: ConfigVariable | None = None,
) -> ConfigVariable:
    if item is None:
        if definition.value is None and not definition.required:
            raise HTTPException(422, f"{definition.var_key} 未填写变量值")
        item = ConfigVariable(id=new_id(), project_id=owner, var_key=definition.var_key)
        db.add(item)
    else:
        if item.project_id != owner or item.var_key != definition.var_key:
            raise HTTPException(409, "不能修改变量名或所属层级")
        if (item.visibility == "masked_and_hidden") != (definition.visibility == "masked_and_hidden"):
            raise HTTPException(409, "“保存后不可查看”只能在新增变量时设置")
        if definition.value is None:
            if item.visibility == "masked" and definition.visibility == "visible":
                raise HTTPException(409, "改为“直接显示”时请重新输入变量值")
            current = decrypt(storage, item)
            if current is None and not definition.required:
                raise HTTPException(422, "请先填写变量值")
            if current is not None:
                validate_value(item.var_key, current, definition.visibility, definition.required)
    if definition.value is not None:
        encrypt(storage, item, definition.value)
    for field in ("visibility", "variable_type", "protected", "expand", "required", "description"):
        setattr(item, field, getattr(definition, field))
    old = {t.env_name: t for t in item.targets}
    slot = f"{owner or '*'}:{item.var_key}"
    item.targets = [old.get(env) or ConfigTarget(slot=slot, env_name=env) for env in definition.environments]
    item.updated_at = utcnow()  # also advance revision for target-only changes
    db.flush()
    return item


def definitions(db: Session, project_id: str, *, include_global: bool = True) -> list[ConfigVariable]:
    owner = ConfigVariable.project_id == project_id
    if include_global:
        owner = or_(owner, ConfigVariable.project_id.is_(None))
    return list(db.scalars(select(ConfigVariable).where(owner).order_by(ConfigVariable.var_key)))


def effective(
    items: Iterable[ConfigVariable], env_name: str, *, protected: bool
) -> dict[str, ConfigVariable]:
    result = {}
    # A project override wins even over an environment-specific global entry.
    ordered = sorted(items, key=lambda v: (v.project_id is not None, "*" not in environments(v)))
    for item in ordered:
        if item.protected and not protected:
            continue
        if any(t.env_name in ("*", env_name) for t in item.targets):
            result[item.var_key] = item
    return result


REFERENCE = re.compile(r"\$\$|\$\{([A-Za-z_]\w*)\}|\$([A-Za-z_]\w*)", re.ASCII)


def runtime_values(storage: Fernet, selected: dict[str, ConfigVariable]) -> list[dict]:
    values = {k: decrypt(storage, v) for k, v in selected.items()}
    missing = [k for k, v in selected.items() if v.required and not values[k]]
    if missing:
        raise HTTPException(409, "缺少必填变量 " + ", ".join(missing))
    resolved: dict[str, str] = {}

    def resolve(key: str, stack: tuple[str, ...] = ()) -> str:
        if key in resolved:
            return resolved[key]
        if key in stack or len(stack) >= 32:
            raise HTTPException(409, "变量循环引用或超过 32 层")
        if key not in values or values[key] is None:
            raise HTTPException(409, "引用了未配置或无权限的变量")
        value = values[key]
        if selected[key].expand:
            size = 0

            def replace(match: re.Match) -> str:
                nonlocal size
                ref = match[1] or match[2]
                if ref in selected and selected[ref].variable_type == "file":
                    raise HTTPException(409, "文件变量不支持被引用")
                part = resolve(ref, stack + (key,)) if ref else "$"
                size += len(part)
                if size > 65536:
                    raise HTTPException(409, "展开结果过长")
                return part

            value = REFERENCE.sub(replace, value)
        resolved[key] = value
        return value

    return [
        {
            "var_key": k,
            "value": resolve(k),
            "variable_type": v.variable_type,
            "sensitive": v.visibility != "visible",
        }
        for k, v in selected.items()
    ]


def migrate_legacy(db: Session, storage: Fernet) -> int:
    connection = db.connection()
    if not inspect(connection).has_table("tp_project_env_var"):
        return 0
    legacy = Table("tp_project_env_var", MetaData(), autoload_with=connection, resolve_fks=False)
    rows = db.execute(select(legacy).with_for_update()).all()
    for row in rows:
        # Preserve old values (including short passwords) without making them revealable.
        definition = Definition(
            var_key=row.var_key,
            environments=[row.env_name],
            visibility="masked_and_hidden" if row.is_secret else "visible",
            description=row.description,
            required=True,
        )
        item = save_definition(db, storage, row.project_id, definition)
        item.required = False
        encrypt(storage, item, row.var_value)
        db.execute(legacy.delete().where(legacy.c.id == row.id))
    db.flush()
    return len(rows)
