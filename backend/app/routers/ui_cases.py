import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Project, UiAutoCase, UiAutoRepo, UiExecutionRun

router = APIRouter(tags=["UI Case Catalog"])
ACTION_LABELS_PATH = Path(__file__).resolve().parent.parent / "static" / "e2e-viewer" / "action-labels.json"


@router.get("/api/v1/ui-cases/action-labels")
def get_action_labels():
    """返回用例目录与执行报告共用的动作中文映射字典（Single Source of Truth）。"""
    if not ACTION_LABELS_PATH.is_file():
        return JSONResponse(content={})
    return FileResponse(ACTION_LABELS_PATH, media_type="application/json; charset=utf-8")


@router.get("/api/v1/ui-cases/latest-replay")
def get_latest_case_replay(
    project_id: str | None = None,
    repo_key: str | None = None,
    case_name: str = "",
    file_path: str | None = None,
    db: Session = Depends(get_db),
):
    """查找指定用例最近一次执行记录及其 SDK 回放播放器地址（直接复用报告 SDK 组件）。"""
    target_name = case_name.strip()
    if not target_name:
        return {"found": False}

    q = select(UiExecutionRun).order_by(UiExecutionRun.started_at.desc())
    if project_id:
        q = q.where(UiExecutionRun.project_id == project_id)
    if repo_key:
        repo = db.scalar(select(UiAutoRepo).where(UiAutoRepo.repo_key == repo_key))
        if repo:
            q = q.where(UiExecutionRun.repo_id == repo.id)

    runs = db.scalars(q.limit(30)).all()
    norm_file = (file_path or "").replace("\\", "/").strip()

    for run in runs:
        idx_file = settings.storage_path / "reports" / run.run_key / "replay-index.json"
        if not idx_file.is_file():
            continue
        try:
            index_map = json.loads(idx_file.read_text(encoding="utf-8"))
        except Exception:
            continue

        matched = None
        for entry in index_map.values():
            e_name = str(entry.get("name", "")).strip()
            e_suite = str(entry.get("suite", "")).replace("\\", "/").strip()
            if e_name == target_name:
                if norm_file and e_suite and (norm_file.endswith(e_suite) or e_suite.endswith(norm_file)):
                    matched = entry
                    break
                if matched is None:
                    matched = entry

        if matched and matched.get("dataUrl"):
            from urllib.parse import quote

            data_url = str(matched["dataUrl"])
            player_url = f"/reports/{run.run_key}/midscene-player/index.html?data={quote(data_url, safe='/.-_')}&auto-play=0&video-only=1"
            return {
                "found": True,
                "run_key": run.run_key,
                "report_name": (run.summary_json or {}).get("reportName") or f"执行报告 #{run.run_key}",
                "branch": run.branch,
                "env_name": run.env_name,
                "status": str(matched.get("status", "passed")).lower(),
                "duration_ms": int(matched.get("durationMs") or 0),
                "executed_at": run.started_at.isoformat(),
                "failure_message": matched.get("failureMessage") or "",
                "player_url": player_url,
                "report_route": f"/ui-runs/{run.run_key}/report",
            }

    return {"found": False}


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
