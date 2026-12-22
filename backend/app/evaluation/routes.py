"""FastAPI router for QualityHub automated agent evaluation endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.evaluation.connectors import get_connector_status
from app.evaluation.models import EvalJob, EvalSnapshot
from app.evaluation.signals import (
    evaluate_quality_signals,
    ingest_quality_signals,
    list_quality_signals,
)
from app.evaluation.storage import (
    annotation_row_to_dict,
    ensure_metric_configs,
    get_dashboard_payload,
    get_metric_members,
    get_object_detail,
    get_perf_stages_payload,
    get_workitem_detail_payload,
    ingest_facts,
    job_row_to_dict,
    list_annotations,
    list_evaluation_objects,
    list_workitems_payload,
    metric_config_to_dict,
    publish_snapshot,
    submit_annotation,
    update_metric_configs,
)
from app.evaluation.types import (
    AnnotationIn,
    EvalJobCreateIn,
    EvaluationIngestIn,
    MetricConfigItemIn,
    QualitySignalIngestIn,
    format_iso_utc,
    parse_iso_utc,
)
from app.evaluation.worker import cancel_eval_job, create_eval_job, execute_job
from app.models import Project

router = APIRouter(prefix="/api/v1", tags=["Automation Evaluation"])


def _require_project(
    db: Session, project_id: str | None = None, project_key: str | None = None
) -> Project:
    proj = None
    if project_id:
        proj = db.get(Project, project_id)
    elif project_key:
        proj = db.scalar(select(Project).where(Project.project_key == project_key))
    if proj is None:
        raise HTTPException(status_code=404, detail="项目不存在，请先选择有效的项目空间")
    return proj


def _resolve_operator_context(request: Request, fallback_operator: str) -> tuple[str, str]:
    """
    Single extension point for future enterprise SSO/RBAC identity integration.
    Uses trusted reverse-proxy identity header if present, otherwise marks operator as SELF_REPORTED.
    """
    trusted = (request.headers.get("x-auth-user") or "").strip()
    if trusted:
        return trusted, "TRUSTED_IDENTITY"
    return (fallback_operator or "匿名审核人").strip(), "SELF_REPORTED"


class MetricConfigListIn(BaseModel):
    items: list[MetricConfigItemIn] = Field(default_factory=list)


@router.post("/ingest/evaluations")
def ingest_evaluation_facts(
    payload: EvaluationIngestIn,
    db: Session = Depends(get_db),
):
    """
    批量提交版本化业务评测明细与事实（幂等写入、冲突隔离、版本追溯）。
    若附带外部预计算指标 external_metrics，后端将按官方规则复算并核对差异，仅发布后端复算快照。
    """
    proj = _require_project(db, project_id=payload.project_id, project_key=payload.project_key)
    ingest_res = ingest_facts(db, proj.id, payload.facts)

    snapshot_id = None
    metric_verification: list[dict[str, Any]] = []
    if payload.recompute:
        cutoff_dt = parse_iso_utc(payload.cutoff) if payload.cutoff else None
        snap = publish_snapshot(db, proj.id, cutoff_at=cutoff_dt)
        snapshot_id = snap.id

        if payload.external_metrics:
            dash = get_dashboard_payload(db, proj.id, snapshot_id=snap.id)
            by_code = {m["code"]: m for m in dash["metrics"]}
            for code, ext_val in payload.external_metrics.items():
                backend_m = by_code.get(code)
                backend_val = backend_m["value"] if backend_m else None
                matched = (
                    backend_val == ext_val
                    or (
                        isinstance(backend_val, (int, float))
                        and isinstance(ext_val, (int, float))
                        and abs(float(backend_val) - float(ext_val)) < 0.02
                    )
                )
                metric_verification.append(
                    {
                        "code": code,
                        "external_value": ext_val,
                        "backend_value": backend_val,
                        "matched": matched,
                    }
                )

    return {
        "project_id": proj.id,
        **ingest_res,
        "snapshot_id": snapshot_id,
        "metric_verification": metric_verification,
    }


@router.get("/evaluations/connectors/status")
def get_evaluation_connectors_status():
    return get_connector_status()


@router.get("/evaluations/dashboard")
def get_evaluation_dashboard(
    project_id: str = Query(...),
    product_id: str | None = None,
    module: str | None = None,
    iteration: str | None = None,
    requirement_id: str | None = None,
    workitem_id: str | None = None,
    batch_id: str | None = None,
    agent: str | None = None,
    model: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    window: str = "7d",
    env: str | None = None,
    snapshot_id: str | None = None,
    filter_id: str | None = None,
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    filters = {
        "product_id": product_id,
        "module": module,
        "iteration": iteration,
        "requirement_id": requirement_id,
        "workitem_id": workitem_id,
        "batch_id": batch_id,
        "agent": agent,
        "model": model,
        "from_date": from_date,
        "to_date": to_date,
    }
    payload = get_dashboard_payload(
        db,
        proj.id,
        filters,
        snapshot_id=snapshot_id,
        filter_id=filter_id,
        window=window,
        env=env,
    )
    payload["connectors"] = get_connector_status()
    return payload


@router.get("/evaluations/perf/stages")
def get_evaluation_perf_stages(
    project_id: str = Query(...),
    window: str = "7d",
    agent: str | None = None,
    env: str | None = None,
    snapshot_id: str | None = None,
    db: Session = Depends(get_db),
):
    """通用动态执行环节耗时拆解接口（公司按需通过 stage_timing 信号自定义 stage_key）。"""
    proj = _require_project(db, project_id=project_id)
    return get_perf_stages_payload(
        db,
        proj.id,
        window=window,
        agent=agent,
        env=env,
        snapshot_id=snapshot_id,
    )


@router.get("/evaluations/workitems")
def list_evaluation_workitems(
    project_id: str = Query(...),
    snapshot_id: str | None = None,
    window: str | None = None,
    task_type: str | None = None,
    status: str | None = None,
    cause: str | None = None,
    agent: str | None = None,
    model: str | None = None,
    stage: str | None = None,
    product_id: str | None = None,
    env: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 50,
    db: Session = Depends(get_db),
):
    """过程明细：铺平的 AgentOps / AutoWonder 工单列表（不含飞书缺陷明细）。"""
    proj = _require_project(db, project_id=project_id)
    return list_workitems_payload(
        db,
        proj.id,
        snapshot_id=snapshot_id,
        window=window,
        task_type=task_type,
        status=status,
        cause=cause,
        agent=agent,
        model=model,
        stage=stage,
        product_id=product_id,
        env=env,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )


@router.get("/evaluations/workitems/{workitem_id:path}")
def get_evaluation_workitem_detail(
    workitem_id: str,
    project_id: str = Query(...),
    snapshot_id: str | None = None,
    db: Session = Depends(get_db),
):
    """工单详情抽屉：评估器输出结论 + 对话变更 + 执行环节耗时瀑布 + AgentOps 活动轨迹 + 质量表记录。"""
    proj = _require_project(db, project_id=project_id)
    return get_workitem_detail_payload(
        db,
        proj.id,
        workitem_id,
        snapshot_id=snapshot_id,
    )


@router.post("/evaluations/signals/ingest")
def post_quality_signals_ingest(
    payload: QualitySignalIngestIn,
    request: Request,
    project_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """
    统一通用质量信号上报与 Review 打标写入接口（写入质量表 tp_eval_quality_signal）：
      - metric_supplement : 缺少/外部补充指标上报（飞书标签聚合统计、手工用例采纳、产品/需求台账等）
      - stage_timing      : 公司自定义执行环节耗时上报
      - workitem_dialogue : 工单用户对话中修改的 Case / 数据变更上报并自动评估
      - platform_review   : 平台 Review 打标写入质量表并自动重算（eval_mode='code'）或交由评估 Agent（eval_mode='agent'）
    """
    eff_pid = payload.project_id or project_id
    proj = _require_project(db, project_id=eff_pid, project_key=payload.project_key)
    default_op = payload.signals[0].operator if payload.signals else "system"
    operator, op_source = _resolve_operator_context(request, default_op)
    return ingest_quality_signals(
        db,
        proj.id,
        payload.signals,
        eval_mode=payload.eval_mode,
        auto_evaluate=payload.auto_evaluate,
        operator_source=op_source,
        default_operator=operator,
        inline_worker=settings.eval_inline_worker,
    )


@router.get("/evaluations/signals")
def get_quality_signals(
    project_id: str = Query(...),
    signal_type: str | None = None,
    status: str | None = None,
    workitem_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
):
    """查询质量表记录（供审计追溯或外部评估 Agent 拉取待评估信号）。"""
    proj = _require_project(db, project_id=project_id)
    return list_quality_signals(
        db,
        proj.id,
        signal_type=signal_type,
        status=status,
        workitem_id=workitem_id,
        page=page,
        page_size=page_size,
    )


class SignalEvaluateIn(BaseModel):
    signal_ids: list[str] | None = None
    eval_mode: str = "code"


@router.post("/evaluations/signals/evaluate")
def post_evaluate_quality_signals(
    payload: SignalEvaluateIn,
    project_id: str = Query(...),
    db: Session = Depends(get_db),
):
    """手动或由评估 Agent 触发对质量表待评估记录的统一评估计算并发布新快照。"""
    proj = _require_project(db, project_id=project_id)
    return evaluate_quality_signals(
        db,
        proj.id,
        signal_ids=payload.signal_ids,
        eval_mode=payload.eval_mode,
    )


@router.get("/evaluations/definitions")
def get_evaluation_definitions(
    project_id: str = Query(...),
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    configs = ensure_metric_configs(db, proj.id)
    return {"items": [metric_config_to_dict(c) for c in configs]}


@router.put("/evaluations/definitions")
def put_evaluation_definitions(
    payload: MetricConfigListIn,
    project_id: str = Query(...),
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    configs = update_metric_configs(db, proj.id, payload.items)
    return {"items": [metric_config_to_dict(c) for c in configs]}


@router.get("/evaluations/metrics/{code}/members")
def get_evaluation_metric_members(
    code: str,
    project_id: str = Query(...),
    snapshot_id: str | None = None,
    filter_id: str | None = None,
    bucket: str = "denominator",
    page: int = 1,
    page_size: int = 20,
    keyword: str | None = None,
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    return get_metric_members(
        db,
        proj.id,
        code,
        snapshot_id=snapshot_id,
        filter_id=filter_id,
        bucket=bucket,
        page=page,
        page_size=page_size,
        keyword=keyword,
    )


@router.get("/evaluations/objects")
def list_eval_objects(
    project_id: str = Query(...),
    snapshot_id: str | None = None,
    filter_id: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    cause: str | None = None,
    keyword: str | None = None,
    review: str | None = None,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    return list_evaluation_objects(
        db,
        proj.id,
        snapshot_id=snapshot_id,
        filter_id=filter_id,
        kind=kind,
        status=status,
        cause=cause,
        keyword=keyword,
        review=review,
        page=page,
        page_size=page_size,
    )


@router.get("/evaluations/objects/{kind}/{object_id:path}")
def get_eval_object_detail(
    kind: str,
    object_id: str,
    project_id: str = Query(...),
    snapshot_id: str | None = None,
    filter_id: str | None = None,
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    return get_object_detail(
        db,
        proj.id,
        kind,
        object_id,
        snapshot_id=snapshot_id,
        filter_id=filter_id,
    )


@router.post("/evaluations/annotations")
def post_evaluation_annotation(
    payload: AnnotationIn,
    request: Request,
    project_id: str = Query(...),
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    operator, op_source = _resolve_operator_context(request, payload.operator)
    payload_with_op = payload.model_copy(update={"operator": operator})

    ann, job = submit_annotation(
        db,
        proj.id,
        payload_with_op,
        operator_source=op_source,
    )
    if settings.eval_inline_worker:
        job = execute_job(db, job.id)

    return {
        "annotation": annotation_row_to_dict(ann),
        "job_id": job.id,
        "job": job_row_to_dict(job),
    }


@router.get("/evaluations/annotations")
def get_evaluation_annotations(
    project_id: str = Query(...),
    kind: str | None = None,
    object_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    return list_annotations(
        db,
        proj.id,
        kind=kind,
        object_id=object_id,
        page=page,
        page_size=page_size,
    )


@router.post("/evaluations/jobs")
def post_evaluation_job(
    payload: EvalJobCreateIn,
    project_id: str = Query(...),
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    job = create_eval_job(
        db,
        project_id=proj.id,
        mode=payload.mode,
        trigger="manual",
        workitem_id=payload.workitem_id or "",
        workspace_id=payload.workspace_id or "",
        scene=payload.scene or "",
    )
    if settings.eval_inline_worker:
        job = execute_job(db, job.id)
    return job_row_to_dict(job)


@router.get("/evaluations/jobs")
def list_evaluation_jobs(
    project_id: str = Query(...),
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    q = select(EvalJob).where(EvalJob.project_id == proj.id)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    page = max(1, int(page))
    page_size = max(1, min(200, int(page_size)))
    rows = db.scalars(
        q.order_by(EvalJob.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [job_row_to_dict(r) for r in rows],
        "total": int(total),
        "page": page,
        "page_size": page_size,
    }


@router.get("/evaluations/jobs/{job_id}")
def get_evaluation_job(
    job_id: str,
    project_id: str = Query(...),
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    job = db.scalar(
        select(EvalJob).where(EvalJob.id == job_id, EvalJob.project_id == proj.id)
    )
    if job is None:
        raise HTTPException(status_code=404, detail="评测任务不存在")
    return job_row_to_dict(job)


@router.post("/evaluations/jobs/{job_id}/cancel")
def post_cancel_evaluation_job(
    job_id: str,
    project_id: str = Query(...),
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    job = cancel_eval_job(db, proj.id, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="评测任务不存在")
    return job_row_to_dict(job)


@router.get("/evaluations/snapshots")
def list_evaluation_snapshots(
    project_id: str = Query(...),
    page: int = 1,
    page_size: int = 20,
    db: Session = Depends(get_db),
):
    proj = _require_project(db, project_id=project_id)
    q = select(EvalSnapshot).where(EvalSnapshot.project_id == proj.id)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    page = max(1, int(page))
    page_size = max(1, min(100, int(page_size)))
    rows = db.scalars(
        q.order_by(EvalSnapshot.created_at.desc(), EvalSnapshot.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "created_at": format_iso_utc(r.created_at),
                "cutoff_at": format_iso_utc(r.cutoff_at),
                "rule_version": r.rule_version,
                "input_version": r.input_version,
                "job_id": r.job_id,
                "filter_id": r.unfiltered_filter_id,
            }
            for r in rows
        ],
        "total": int(total),
        "page": page,
        "page_size": page_size,
    }
