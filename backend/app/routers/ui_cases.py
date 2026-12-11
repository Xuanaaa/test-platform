import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Project, UiAutoCase, UiAutoRepo

router = APIRouter(tags=["UI Case Catalog"])


class UiCatalogIngest(BaseModel):
    project_key: str
    repo_key: str
    git_url: str = ""
    default_branch: str = "main"
    catalog: dict[str, Any]


def _catalog_file(repo_key: str) -> Path:
    d = settings.storage_path / "catalogs"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{Path(repo_key).name}.json"


@router.post("/api/v1/ingest/ui-catalog")
def ingest_ui_catalog(payload: UiCatalogIngest, db: Session = Depends(get_db)):
    """接收外部 SDK (e2e-catalog) 静态解析上报的 case-catalog.json，同步用例资产并持久化完整目录。"""
    proj = db.scalar(select(Project).where(Project.project_key == payload.project_key))
    if not proj:
        raise HTTPException(status_code=404, detail=f"未找到项目 project_key={payload.project_key}")

    repo = db.scalar(select(UiAutoRepo).where(UiAutoRepo.repo_key == payload.repo_key))
    if not repo:
        repo = UiAutoRepo(
            project_id=proj.id,
            repo_key=payload.repo_key,
            git_url=payload.git_url,
            default_branch=payload.default_branch,
            lint_status="PASS",
        )
        db.add(repo)
        db.flush()

    # Persist full static catalog JSON for lossless visualization
    _catalog_file(repo.repo_key).write_text(
        json.dumps(payload.catalog, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Sync lightweight case index into MySQL tp_ui_auto_case
    cases = payload.catalog.get("cases") or []
    existing_cases = db.scalars(
        select(UiAutoCase).where(UiAutoCase.repo_id == repo.id)
    ).all()
    for ec in existing_cases:
        db.delete(ec)
    db.flush()

    for c in cases:
        eng = "YAML" if "yaml" in str(c.get("engine", "")).lower() else "PW"
        db.add(
            UiAutoCase(
                project_id=proj.id,
                repo_id=repo.id,
                case_key=f"{c.get('filePath', '')}::{c.get('name', '')}"[:255],
                name=str(c.get("name", ""))[:255],
                engine_type=eng,
                tags=c.get("tags") or [],
                owner_name=str(c.get("owner", ""))[:64],
            )
        )
    db.commit()
    return {
        "repo_key": repo.repo_key,
        "synced_cases": len(cases),
        "project_key": proj.project_key,
    }


@router.get("/api/v1/ui-cases/catalog")
def list_ui_case_catalogs(project_id: str | None = None, db: Session = Depends(get_db)):
    """返回当前项目下各自动化仓库及其静态解析用例目录（供左侧仓库-业务域树与右侧可视化视图使用）。"""
    q = select(UiAutoRepo)
    if project_id:
        q = q.where(UiAutoRepo.project_id == project_id)
    repos = db.scalars(q).all()

    result = []
    for repo in repos:
        f = _catalog_file(repo.repo_key)
        catalog = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
        result.append(
            {
                "repo": {
                    "id": repo.id,
                    "repo_key": repo.repo_key,
                    "git_url": repo.git_url,
                    "default_branch": repo.default_branch,
                    "sdk_version": repo.sdk_version,
                    "lint_status": repo.lint_status,
                },
                "catalog": catalog,
            }
        )
    return result
