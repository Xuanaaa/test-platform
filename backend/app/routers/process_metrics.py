from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ProcessRecord, Project, ProjectEnvVar, UiAutoRepo
from app.services.cost_perf_engine import compute_cost_perf_usage

router = APIRouter(prefix="/api/v1", tags=["Project Config & UI Quality Metrics"])


# ---------- Project Env Vars ----------
class EnvVarIn(BaseModel):
    env_name: str = Field(default="staging", max_length=32)
    var_key: str = Field(..., min_length=1, max_length=128)
    var_value: str = ""
    is_secret: bool = False
    description: str = ""


class EnvVarOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    env_name: str
    var_key: str
    var_value: str
    is_secret: bool
    description: str
    updated_at: datetime


@router.get("/projects/{project_id}/env-vars", response_model=list[EnvVarOut])
def list_project_env_vars(
    project_id: str, env_name: str | None = None, db: Session = Depends(get_db)
):
    q = select(ProjectEnvVar).where(ProjectEnvVar.project_id == project_id)
    if env_name:
        q = q.where(ProjectEnvVar.env_name == env_name)
    return db.scalars(
        q.order_by(ProjectEnvVar.env_name.asc(), ProjectEnvVar.var_key.asc())
    ).all()


@router.post("/projects/{project_id}/env-vars", response_model=EnvVarOut)
def create_project_env_var(
    project_id: str, payload: EnvVarIn, db: Session = Depends(get_db)
):
    if not db.get(Project, project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    existing = db.scalar(
        select(ProjectEnvVar).where(
            ProjectEnvVar.project_id == project_id,
            ProjectEnvVar.env_name == payload.env_name,
            ProjectEnvVar.var_key == payload.var_key,
        )
    )
    if existing:
        existing.var_value = payload.var_value
        existing.is_secret = payload.is_secret
        existing.description = payload.description
        db.commit()
        db.refresh(existing)
        return existing
    item = ProjectEnvVar(project_id=project_id, **payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.delete("/projects/{project_id}/env-vars/{var_id}")
def delete_project_env_var(
    project_id: str, var_id: str, db: Session = Depends(get_db)
):
    item = db.scalar(
        select(ProjectEnvVar).where(
            ProjectEnvVar.id == var_id, ProjectEnvVar.project_id == project_id
        )
    )
    if not item:
        raise HTTPException(status_code=404, detail="环境变量不存在")
    db.delete(item)
    db.commit()
    return {"deleted": var_id}


@router.delete("/ui-repos/{repo_id}")
def delete_ui_repo(repo_id: str, db: Session = Depends(get_db)):
    repo = db.get(UiAutoRepo, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="自动化仓库不存在")
    db.delete(repo)
    db.commit()
    return {"deleted": repo_id}


# ---------- Unified Process Wide Table (UI Automation Focus) ----------
class ProcessRecordInput(BaseModel):
    record_uid: str
    project_key: str
    source_system: str = "AUTOWONDER"  # AUTOWONDER / GITLAB_CI / E2E_SDK / DEFECT_SYNC
    actor_type: str = "DIGITAL_HUMAN"
    actor_name: str
    stage: str  # UI_GEN / UI_ALERT / DEFECT_RECALL
    action_type: str
    domain_module: str = "default"
    status: str = "SUCCESS"
    summary: str = ""
    duration_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    output_count: int = 0
    passed_count: int = 0
    failed_count: int = 0
    adopted_count: int = 0
    trace_id: str = ""
    external_ref_id: str = ""
    extra_dims: dict[str, Any] = {}
    extra_metrics: dict[str, Any] = {}
    raw_payload: dict[str, Any] = {}
    occurred_at: datetime | None = None


class ProcessRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    record_uid: str
    project_id: str
    source_system: str
    actor_type: str
    actor_name: str
    stage: str
    action_type: str
    domain_module: str
    status: str
    summary: str
    duration_ms: int
    input_tokens: int
    output_tokens: int
    output_count: int
    passed_count: int
    failed_count: int
    adopted_count: int
    trace_id: str
    external_ref_id: str
    extra_dims: dict[str, Any]
    extra_metrics: dict[str, Any]
    raw_payload: dict[str, Any]
    occurred_at: datetime
    occurred_date: str


class RecordLabelUpdate(BaseModel):
    """Lightweight 1-click review/triage update on process records."""
    adoption_stage: str | None = None  # FIRST_PASS / SECOND_PASS / NEEDS_REVISION / REJECTED
    alert_verdict: str | None = None   # VALID_ISSUE / FALSE_ALARM / PENDING
    note: str | None = None


@router.post("/ingest/process-records")
def ingest_process_records(
    payload: ProcessRecordInput | list[ProcessRecordInput],
    db: Session = Depends(get_db),
):
    """统一过程宽表上报接口（幂等去重，承载 UI 自动化生成/评审/告警归因/缺陷召回全过程数据）。"""
    items = payload if isinstance(payload, list) else [payload]
    inserted = 0
    skipped = 0

    for item in items:
        if db.scalar(
            select(ProcessRecord.id).where(ProcessRecord.record_uid == item.record_uid)
        ):
            skipped += 1
            continue
        proj = db.scalar(select(Project).where(Project.project_key == item.project_key))
        if not proj:
            raise HTTPException(status_code=404, detail=f"未找到项目 project_key={item.project_key}")
        dt = item.occurred_at or datetime.utcnow()
        data = item.model_dump(exclude={"project_key", "occurred_at"})
        db.add(
            ProcessRecord(
                project_id=proj.id,
                occurred_at=dt,
                occurred_date=dt.date().isoformat(),
                **data,
            )
        )
        inserted += 1

    db.commit()
    return {"inserted": inserted, "skipped_duplicate": skipped}


@router.patch("/process-records/{record_id}/label", response_model=ProcessRecordOut)
def update_process_record_label(
    record_id: str, payload: RecordLabelUpdate, db: Session = Depends(get_db)
):
    """1-Click 人工标注接口：用于采纳状态确认（一次/二次/需修改）或告警真伪确认（有效问题/误报）。"""
    rec = db.get(ProcessRecord, record_id)
    if not rec:
        raise HTTPException(status_code=404, detail="过程记录不存在")

    dims = dict(rec.extra_dims or {})
    if payload.adoption_stage:
        dims["adoption_stage"] = payload.adoption_stage
        if payload.adoption_stage in ("FIRST_PASS", "SECOND_PASS"):
            rec.adopted_count = max(1, rec.output_count or 1)
            rec.status = "SUCCESS"
        elif payload.adoption_stage == "NEEDS_REVISION":
            dims["revision_count"] = int(dims.get("revision_count", 0)) + 1
            rec.adopted_count = 0
    if payload.alert_verdict:
        dims["alert_verdict"] = payload.alert_verdict
    if payload.note is not None:
        dims["triage_note"] = payload.note

    rec.extra_dims = dims
    db.commit()
    db.refresh(rec)
    return ProcessRecordOut.model_validate(rec)


@router.get("/process-records")
def list_process_records(
    project_id: str | None = None,
    stage: str | None = None,
    domain_module: str | None = None,
    adoption_stage: str | None = None,
    accurate: str | None = None,
    alert_verdict: str | None = None,
    found_by: str | None = None,
    occurred_date: str | None = None,
    keyword: str | None = None,
    limit: int = 200,
    db: Session = Depends(get_db),
):
    base_q = select(ProcessRecord).where(
        ProcessRecord.stage.in_(["UI_GEN", "UI_ALERT", "DEFECT_RECALL"])
    )
    if project_id:
        base_q = base_q.where(ProcessRecord.project_id == project_id)

    all_scope = db.scalars(base_q.order_by(ProcessRecord.occurred_at.desc())).all()
    facets = {
        "domains": sorted({r.domain_module for r in all_scope}),
        "dates": sorted({r.occurred_date for r in all_scope}, reverse=True),
    }

    filtered = []
    for r in all_scope:
        dims = r.extra_dims or {}
        if stage and r.stage != stage:
            continue
        if domain_module and r.domain_module != domain_module:
            continue
        if occurred_date and r.occurred_date != occurred_date:
            continue
        if adoption_stage and dims.get("adoption_stage") != adoption_stage:
            continue
        if accurate == "true" and not dims.get("gen_accurate", False):
            continue
        if accurate == "false" and dims.get("gen_accurate", False):
            continue
        if alert_verdict and dims.get("alert_verdict") != alert_verdict:
            continue
        if found_by and dims.get("found_by") != found_by:
            continue
        if keyword:
            kw = keyword.strip().lower()
            if (
                kw not in r.summary.lower()
                and kw not in r.domain_module.lower()
                and kw not in r.record_uid.lower()
                and kw not in str(dims.get("case_name", "")).lower()
            ):
                continue
        filtered.append(r)

    rows = filtered[: min(limit, 500)]
    return {
        "total": len(filtered),
        "items": [ProcessRecordOut.model_validate(r) for r in rows],
        "facets": facets,
    }


def _pct(num: int, den: int) -> float:
    return round(num / den * 100, 1) if den > 0 else 0.0


@router.get("/dashboard/cost-perf-usage")
def get_cost_perf_usage_metrics(
    project_id: str | None = None,
    days: int = 7,
    db: Session = Depends(get_db),
):
    """成本（Token / 预估费用）、性能（用例与模型 P50/P95 耗时）与调用量（执行次数 / LLM / ReAct 工具 / SLS）大盘接口。"""
    return compute_cost_perf_usage(db, project_id=project_id, days=days)


@router.get("/process-dashboard")
def get_ui_quality_dashboard(
    project_id: str | None = None,
    days: int = 7,
    db: Session = Depends(get_db),
):
    """
    后端固化公式计算 UI 自动化 6 大核心质量指标：
    1) 生成阶段：一次采纳率、二次采纳率、自动化覆盖率、生成准确率
    2) 执行阶段：告警准确率、过程问题召回率（+ 漏测可自动化比例辅助参考）
    """
    q = select(ProcessRecord).where(
        ProcessRecord.stage.in_(["UI_GEN", "UI_ALERT", "DEFECT_RECALL"])
    )
    if project_id:
        q = q.where(ProcessRecord.project_id == project_id)
    records = db.scalars(q).all()

    gen_recs = [r for r in records if r.stage == "UI_GEN"]
    alert_recs = [r for r in records if r.stage == "UI_ALERT"]
    defect_recs = [r for r in records if r.stage == "DEFECT_RECALL"]

    # --- 阶段 03：自动化用例生成 ---
    gen_total = len(gen_recs)
    first_adopt = sum(1 for r in gen_recs if (r.extra_dims or {}).get("adoption_stage") == "FIRST_PASS")
    second_adopt = sum(1 for r in gen_recs if (r.extra_dims or {}).get("adoption_stage") == "SECOND_PASS")
    needs_rev = sum(1 for r in gen_recs if (r.extra_dims or {}).get("adoption_stage") == "NEEDS_REVISION")
    rejected = sum(1 for r in gen_recs if (r.extra_dims or {}).get("adoption_stage") == "REJECTED")
    accurate_cnt = sum(1 for r in gen_recs if bool((r.extra_dims or {}).get("gen_accurate")))

    # Coverage: aggregate unique manual case targets per domain or record metrics
    covered_manual = sum(int((r.extra_metrics or {}).get("covered_manual_cases", 0)) for r in gen_recs)
    target_manual = sum(int((r.extra_metrics or {}).get("target_manual_cases", 0)) for r in gen_recs)

    # --- 阶段 04：自动化用例执行 ---
    alert_total = len(alert_recs)
    valid_alerts = sum(1 for r in alert_recs if (r.extra_dims or {}).get("alert_verdict") == "VALID_ISSUE")
    false_alarms = sum(1 for r in alert_recs if (r.extra_dims or {}).get("alert_verdict") == "FALSE_ALARM")
    pending_alerts = alert_total - valid_alerts - false_alarms

    # Defect Recall
    total_defects = len(defect_recs)
    auto_found = sum(1 for r in defect_recs if (r.extra_dims or {}).get("found_by") == "AUTO")
    non_auto_found = total_defects - auto_found
    missed_auto_catchable = sum(
        1
        for r in defect_recs
        if (r.extra_dims or {}).get("found_by") != "AUTO"
        and bool((r.extra_dims or {}).get("could_auto_catch"))
    )

    # Domain breakdown table (all 6 core rates by business domain)
    domains = sorted({r.domain_module for r in records})
    domain_stats = []
    for dom in domains:
        dg = [r for r in gen_recs if r.domain_module == dom]
        da = [r for r in alert_recs if r.domain_module == dom]
        dd = [r for r in defect_recs if r.domain_module == dom]

        dg_total = len(dg)
        dg_first = sum(1 for r in dg if (r.extra_dims or {}).get("adoption_stage") == "FIRST_PASS")
        dg_second = sum(1 for r in dg if (r.extra_dims or {}).get("adoption_stage") == "SECOND_PASS")
        dg_acc = sum(1 for r in dg if bool((r.extra_dims or {}).get("gen_accurate")))
        dg_cov = sum(int((r.extra_metrics or {}).get("covered_manual_cases", 0)) for r in dg)
        dg_tgt = sum(int((r.extra_metrics or {}).get("target_manual_cases", 0)) for r in dg)

        da_total = len(da)
        da_valid = sum(1 for r in da if (r.extra_dims or {}).get("alert_verdict") == "VALID_ISSUE")

        dd_total = len(dd)
        dd_auto = sum(1 for r in dd if (r.extra_dims or {}).get("found_by") == "AUTO")

        domain_stats.append(
            {
                "domain_module": dom,
                "gen_total": dg_total,
                "first_adopt_rate": _pct(dg_first, dg_total),
                "second_adopt_rate": _pct(dg_second, dg_total),
                "coverage_rate": _pct(dg_cov, dg_tgt),
                "accuracy_rate": _pct(dg_acc, dg_total),
                "alert_total": da_total,
                "alert_accuracy_rate": _pct(da_valid, da_total),
                "defect_total": dd_total,
                "recall_rate": _pct(dd_auto, dd_total),
            }
        )

    # 7-day trend for first-pass adoption rate & alert accuracy rate
    today = datetime.utcnow().date()
    trend_days = [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    trend = []
    for d in trend_days:
        dg = [r for r in gen_recs if r.occurred_date == d]
        da = [r for r in alert_recs if r.occurred_date == d]
        dg_first = sum(1 for r in dg if (r.extra_dims or {}).get("adoption_stage") == "FIRST_PASS")
        da_valid = sum(1 for r in da if (r.extra_dims or {}).get("alert_verdict") == "VALID_ISSUE")
        trend.append(
            {
                "date": d[5:],
                "full_date": d,
                "gen_count": len(dg),
                "first_adopt_rate": _pct(dg_first, len(dg)),
                "alert_count": len(da),
                "alert_accuracy_rate": _pct(da_valid, len(da)),
            }
        )

    return {
        "generation": {
            "total_generated": gen_total,
            "first_adopt_count": first_adopt,
            "first_adopt_rate": _pct(first_adopt, gen_total),
            "second_adopt_count": second_adopt,
            "second_adopt_rate": _pct(second_adopt, gen_total),
            "total_adopt_rate": _pct(first_adopt + second_adopt, gen_total),
            "needs_revision_count": needs_rev,
            "rejected_count": rejected,
            "covered_manual_cases": covered_manual,
            "target_manual_cases": target_manual,
            "coverage_rate": _pct(covered_manual, target_manual),
            "accurate_count": accurate_cnt,
            "accuracy_rate": _pct(accurate_cnt, gen_total),
        },
        "execution": {
            "alert_total": alert_total,
            "valid_alert_count": valid_alerts,
            "false_alarm_count": false_alarms,
            "pending_alert_count": pending_alerts,
            "alert_accuracy_rate": _pct(valid_alerts, alert_total),
            "total_defects": total_defects,
            "auto_found_defects": auto_found,
            "non_auto_found_defects": non_auto_found,
            "recall_rate": _pct(auto_found, total_defects),
            "missed_auto_catchable": missed_auto_catchable,
            "missed_auto_ratio": _pct(missed_auto_catchable, non_auto_found),
        },
        "domain_stats": domain_stats,
        "daily_trend": trend,
        "operations": compute_cost_perf_usage(db, project_id=project_id, days=days),
    }
