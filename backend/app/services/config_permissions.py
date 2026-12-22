"""Single integration point for the platform's future project authorization service."""

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict


class ConfigPermissions(BaseModel):
    # A future provider must explicitly grant each capability.
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    read: bool = False
    write_project: bool = False
    write_global: bool = False
    reveal_project: bool = False
    reveal_global: bool = False
    manage_access: bool = False

    def require(self, allowed: bool):
        if not self.read or not allowed:
            raise HTTPException(403, "无权执行此配置操作")

    def require_write(self, *, is_global: bool):
        self.require(self.write_global if is_global else self.write_project)


def get_config_permissions(request: Request, project_id: str) -> ConfigPermissions:
    """Replace this FastAPI dependency with trusted platform grants for this request and project."""
    # A machine credential must never acquire platform permissions as a fallback.
    if "authorization" in request.headers:
        raise HTTPException(403, "平台管理接口不接受自动化令牌")
    return ConfigPermissions(
        read=True, write_project=True, write_global=True,
        reveal_project=True, reveal_global=True, manage_access=True,
    )
