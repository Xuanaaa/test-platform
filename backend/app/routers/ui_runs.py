from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import UiExecutionRun
from app.schemas import UiExecutionRunDetailOut, UiExecutionRunOut

router = APIRouter(prefix="/api/v1/ui-runs", tags=["UI Automation Runs"])


@router.get("", response_model=list[UiExecutionRunOut])
def list_ui_runs(
    project_id: str | None = None,
    version_id: str | None = None,
    plan_key: str | None = None,
    db: Session = Depends(get_db),
):
    q = select(UiExecutionRun)
    if project_id:
        q = q.where(UiExecutionRun.project_id == project_id)
    if version_id:
        q = q.where(UiExecutionRun.version_id == version_id)
    if plan_key:
        q = q.where(UiExecutionRun.plan_key == plan_key)
    runs = db.scalars(q.order_by(UiExecutionRun.started_at.desc())).all()
    return [UiExecutionRunOut.model_validate(r) for r in runs]


@router.get("/by-key/{run_key}", response_model=UiExecutionRunDetailOut)
def get_ui_run_by_key(run_key: str, db: Session = Depends(get_db)):
    run = db.scalar(
        select(UiExecutionRun)
        .options(selectinload(UiExecutionRun.case_records))
        .where(UiExecutionRun.run_key == run_key)
    )
    if not run:
        raise HTTPException(status_code=404, detail="UI 执行批次不存在")
    return UiExecutionRunDetailOut.model_validate(run)


@router.get("/{run_id}", response_model=UiExecutionRunDetailOut)
def get_ui_run(run_id: str, db: Session = Depends(get_db)):
    run = db.scalar(
        select(UiExecutionRun)
        .options(selectinload(UiExecutionRun.case_records))
        .where(UiExecutionRun.id == run_id)
    )
    if not run:
        raise HTTPException(status_code=404, detail="UI 执行批次不存在")
    return UiExecutionRunDetailOut.model_validate(run)
