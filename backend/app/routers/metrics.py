from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import MetricDefinition, TelemetryEvent
from app.schemas import (
    DashboardOverviewOut,
    MetricDefinitionIn,
    MetricDefinitionOut,
    TelemetryEventOut,
)
from app.services.metric_engine import (
    compute_dashboard_overview,
    recompute_project_metrics,
)

router = APIRouter(prefix="/api/v1", tags=["Metrics & Telemetry"])


@router.get("/dashboard/overview", response_model=DashboardOverviewOut)
def get_dashboard_overview(
    project_id: str | None = None,
    version_id: str | None = None,
    db: Session = Depends(get_db),
):
    return compute_dashboard_overview(db, project_id=project_id, version_id=version_id)


@router.get("/metrics/definitions", response_model=list[MetricDefinitionOut])
def list_metric_definitions(db: Session = Depends(get_db)):
    return db.scalars(
        select(MetricDefinition).order_by(MetricDefinition.category.asc())
    ).all()


@router.post("/metrics/definitions", response_model=MetricDefinitionOut)
def upsert_metric_definition(
    payload: MetricDefinitionIn, db: Session = Depends(get_db)
):
    existing = db.get(MetricDefinition, payload.metric_code)
    if existing:
        for k, v in payload.model_dump().items():
            setattr(existing, k, v)
        db.commit()
        db.refresh(existing)
        return existing
    item = MetricDefinition(**payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.delete("/metrics/definitions/{metric_code}")
def delete_metric_definition(metric_code: str, db: Session = Depends(get_db)):
    item = db.get(MetricDefinition, metric_code)
    if not item:
        raise HTTPException(status_code=404, detail="指标口径不存在")
    db.delete(item)
    db.commit()
    return {"deleted": metric_code}


@router.post("/metrics/recompute/{project_id}")
def trigger_recompute(project_id: str, db: Session = Depends(get_db)):
    updated = recompute_project_metrics(db, project_id)
    return {"project_id": project_id, "updated_metrics": updated}


@router.get("/telemetry/events", response_model=list[TelemetryEventOut])
def list_telemetry_events(
    project_id: str | None = None,
    source: str | None = None,
    event_name: str | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    q = select(TelemetryEvent)
    if project_id:
        q = q.where(TelemetryEvent.project_id == project_id)
    if source:
        q = q.where(TelemetryEvent.source == source)
    if event_name:
        q = q.where(TelemetryEvent.event_name.contains(event_name))
    return db.scalars(
        q.order_by(TelemetryEvent.occurred_at.desc()).limit(min(limit, 500))
    ).all()
