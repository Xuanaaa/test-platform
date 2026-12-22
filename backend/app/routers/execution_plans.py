import asyncio
import hashlib
import json
import shutil
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.database import SessionLocal, get_db
from app.models import (
    DeliveryArtifact,
    Project,
    UiAutoRepo,
    UiCaseExecRecord,
    UiExecutionPlan,
    UiExecutionPlanCase,
    UiExecutionRun,
    Version,
)
from app.schemas import (
    UiExecutionPlanCaseOut,
    UiExecutionPlanDetailOut,
    UiExecutionPlanOut,
    UiExecutionRunOut,
)
from app.services.execution_plan_service import (
    attach_run_and_rollup_plan,
    build_plan_analysis,
    classify_block_category,
    normalize_case_status,
    recompute_plan_metrics,
    update_plan_case_live,
    upsert_execution_plan,
)

router = APIRouter(tags=["Live Execution Plans"])


def _short_hash(text: str, length: int = 20) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:length]


def build_smart_plan_name(
    *,
    explicit_name: str = "",
    repo_key: str = "",
    branch: str = "main",
    trigger_type: str = "CI",
    modules: list[str] | None = None,
    tags: list[str] | None = None,
) -> str:
    """Generate a clear, non-generic execution plan name from real scope."""
    if explicit_name and explicit_name.strip() and "自动化测试报告" not in explicit_name:
        return explicit_name.strip()
    trigger_map = {"CI": "CI", "MANUAL": "手动", "SCHEDULE": "定时", "API": "API", "AGENT": "Agent"}
    trig = trigger_map.get((trigger_type or "CI").upper(), trigger_type or "CI")
    repo = repo_key or "e2e"
    mods = sorted({m for m in (modules or []) if m and m != "default"})
    if tags:
        scope = f"@{','.join(tags[:2])} 专项"
    elif len(mods) == 1:
        scope = f"{mods[0]} 域回归"
    elif 2 <= len(mods) <= 3:
        scope = f"{' / '.join(mods)} 回归"
    elif len(mods) > 3:
        scope = f"全域 {len(mods)} 模块回归"
    else:
        scope = "全量回归"
    ts = datetime.now().strftime("%m-%d %H:%M")
    return f"[{trig} · {branch}] {repo} · {scope} ({ts})"


class PlannedCaseInput(BaseModel):
    test_id: str | None = None
    case_key: str = ""
    case_code: str = ""
    source_case_ref: str = ""
    name: str
    full_name: str = ""
    module: str = "default"
    module_name: str = ""
    owner: str = "qa-team"
    owner_name: str = ""
    suite: str = ""
    suite_title: str = ""
    engine: str = "playwright"
    engine_type: str = ""
    priority: str = "P1"
    tags: list[str] = []
    initial_status: str = "NOT_RUN"
    block_category: str = ""
    diagnosis_phenomenon: str = ""
    diagnosis_summary: str = ""


class ExecutionPlanCreateRequest(BaseModel):
    project_key: str
    version_name: str | None = None
    repo_key: str = ""
    plan_key: str
    name: str = ""
    description: str = ""
    source_type: str = "MANUAL_CASES"  # MANUAL_CASES / REQUIREMENT / CATALOG / AGENT_GEN
    source_ref: str = ""
    branch: str = "main"
    env_name: str = "staging"
    created_by: str = "automation-repo"
    tags: list[str] = []
    extra_meta: dict[str, Any] = {}
    replace_scope: bool = False
    planned_cases: list[PlannedCaseInput] = []


class PlanCaseDirectStatusItem(BaseModel):
    case_key: str = ""
    case_code: str = ""
    name: str = ""
    status: str  # NOT_RUN / PASSED / FAILED / BLOCKED / SKIPPED
    block_category: str = ""  # DATA_BLOCKED / BUSINESS_ISSUE / SCRIPT_ISSUE / OTHER_FAILED
    failure_category: str = ""
    diagnosis_phenomenon: str = ""
    diagnosis_summary: str = ""
    diagnosis_impact: str = ""
    diagnosis_suggestion: str = ""
    error_message: str = ""


class PlanStartRequest(BaseModel):
    project_key: str
    repo_key: str = ""
    run_key: str
    plan_name: str = ""
    pipeline_id: str = ""
    branch: str = "main"
    plan_key: str = "default"
    run_scope: str = "FULL"  # FULL / PARTIAL / DEBUG / RETRY
    source_ref: str = ""
    trigger_type: str = "CI"
    env_name: str = "staging"
    runner_node: str = ""
    tags: list[str] = []
    planned_cases: list[PlannedCaseInput] = []


class CaseStatusUpdateRequest(BaseModel):
    test_id: str | None = None
    name: str
    status: str  # running | passed | failed | broken | skipped
    duration_ms: int = 0
    worker_id: str = ""
    failure_message: str = ""
    changed_count: int = 0
    failed_steps_count: int = 0
    steps_count: int = 0
    data_file: str = ""
    replay_data: dict[str, Any] | None = None


class PlanFinishRequest(BaseModel):
    status: str | None = None  # PASSED | FAILED | CANCELED
    duration_ms: int = 0


def _read_json(path: Path, default: Any) -> Any:
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default
    return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _rebuild_live_summary(
    run_key: str,
    plan_name: str,
    index_map: dict[str, Any],
    run_status: str,
    started_ms: int,
    duration_ms: int = 0,
) -> dict[str, Any]:
    entries = list(index_map.values())
    stat = {
        "failed": 0,
        "broken": 0,
        "skipped": 0,
        "passed": 0,
        "running": 0,
        "pending": 0,
        "unknown": 0,
        "total": len(entries),
    }
    by_engine: dict[str, dict[str, int]] = {}
    by_module: dict[str, dict[str, int]] = {}
    running_cases: list[dict[str, Any]] = []
    durs: list[int] = []

    for e in entries:
        st = str(e.get("status", "pending")).lower()
        stat[st] = stat.get(st, 0) + 1
        eng = e.get("engine") or "playwright"
        mod = e.get("module") or "default"
        by_engine.setdefault(eng, {"total": 0, "passed": 0, "failed": 0, "running": 0, "pending": 0})
        by_module.setdefault(mod, {"total": 0, "passed": 0, "failed": 0, "running": 0, "pending": 0})
        by_engine[eng]["total"] += 1
        by_module[mod]["total"] += 1
        if st == "passed":
            by_engine[eng]["passed"] += 1
            by_module[mod]["passed"] += 1
        elif st in ("failed", "broken"):
            by_engine[eng]["failed"] += 1
            by_module[mod]["failed"] += 1
        elif st == "running":
            by_engine[eng]["running"] += 1
            by_module[mod]["running"] += 1
            running_cases.append(
                {
                    "testId": e.get("testId"),
                    "name": e.get("name"),
                    "module": mod,
                    "engine": eng,
                    "workerId": e.get("workerId", ""),
                }
            )
        elif st == "pending":
            by_engine[eng]["pending"] += 1
            by_module[mod]["pending"] += 1
        if e.get("durationMs"):
            durs.append(int(e["durationMs"]))

    completed = stat["passed"] + stat["failed"] + stat["broken"] + stat["skipped"]
    total = stat["total"]
    pass_rate = round(stat["passed"] / completed * 100, 2) if completed else 0.0
    progress_rate = round(completed / total * 100, 1) if total else 0.0
    now_ms = int(time.time() * 1000)

    return {
        "reportName": plan_name,
        "runKey": run_key,
        "runStatus": run_status.lower(),  # running | passed | failed
        "generatedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "statistic": stat,
        "completedCount": completed,
        "progressRate": progress_rate,
        "runningCases": running_cases,
        "time": {
            "start": started_ms,
            "stop": now_ms,
            "duration": duration_ms or max(0, now_ms - started_ms),
            "minDuration": min(durs) if durs else 0,
            "maxDuration": max(durs) if durs else 0,
            "sumDuration": sum(durs),
        },
        "passRate": pass_rate,
        "byEngine": by_engine,
        "byModule": by_module,
    }


@router.post("/api/v1/ingest/execution-plans", response_model=UiExecutionPlanOut)
def ingest_execution_plan(payload: ExecutionPlanCreateRequest, db: Session = Depends(get_db)):
    """自动化项目/Agent 创建或更新执行计划及其全量预期用例清单（保留已有用例的最新执行进展）。"""
    proj = db.scalar(select(Project).where(Project.project_key == payload.project_key))
    if not proj:
        raise HTTPException(status_code=404, detail=f"未找到项目 project_key={payload.project_key}")

    ver = None
    if payload.version_name:
        ver = db.scalar(
            select(Version).where(Version.project_id == proj.id, Version.name == payload.version_name)
        )
        if not ver:
            ver = Version(project_id=proj.id, name=payload.version_name, enabled=True)
            db.add(ver)
            db.flush()

    repo = None
    if payload.repo_key:
        repo = db.scalar(select(UiAutoRepo).where(UiAutoRepo.repo_key == payload.repo_key))

    modules = [c.module_name or c.module for c in payload.planned_cases]
    plan_name = build_smart_plan_name(
        explicit_name=payload.name,
        repo_key=payload.repo_key or payload.project_key,
        branch=payload.branch,
        trigger_type="AGENT" if payload.source_type == "AGENT_GEN" else "MANUAL",
        modules=modules,
        tags=payload.tags,
    )

    plan = upsert_execution_plan(
        db,
        project=proj,
        plan_key=payload.plan_key,
        name=plan_name,
        planned_cases=[c.model_dump() for c in payload.planned_cases],
        version=ver,
        repo=repo,
        description=payload.description,
        source_type=payload.source_type,
        source_ref=payload.source_ref,
        branch=payload.branch,
        env_name=payload.env_name,
        created_by=payload.created_by,
        tags=payload.tags,
        extra_meta=payload.extra_meta,
        replace_scope=payload.replace_scope,
    )
    db.commit()
    db.refresh(plan)
    return UiExecutionPlanOut.model_validate(plan)


@router.post("/api/v1/ingest/execution-plans/{plan_key}/cases/status", response_model=UiExecutionPlanOut)
def batch_update_plan_case_status(
    plan_key: str,
    items: list[PlanCaseDirectStatusItem],
    db: Session = Depends(get_db),
):
    """允许自动化项目或 Agent 直接回写计划内用例的阻塞原因或状态（如前置数据准备失败直接标记为 DATA_BLOCKED）。"""
    plan = db.scalar(
        select(UiExecutionPlan)
        .options(selectinload(UiExecutionPlan.plan_cases))
        .where(UiExecutionPlan.plan_key == plan_key)
    )
    if not plan:
        raise HTTPException(status_code=404, detail=f"执行计划 {plan_key} 不存在")

    cases = list(plan.plan_cases)
    for item in items:
        target = None
        if item.case_key:
            target = next((c for c in cases if c.case_key == item.case_key), None)
        if not target and item.case_code:
            target = next((c for c in cases if c.case_code == item.case_code), None)
        if not target and item.name:
            target = next((c for c in cases if c.name == item.name), None)
        if not target:
            continue
        st = normalize_case_status(item.status)
        target.latest_status = st
        target.block_category = classify_block_category(
            status=st,
            explicit_block_category=item.block_category,
            failure_category=item.failure_category,
            diagnosis_phenomenon=item.diagnosis_phenomenon,
            diagnosis_summary=item.diagnosis_summary,
            error_message=item.error_message,
        )
        if item.failure_category:
            target.failure_category = item.failure_category[:64]
        if item.diagnosis_phenomenon:
            target.diagnosis_phenomenon = item.diagnosis_phenomenon
        if item.diagnosis_summary:
            target.diagnosis_summary = item.diagnosis_summary
        if item.diagnosis_impact:
            target.diagnosis_impact = item.diagnosis_impact
        if item.diagnosis_suggestion:
            target.diagnosis_suggestion = item.diagnosis_suggestion
        if item.error_message:
            target.error_message = item.error_message
        target.updated_at = datetime.utcnow()

    recompute_plan_metrics(db, plan)
    db.commit()
    db.refresh(plan)
    return UiExecutionPlanOut.model_validate(plan)


@router.get("/api/v1/execution-plans", response_model=list[UiExecutionPlanOut])
def list_execution_plans(
    project_id: str | None = None,
    project_key: str | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
):
    """查询执行计划列表（每个计划聚合其下全部预期用例的最后一次执行结果与阻塞归因分布）。"""
    q = select(UiExecutionPlan)
    if project_id:
        q = q.where(UiExecutionPlan.project_id == project_id)
    elif project_key:
        proj = db.scalar(select(Project).where(Project.project_key == project_key))
        if not proj:
            return []
        q = q.where(UiExecutionPlan.project_id == proj.id)
    if status:
        q = q.where(UiExecutionPlan.status == status.upper())
    plans = db.scalars(q.order_by(UiExecutionPlan.updated_at.desc())).all()
    return [UiExecutionPlanOut.model_validate(p) for p in plans]


@router.get("/api/v1/execution-plans/{plan_key}", response_model=UiExecutionPlanDetailOut)
def get_execution_plan_detail(plan_key: str, db: Session = Depends(get_db)):
    """获取执行计划完整详情：计划元数据 + 全量预期用例（按最后一次执行汇总）+ 关联的多次执行记录 + 模块与阻塞分析。"""
    plan = db.scalar(
        select(UiExecutionPlan)
        .options(
            selectinload(UiExecutionPlan.plan_cases),
            selectinload(UiExecutionPlan.runs),
        )
        .where(UiExecutionPlan.plan_key == plan_key)
    )
    if not plan:
        raise HTTPException(status_code=404, detail=f"执行计划 {plan_key} 不存在")
    analysis = build_plan_analysis(plan, list(plan.plan_cases))
    out = UiExecutionPlanOut.model_validate(plan).model_dump()
    return UiExecutionPlanDetailOut(
        **out,
        plan_cases=[UiExecutionPlanCaseOut.model_validate(c) for c in plan.plan_cases],
        runs=[UiExecutionRunOut.model_validate(r) for r in plan.runs],
        analysis=analysis,
    )


@router.get("/api/v1/execution-plans/{plan_key}/analysis")
def get_execution_plan_analysis(plan_key: str, db: Session = Depends(get_db)):
    """面向产品经理与自动化 Agent 的结构化计划进展与阻塞分析摘要接口。"""
    plan = db.scalar(
        select(UiExecutionPlan)
        .options(selectinload(UiExecutionPlan.plan_cases))
        .where(UiExecutionPlan.plan_key == plan_key)
    )
    if not plan:
        raise HTTPException(status_code=404, detail=f"执行计划 {plan_key} 不存在")
    return build_plan_analysis(plan, list(plan.plan_cases))


@router.post("/api/v1/ingest/ui-runs/start")
def start_execution_plan(payload: PlanStartRequest, db: Session = Depends(get_db)):
    """SDK 发起单次执行记录时调用：创建 RUNNING 状态执行记录并挂载至对应执行计划，初始化本次执行范围。"""
    proj = db.scalar(select(Project).where(Project.project_key == payload.project_key))
    if not proj:
        raise HTTPException(status_code=404, detail=f"未找到项目 project_key={payload.project_key}")
    repo = None
    repo_id = None
    if payload.repo_key:
        repo = db.scalar(select(UiAutoRepo).where(UiAutoRepo.repo_key == payload.repo_key))
        if repo:
            repo_id = repo.id

    modules = [c.module_name or c.module for c in payload.planned_cases]
    plan_name = build_smart_plan_name(
        explicit_name=payload.plan_name,
        repo_key=payload.repo_key,
        branch=payload.branch,
        trigger_type=payload.trigger_type,
        modules=modules,
        tags=payload.tags,
    )

    root = settings.storage_path / "reports" / payload.run_key
    (root / "widgets").mkdir(parents=True, exist_ok=True)
    (root / "replay-data").mkdir(parents=True, exist_ok=True)
    (root / "history").mkdir(parents=True, exist_ok=True)

    index_map: dict[str, Any] = {}
    for idx, c in enumerate(payload.planned_cases):
        raw_eng = c.engine_type or c.engine
        eng = "midscene-yaml" if "yaml" in raw_eng.lower() else "playwright"
        mod = c.module_name or c.module or "default"
        suite = c.suite or (
            f"cases/{mod}.yaml" if eng == "midscene-yaml" else f"specs/{mod}.spec.ts"
        )
        full_name = c.full_name or f"{suite} › {c.name}"
        tid = c.test_id or _short_hash(f"{payload.run_key}:{full_name}:{idx}", 32)
        index_map[tid] = {
            "testId": tid,
            "historyId": _short_hash(full_name, 32),
            "fullName": full_name,
            "name": c.name,
            "status": "pending",
            "durationMs": 0,
            "engine": eng,
            "module": mod,
            "owner": c.owner_name or c.owner,
            "suite": suite,
            "suiteTitle": c.suite_title or "",
            "stepsCount": 0,
            "changedCount": 0,
            "failedStepsCount": 0,
        }

    started_ms = int(time.time() * 1000)
    summary = _rebuild_live_summary(
        payload.run_key, plan_name, index_map, "running", started_ms
    )
    _write_json(root / "replay-index.json", index_map)
    _write_json(root / "widgets" / "summary.json", summary)

    existing = db.scalar(select(UiExecutionRun).where(UiExecutionRun.run_key == payload.run_key))
    if existing:
        db.delete(existing)
        db.flush()

    effective_plan_key = (payload.plan_key or "").strip()
    if not effective_plan_key or effective_plan_key == "default":
        effective_plan_key = f"plan-{payload.repo_key or payload.project_key}-{payload.branch.replace('/', '-')}"

    run = UiExecutionRun(
        project_id=proj.id,
        repo_id=repo_id,
        run_key=payload.run_key,
        pipeline_id=payload.pipeline_id,
        branch=payload.branch,
        plan_key=effective_plan_key,
        run_scope=(payload.run_scope or "FULL").upper(),
        trigger_type=payload.trigger_type,
        env_name=payload.env_name,
        runner_node=payload.runner_node or "e2e-sdk-runner",
        status="RUNNING",
        total_count=len(index_map),
        passed_count=0,
        failed_count=0,
        pass_rate=Decimal("0.00"),
        duration_ms=0,
        report_url=f"/reports/{payload.run_key}/index.html",
        summary_json=summary,
        started_at=datetime.utcnow(),
        finished_at=None,
    )
    db.add(run)
    db.flush()

    plan = attach_run_and_rollup_plan(
        db,
        project=proj,
        run=run,
        plan_key=effective_plan_key,
        plan_name=plan_name,
        repo=repo,
        replay_index=index_map,
        source_ref=payload.source_ref,
        is_live_start=True,
    )
    db.commit()
    db.refresh(run)
    return {
        "run_key": run.run_key,
        "plan_key": plan.plan_key,
        "plan_name": plan.name,
        "status": run.status,
        "total_count": run.total_count,
        "plan_route": f"/execution-plans/{plan.plan_key}",
        "report_route": f"/ui-runs/{run.run_key}/report",
    }


@router.post("/api/v1/ingest/ui-runs/{run_key}/case-status")
def update_plan_case_status(
    run_key: str,
    payload: CaseStatusUpdateRequest,
    db: Session = Depends(get_db),
):
    """SDK 在单条用例开始（running）或结束（passed/failed）时实时上报，驱动执行计划进度与即刻可点开的回放抽屉。"""
    run = db.scalar(select(UiExecutionRun).where(UiExecutionRun.run_key == run_key))
    if not run:
        raise HTTPException(status_code=404, detail=f"执行计划 {run_key} 不存在")

    root = settings.storage_path / "reports" / run_key
    index_path = root / "replay-index.json"
    summary_path = root / "widgets" / "summary.json"
    index_map: dict[str, Any] = _read_json(index_path, {})
    prev_summary: dict[str, Any] = _read_json(summary_path, run.summary_json or {})

    # Locate matching entry by test_id or name
    target_key = None
    if payload.test_id and payload.test_id in index_map:
        target_key = payload.test_id
    else:
        for k, v in index_map.items():
            if v.get("name") == payload.name:
                target_key = k
                break
    if not target_key:
        target_key = payload.test_id or _short_hash(f"{run_key}:{payload.name}", 32)
        index_map[target_key] = {
            "testId": target_key,
            "historyId": _short_hash(payload.name, 32),
            "fullName": payload.name,
            "name": payload.name,
            "engine": "playwright",
            "module": "default",
            "owner": "qa-team",
            "suite": "specs/default.spec.ts",
        }

    entry = index_map[target_key]
    st = payload.status.lower()
    entry["status"] = st
    entry["durationMs"] = payload.duration_ms
    if payload.worker_id:
        entry["workerId"] = payload.worker_id
    if payload.failure_message:
        entry["failureMessage"] = payload.failure_message
    if payload.steps_count:
        entry["stepsCount"] = payload.steps_count
    entry["changedCount"] = payload.changed_count
    entry["failedStepsCount"] = payload.failed_steps_count

    # Persist per-case replay JSON immediately so user can click completed case while others still run!
    if payload.replay_data:
        fname = Path(payload.data_file).name if payload.data_file else f"live-{target_key[:20]}.json"
        _write_json(root / "replay-data" / fname, payload.replay_data)
        entry["dataFile"] = fname
        entry["dataUrl"] = f"../replay-data/{fname}"

    plan_name = prev_summary.get("reportName") or f"执行计划 #{run_key}"
    started_ms = int(prev_summary.get("time", {}).get("start") or time.time() * 1000)
    summary = _rebuild_live_summary(run_key, plan_name, index_map, "running", started_ms)
    _write_json(index_path, index_map)
    _write_json(summary_path, summary)

    stat = summary["statistic"]
    run.total_count = stat["total"]
    run.passed_count = stat["passed"]
    run.failed_count = stat["failed"] + stat["broken"]
    run.pass_rate = Decimal(str(summary["passRate"]))
    run.duration_ms = int(summary["time"]["duration"])
    run.summary_json = summary
    update_plan_case_live(
        db,
        run=run,
        case_name=entry["name"],
        suite=str(entry.get("suite") or ""),
        status=st,
        duration_ms=payload.duration_ms,
        failure_message=payload.failure_message,
        data_file=str(entry.get("dataFile") or ""),
        data_url=str(entry.get("dataUrl") or ""),
        replay_data=payload.replay_data,
    )
    db.commit()
    return {"run_key": run_key, "case": entry["name"], "status": st, "progress": summary["progressRate"]}


@router.post("/api/v1/ingest/ui-runs/{run_key}/finish")
def finish_execution_plan(
    run_key: str,
    payload: PlanFinishRequest,
    db: Session = Depends(get_db),
):
    """SDK 整个批次执行结束时调用：收敛最终状态为 PASSED / FAILED。"""
    run = db.scalar(select(UiExecutionRun).where(UiExecutionRun.run_key == run_key))
    if not run:
        raise HTTPException(status_code=404, detail=f"执行计划 {run_key} 不存在")

    root = settings.storage_path / "reports" / run_key
    index_map: dict[str, Any] = _read_json(root / "replay-index.json", {})
    prev_summary: dict[str, Any] = _read_json(root / "widgets" / "summary.json", run.summary_json or {})

    # Mark any leftover running/pending cases as skipped on finish
    for e in index_map.values():
        if e.get("status") in ("running", "pending"):
            e["status"] = "skipped"

    has_fail = any(e.get("status") in ("failed", "broken") for e in index_map.values())
    final_status = (payload.status or ("FAILED" if has_fail else "PASSED")).upper()
    plan_name = prev_summary.get("reportName") or f"执行计划 #{run_key}"
    started_ms = int(prev_summary.get("time", {}).get("start") or time.time() * 1000)
    summary = _rebuild_live_summary(
        run_key, plan_name, index_map, final_status.lower(), started_ms, payload.duration_ms
    )
    _write_json(root / "replay-index.json", index_map)
    _write_json(root / "widgets" / "summary.json", summary)

    stat = summary["statistic"]
    run.status = final_status
    run.total_count = stat["total"]
    run.passed_count = stat["passed"]
    run.failed_count = stat["failed"] + stat["broken"]
    run.pass_rate = Decimal(str(summary["passRate"]))
    run.duration_ms = payload.duration_ms or int(summary["time"]["duration"])
    run.summary_json = summary
    run.finished_at = datetime.utcnow()
    if run.plan_id:
        plan = db.get(UiExecutionPlan, run.plan_id)
        if plan:
            recompute_plan_metrics(db, plan)
    db.commit()
    return {"run_key": run_key, "plan_key": run.plan_key, "status": final_status, "pass_rate": float(run.pass_rate)}


async def _run_simulated_parallel_plan(run_key: str):
    """Background simulator: runs 7 real cases across 2 parallel workers using real screenshots/replay data."""
    src_root = settings.storage_path / "reports" / "e2e-full-demo-001"
    dst_root = settings.storage_path / "reports" / run_key

    # Copy real screenshots and history so completed cases have 100% real visual replay!
    if (src_root / "replay-assets").is_dir():
        shutil.copytree(src_root / "replay-assets", dst_root / "replay-assets", dirs_exist_ok=True)
    if (src_root / "history" / "history.jsonl").is_file():
        (dst_root / "history").mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_root / "history" / "history.jsonl", dst_root / "history" / "history.jsonl")

    src_index: dict[str, Any] = _read_json(src_root / "replay-index.json", {})
    cases = list(src_index.values())
    if not cases:
        return

    async def exec_one(worker_id: str, entry: dict[str, Any]):
        data_file = entry.get("dataFile", "")
        replay_json = _read_json(src_root / "replay-data" / data_file, None) if data_file else None
        # 1. Mark running
        with SessionLocal() as db:
            update_plan_case_status(
                run_key,
                CaseStatusUpdateRequest(
                    test_id=entry["testId"],
                    name=entry["name"],
                    status="running",
                    worker_id=worker_id,
                ),
                db,
            )
        await asyncio.sleep(3.2)
        # 2. Mark completed with real replay JSON
        with SessionLocal() as db:
            update_plan_case_status(
                run_key,
                CaseStatusUpdateRequest(
                    test_id=entry["testId"],
                    name=entry["name"],
                    status=entry.get("status", "passed"),
                    duration_ms=int(entry.get("durationMs") or 800),
                    worker_id=worker_id,
                    failure_message=entry.get("failureMessage") or "",
                    changed_count=int(entry.get("changedCount") or 0),
                    failed_steps_count=int(entry.get("failedStepsCount") or 0),
                    steps_count=int(entry.get("stepsCount") or 0),
                    data_file=data_file,
                    replay_data=replay_json,
                ),
                db,
            )

    # Run with 2 parallel workers so user clearly sees multi-case parallel execution!
    queue: asyncio.Queue = asyncio.Queue()
    for c in cases:
        queue.put_nowait(c)

    async def worker(wid: str):
        while not queue.empty():
            item = queue.get_nowait()
            await exec_one(wid, item)
            queue.task_done()

    await asyncio.gather(worker("worker-1"), worker("worker-2"))

    with SessionLocal() as db:
        finish_execution_plan(run_key, PlanFinishRequest(), db)


@router.post("/api/v1/ui-runs/simulate-live")
async def trigger_simulated_live_plan(
    background_tasks: BackgroundTasks,
    project_key: str = "mall-trade",
    plan_key: str | None = None,
    db: Session = Depends(get_db),
):
    """一键发起模拟的 2-Worker 并行实时执行记录（可关联到已有执行计划下），验收实时进度与计划聚合刷新。"""
    src_root = settings.storage_path / "reports" / "e2e-full-demo-001"
    src_index: dict[str, Any] = _read_json(src_root / "replay-index.json", {})
    run_key = f"live-{datetime.now().strftime('%H%M%S')}"

    planned = [
        PlannedCaseInput(
            test_id=v["testId"],
            name=v["name"],
            full_name=v.get("fullName", ""),
            module=v.get("module", "default"),
            owner=v.get("owner", "qa-team"),
            suite=v.get("suite", ""),
            engine=v.get("engine", "playwright"),
        )
        for v in src_index.values()
    ]

    res = start_execution_plan(
        PlanStartRequest(
            project_key=project_key,
            repo_key="mall-e2e",
            run_key=run_key,
            branch="main",
            plan_key=plan_key or "live-parallel-demo",
            plan_name="实时并行调试计划" if not plan_key else "",
            run_scope="DEBUG" if plan_key else "FULL",
            trigger_type="MANUAL",
            env_name="staging",
            runner_node="ubuntu-4c8g-e2e-runner (2 workers)",
            planned_cases=planned,
        ),
        db,
    )
    background_tasks.add_task(_run_simulated_parallel_plan, run_key)
    return res
