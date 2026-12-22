from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    Project,
    UiAutoRepo,
    UiExecutionPlan,
    UiExecutionPlanCase,
    UiExecutionRun,
    Version,
)

BLOCK_CATEGORY_LABELS: dict[str, str] = {
    "DATA_BLOCKED": "数据/环境阻塞",
    "BUSINESS_ISSUE": "业务结果问题",
    "SCRIPT_ISSUE": "脚本/定位问题",
    "OTHER_FAILED": "其他失败待确认",
}


def ensure_execution_plan_schema(engine: Engine) -> None:
    """Safely add new columns to existing tp_ui_execution_run tables on SQLite / MySQL."""
    insp = inspect(engine)
    if "tp_ui_execution_run" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("tp_ui_execution_run")}
    statements: list[str] = []
    if "plan_id" not in cols:
        statements.append("ALTER TABLE tp_ui_execution_run ADD COLUMN plan_id VARCHAR(32)")
    if "run_scope" not in cols:
        statements.append("ALTER TABLE tp_ui_execution_run ADD COLUMN run_scope VARCHAR(32) DEFAULT 'FULL' NOT NULL")
    if not statements:
        return
    with engine.begin() as conn:
        for sql in statements:
            conn.execute(text(sql))


def canonical_case_key(
    *,
    case_key: str = "",
    suite: str = "",
    name: str = "",
    full_name: str = "",
) -> str:
    if case_key and case_key.strip():
        return case_key.strip()[:255]
    norm_suite = (suite or "").replace("\\", "/").strip()
    norm_name = (name or "").strip()
    if norm_suite and norm_name:
        return f"{norm_suite}::{norm_name}"[:255]
    if full_name and full_name.strip():
        return full_name.strip()[:255]
    return norm_name[:255] or "unnamed-case"


def normalize_case_status(raw_status: str) -> str:
    val = (raw_status or "").strip().upper()
    if val in ("PASSED", "PASS", "SUCCESS"):
        return "PASSED"
    if val in ("FAILED", "FAIL", "BROKEN", "ERROR"):
        return "FAILED"
    if val in ("BLOCKED", "DATA_BLOCKED"):
        return "BLOCKED"
    if val in ("RUNNING", "IN_PROGRESS"):
        return "RUNNING"
    if val in ("SKIPPED", "SKIP"):
        return "SKIPPED"
    if val in ("NOT_RUN", "PENDING", "UNRUN", "NEW", ""):
        return "NOT_RUN"
    return "FAILED"


def classify_block_category(
    *,
    status: str,
    explicit_block_category: str = "",
    impact_level: str = "",
    failure_category_code: str = "",
    failure_category: str = "",
    diagnosis_phenomenon: str = "",
    diagnosis_summary: str = "",
    error_message: str = "",
) -> str:
    """Classify any non-passing executed case into DATA_BLOCKED / BUSINESS_ISSUE / SCRIPT_ISSUE / OTHER_FAILED."""
    st = normalize_case_status(status)
    if st in ("PASSED", "NOT_RUN", "RUNNING", "SKIPPED"):
        return ""

    explicit = (explicit_block_category or "").strip().upper()
    if explicit in ("DATA_BLOCKED", "BUSINESS_ISSUE", "SCRIPT_ISSUE", "OTHER_FAILED"):
        return explicit

    if st == "BLOCKED":
        return "DATA_BLOCKED"

    imp = (impact_level or "").strip().lower()
    cat_code = (failure_category_code or "").strip().lower()
    combined = " ".join(
        [
            failure_category or "",
            diagnosis_phenomenon or "",
            diagnosis_summary or "",
            error_message or "",
        ]
    ).lower()

    data_block_strong_keywords = (
        "数据阻塞",
        "测试数据",
        "数据缺失",
        "数据不存在",
        "无可用数据",
        "前置数据",
        "数据准备",
        "数据冲突",
        "库存不足",
        "余额不足",
        "账号锁定",
        "账号不可用",
        "登录态失效",
        "未登录",
        "权限不足",
        "无权限",
        "401",
        "403",
        "502",
        "503",
        "504",
        "econnrefused",
        "环境不可用",
        "环境异常",
        "服务不可用",
        "依赖服务",
        "在途",
        "请勿重复发起",
    )
    script_keywords = (
        "脚本",
        "定位失败",
        "locator",
        "selector",
        "strict mode violation",
        "waiting for selector",
        "waiting for locator",
        "waitforresponse",
        "就绪等待",
        "元素未找到",
        "找不到元素",
    )
    business_keywords = (
        "业务",
        "产品缺陷",
        "期望",
        "实际",
        "断言失败",
        "assertionerror",
        "expect(",
        "接口报错",
        "接口返回",
        "服务端",
        "500",
        "e0000",
        "金额",
        "状态错误",
        "计算错误",
        "页面报错",
        "前端异常",
    )

    # 1. Explicit impact_level from SDK ReAct Diagnoser
    if imp == "env_or_auth":
        return "DATA_BLOCKED"
    if imp == "script_issue":
        return "SCRIPT_ISSUE"
    if imp == "product_bug":
        if any(k in combined for k in ("数据阻塞", "测试数据缺失", "前置数据", "无可用数据")):
            return "DATA_BLOCKED"
        return "BUSINESS_ISSUE"

    # 2. Structured failure category code
    if cat_code in ("data_blocked", "auth_or_permission", "network_or_timeout"):
        return "DATA_BLOCKED"
    if cat_code in ("locator_or_script", "script_issue"):
        return "SCRIPT_ISSUE"
    if cat_code in ("backend_api", "frontend_error", "assertion_mismatch", "business_issue"):
        return "BUSINESS_ISSUE"

    # 3. Keyword classification fallback
    if any(k in combined for k in data_block_strong_keywords):
        return "DATA_BLOCKED"
    if any(k in combined for k in script_keywords):
        return "SCRIPT_ISSUE"
    if any(k in combined for k in business_keywords):
        return "BUSINESS_ISSUE"

    return "OTHER_FAILED"


def recompute_plan_metrics(db: Session, plan: UiExecutionPlan) -> UiExecutionPlan:
    """Recompute all plan-level aggregate counts and rates strictly from latest case states."""
    cases = db.scalars(
        select(UiExecutionPlanCase).where(UiExecutionPlanCase.plan_id == plan.id)
    ).all()
    runs = db.scalars(
        select(UiExecutionRun)
        .where(UiExecutionRun.plan_id == plan.id)
        .order_by(UiExecutionRun.started_at.desc())
    ).all()

    total = len(cases)
    not_run = 0
    running = 0
    passed = 0
    failed = 0
    data_blocked = 0
    business_issue = 0
    script_issue = 0
    other_failed = 0
    warning_cnt = 0

    for c in cases:
        st = normalize_case_status(c.latest_status)
        if c.has_warning:
            warning_cnt += 1
        if st == "NOT_RUN" or st == "SKIPPED":
            not_run += 1
        elif st == "RUNNING":
            running += 1
        elif st == "PASSED":
            passed += 1
        else:
            failed += 1
            bcat = c.block_category or classify_block_category(
                status=st,
                impact_level=c.impact_level,
                failure_category=c.failure_category,
                diagnosis_phenomenon=c.diagnosis_phenomenon,
                diagnosis_summary=c.diagnosis_summary,
                error_message=c.error_message,
            )
            if bcat == "DATA_BLOCKED":
                data_blocked += 1
            elif bcat == "BUSINESS_ISSUE":
                business_issue += 1
            elif bcat == "SCRIPT_ISSUE":
                script_issue += 1
            else:
                other_failed += 1

    executed = passed + failed
    completion_rate = round(executed / total * 100, 2) if total > 0 else 0.0
    pass_rate = round(passed / total * 100, 2) if total > 0 else 0.0

    any_run_running = any(r.status == "RUNNING" for r in runs)
    if running > 0 or any_run_running:
        plan_status = "RUNNING"
    elif total == 0:
        plan_status = "DRAFT"
    elif passed == total:
        plan_status = "COMPLETED"
    elif failed > 0 and not_run == 0:
        plan_status = "BLOCKED"
    elif executed == 0:
        plan_status = "DRAFT"
    else:
        plan_status = "IN_PROGRESS"

    plan.total_cases = total
    plan.executed_cases = executed
    plan.not_run_count = not_run
    plan.running_count = running
    plan.passed_count = passed
    plan.failed_count = failed
    plan.data_blocked_count = data_blocked
    plan.business_issue_count = business_issue
    plan.script_issue_count = script_issue
    plan.other_failed_count = other_failed
    plan.warning_count = warning_cnt
    plan.run_count = len(runs)
    plan.completion_rate = Decimal(str(completion_rate))
    plan.pass_rate = Decimal(str(pass_rate))
    plan.status = plan_status

    if runs:
        latest = runs[0]
        plan.latest_run_id = latest.id
        plan.latest_run_key = latest.run_key
        plan.latest_run_at = latest.started_at
    plan.updated_at = datetime.utcnow()
    return plan


def get_or_create_plan(
    db: Session,
    *,
    project: Project,
    plan_key: str,
    name: str = "",
    version: Version | None = None,
    repo: UiAutoRepo | None = None,
    description: str = "",
    source_type: str = "AUTO_CREATED",
    source_ref: str = "",
    branch: str = "main",
    env_name: str = "staging",
    created_by: str = "automation-repo",
    tags: list[str] | None = None,
    extra_meta: dict[str, Any] | None = None,
) -> UiExecutionPlan:
    clean_key = (plan_key or "default").strip()[:120]
    plan = db.scalar(select(UiExecutionPlan).where(UiExecutionPlan.plan_key == clean_key))
    if plan:
        if name and name.strip() and (not plan.name or plan.name.startswith("执行计划 #")):
            plan.name = name.strip()[:255]
        if description:
            plan.description = description
        if source_ref:
            plan.source_ref = source_ref
        if version and not plan.version_id:
            plan.version_id = version.id
        if repo and not plan.repo_id:
            plan.repo_id = repo.id
        if branch:
            plan.branch = branch
        if env_name:
            plan.env_name = env_name
        if tags:
            plan.tags = list(dict.fromkeys([*(plan.tags or []), *tags]))
        if extra_meta:
            merged = dict(plan.extra_meta or {})
            merged.update(extra_meta)
            plan.extra_meta = merged
        plan.updated_at = datetime.utcnow()
        return plan

    plan = UiExecutionPlan(
        project_id=project.id,
        version_id=version.id if version else None,
        repo_id=repo.id if repo else None,
        plan_key=clean_key,
        name=(name or f"执行计划 #{clean_key}").strip()[:255],
        description=description,
        source_type=source_type,
        source_ref=source_ref,
        branch=branch or "main",
        env_name=env_name or "staging",
        created_by=created_by or "automation-repo",
        tags=list(tags or []),
        status="DRAFT",
        extra_meta=dict(extra_meta or {}),
    )
    db.add(plan)
    db.flush()
    return plan


def _find_matching_plan_case(
    cases: list[UiExecutionPlanCase],
    *,
    case_key: str = "",
    case_code: str = "",
    suite: str = "",
    name: str = "",
) -> UiExecutionPlanCase | None:
    norm_key = (case_key or "").strip()
    norm_code = (case_code or "").strip()
    norm_suite = (suite or "").replace("\\", "/").strip()
    norm_name = (name or "").strip()

    if norm_key:
        for c in cases:
            if c.case_key == norm_key:
                return c
    if norm_code:
        for c in cases:
            if c.case_code and c.case_code == norm_code:
                return c
    if norm_suite and norm_name:
        for c in cases:
            c_suite = (c.suite or "").replace("\\", "/").strip()
            if c.name == norm_name and c_suite and (
                c_suite == norm_suite or c_suite.endswith(norm_suite) or norm_suite.endswith(c_suite)
            ):
                return c
    if norm_name:
        for c in cases:
            if c.name == norm_name:
                return c
    return None


def upsert_execution_plan(
    db: Session,
    *,
    project: Project,
    plan_key: str,
    name: str,
    planned_cases: list[dict[str, Any]],
    version: Version | None = None,
    repo: UiAutoRepo | None = None,
    description: str = "",
    source_type: str = "MANUAL_CASES",
    source_ref: str = "",
    branch: str = "main",
    env_name: str = "staging",
    created_by: str = "automation-repo",
    tags: list[str] | None = None,
    extra_meta: dict[str, Any] | None = None,
    replace_scope: bool = False,
) -> UiExecutionPlan:
    """Create or update an ExecutionPlan and merge its planned cases while preserving latest execution state."""
    plan = get_or_create_plan(
        db,
        project=project,
        plan_key=plan_key,
        name=name,
        version=version,
        repo=repo,
        description=description,
        source_type=source_type,
        source_ref=source_ref,
        branch=branch,
        env_name=env_name,
        created_by=created_by,
        tags=tags,
        extra_meta=extra_meta,
    )
    # Explicit sync always updates plan name & source_type
    if name and name.strip():
        plan.name = name.strip()[:255]
    if source_type:
        plan.source_type = source_type

    existing_cases = list(
        db.scalars(
            select(UiExecutionPlanCase)
            .where(UiExecutionPlanCase.plan_id == plan.id)
            .order_by(UiExecutionPlanCase.seq_no)
        ).all()
    )
    matched_ids: set[str] = set()

    for idx, item in enumerate(planned_cases, start=1):
        c_name = str(item.get("name") or item.get("case_name") or f"用例 #{idx}").strip()
        c_suite = str(item.get("suite") or item.get("file_path") or "").replace("\\", "/").strip()
        c_code = str(item.get("case_code") or "").strip()
        c_key = canonical_case_key(
            case_key=str(item.get("case_key") or ""),
            suite=c_suite,
            name=c_name,
            full_name=str(item.get("full_name") or ""),
        )
        raw_eng = str(item.get("engine_type") or item.get("engine") or "PW").lower()
        eng = "YAML" if ("yaml" in raw_eng or "midscene" in raw_eng) else "PW"

        found = _find_matching_plan_case(
            existing_cases,
            case_key=c_key,
            case_code=c_code,
            suite=c_suite,
            name=c_name,
        )
        if found:
            matched_ids.add(found.id)
            found.name = c_name[:300]
            if c_code:
                found.case_code = c_code[:64]
            if item.get("source_case_ref"):
                found.source_case_ref = str(item["source_case_ref"])[:255]
            if item.get("module_name") or item.get("module"):
                found.module_name = str(item.get("module_name") or item.get("module"))[:120]
            if c_suite:
                found.suite = c_suite[:255]
            if item.get("suite_title"):
                found.suite_title = str(item["suite_title"])[:255]
            found.engine_type = eng
            if item.get("owner_name") or item.get("owner"):
                found.owner_name = str(item.get("owner_name") or item.get("owner"))[:64]
            if item.get("priority"):
                found.priority = str(item["priority"])[:16]
            if item.get("tags"):
                found.tags = list(item["tags"])
            found.seq_no = idx
            # Allow caller to pre-mark initial status/block if case hasn't run yet
            if item.get("initial_status") and found.latest_status == "NOT_RUN":
                st = normalize_case_status(str(item["initial_status"]))
                found.latest_status = st
                found.block_category = classify_block_category(
                    status=st,
                    explicit_block_category=str(item.get("block_category") or ""),
                    diagnosis_phenomenon=str(item.get("diagnosis_phenomenon") or ""),
                    diagnosis_summary=str(item.get("diagnosis_summary") or ""),
                )
                if item.get("diagnosis_phenomenon"):
                    found.diagnosis_phenomenon = str(item["diagnosis_phenomenon"])
                if item.get("diagnosis_summary"):
                    found.diagnosis_summary = str(item["diagnosis_summary"])
        else:
            init_st = normalize_case_status(str(item.get("initial_status") or "NOT_RUN"))
            init_bcat = classify_block_category(
                status=init_st,
                explicit_block_category=str(item.get("block_category") or ""),
                diagnosis_phenomenon=str(item.get("diagnosis_phenomenon") or ""),
                diagnosis_summary=str(item.get("diagnosis_summary") or ""),
            )
            new_case = UiExecutionPlanCase(
                plan_id=plan.id,
                case_key=c_key,
                case_code=c_code[:64],
                source_case_ref=str(item.get("source_case_ref") or "")[:255],
                name=c_name[:300],
                module_name=str(item.get("module_name") or item.get("module") or "default")[:120],
                suite=c_suite[:255],
                suite_title=str(item.get("suite_title") or "")[:255],
                engine_type=eng,
                owner_name=str(item.get("owner_name") or item.get("owner") or "qa-team")[:64],
                priority=str(item.get("priority") or "P1")[:16],
                tags=list(item.get("tags") or []),
                latest_status=init_st,
                block_category=init_bcat,
                diagnosis_phenomenon=str(item.get("diagnosis_phenomenon") or ""),
                diagnosis_summary=str(item.get("diagnosis_summary") or ""),
                seq_no=idx,
            )
            db.add(new_case)
            existing_cases.append(new_case)

    if replace_scope:
        for ec in existing_cases:
            if ec.id and ec.id not in matched_ids and ec.latest_status == "NOT_RUN":
                db.delete(ec)

    db.flush()
    recompute_plan_metrics(db, plan)
    return plan


def _extract_diagnosis_from_replay_data(
    run_key: str,
    data_file: str,
    replay_data_map: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read per-case diagnosis metadata from in-memory replay_data or storage/reports/<run_key>/replay-data/."""
    payload = None
    if replay_data_map and data_file:
        payload = replay_data_map.get(data_file) or replay_data_map.get(Path(data_file).name)
    if payload is None and data_file:
        fp = settings.storage_path / "reports" / run_key / "replay-data" / Path(data_file).name
        if fp.is_file():
            try:
                payload = json.loads(fp.read_text(encoding="utf-8"))
            except Exception:
                payload = None
    if not isinstance(payload, dict):
        return {}
    diag = payload.get("failureDiagnosis") or {}
    audit = payload.get("silentAudit") or {}
    return {
        "category_code": str(diag.get("category") or audit.get("category") or ""),
        "category_label": str(diag.get("categoryLabel") or audit.get("categoryLabel") or ""),
        "impact_level": str(diag.get("impactLevel") or audit.get("impactLevel") or ""),
        "block_category": str(diag.get("blockCategory") or audit.get("blockCategory") or ""),
        "phenomenon": str(diag.get("phenomenon") or audit.get("phenomenon") or ""),
        "summary": str(diag.get("summary") or audit.get("summary") or ""),
        "impact": str(diag.get("impact") or audit.get("impact") or ""),
        "suggestion": str(diag.get("suggestion") or audit.get("suggestion") or ""),
        "trace_id": str(diag.get("traceId") or audit.get("traceId") or ""),
        "has_warning": audit.get("verdict") == "warning",
        "warning_message": str(audit.get("summary") or "") if audit.get("verdict") == "warning" else "",
    }


def _build_player_url(run_key: str, data_url: str, data_file: str) -> str:
    rel = data_url or (f"../replay-data/{Path(data_file).name}" if data_file else "")
    if not rel:
        return ""
    return f"/reports/{run_key}/midscene-player/index.html?data={quote(rel, safe='/.-_')}&auto-play=0"


def attach_run_and_rollup_plan(
    db: Session,
    *,
    project: Project,
    run: UiExecutionRun,
    plan_key: str,
    plan_name: str = "",
    version: Version | None = None,
    repo: UiAutoRepo | None = None,
    replay_index: dict[str, Any] | None = None,
    replay_data: dict[str, Any] | None = None,
    case_records: list[dict[str, Any]] | None = None,
    source_ref: str = "",
    is_live_start: bool = False,
) -> UiExecutionPlan:
    """
    Attach a UiExecutionRun to its UiExecutionPlan (creating the plan if needed)
    and merge every executed case's latest state + blocking category into the plan.
    """
    effective_plan_key = (plan_key or run.plan_key or f"plan-{run.run_key}").strip()[:120]
    plan = get_or_create_plan(
        db,
        project=project,
        plan_key=effective_plan_key,
        name=plan_name or (run.summary_json or {}).get("reportName") or f"执行计划 #{effective_plan_key}",
        version=version,
        repo=repo,
        source_type="AUTO_CREATED",
        source_ref=source_ref,
        branch=run.branch,
        env_name=run.env_name,
    )
    run.plan_id = plan.id
    run.plan_key = plan.plan_key

    existing_cases = list(
        db.scalars(
            select(UiExecutionPlanCase)
            .where(UiExecutionPlanCase.plan_id == plan.id)
            .order_by(UiExecutionPlanCase.seq_no)
        ).all()
    )

    # Normalize incoming cases from replay_index or case_records
    items_to_merge: list[dict[str, Any]] = []
    if replay_index:
        for entry in replay_index.values():
            if not isinstance(entry, dict):
                continue
            data_file = str(entry.get("dataFile") or "")
            data_url = str(entry.get("dataUrl") or "")
            diag_extra = _extract_diagnosis_from_replay_data(run.run_key, data_file, replay_data)
            items_to_merge.append(
                {
                    "name": str(entry.get("name") or ""),
                    "full_name": str(entry.get("fullName") or ""),
                    "suite": str(entry.get("suite") or ""),
                    "suite_title": str(entry.get("suiteTitle") or entry.get("feature") or ""),
                    "module": str(entry.get("module") or "default"),
                    "owner": str(entry.get("owner") or "qa-team"),
                    "engine": str(entry.get("engine") or "playwright"),
                    "status": str(entry.get("status") or "pending"),
                    "duration_ms": int(entry.get("durationMs") or 0),
                    "error_message": str(entry.get("failureMessage") or ""),
                    "failure_category": str(entry.get("failureCategory") or diag_extra.get("category_label") or ""),
                    "failure_category_code": str(entry.get("failureCategoryCode") or diag_extra.get("category_code") or ""),
                    "impact_level": str(entry.get("impactLevel") or diag_extra.get("impact_level") or ""),
                    "block_category": str(entry.get("blockCategory") or diag_extra.get("block_category") or ""),
                    "diagnosis_phenomenon": str(entry.get("diagnosisPhenomenon") or diag_extra.get("phenomenon") or ""),
                    "diagnosis_summary": str(entry.get("diagnosisSummary") or diag_extra.get("summary") or entry.get("failureMessage") or ""),
                    "diagnosis_impact": str(entry.get("diagnosisImpact") or diag_extra.get("impact") or ""),
                    "diagnosis_suggestion": str(entry.get("diagnosisSuggestion") or diag_extra.get("suggestion") or ""),
                    "trace_id": str(entry.get("traceId") or diag_extra.get("trace_id") or ""),
                    "has_warning": bool(entry.get("hasWarning") or diag_extra.get("has_warning")),
                    "warning_message": str(entry.get("warningMessage") or diag_extra.get("warning_message") or ""),
                    "data_file": data_file,
                    "replay_url": _build_player_url(run.run_key, data_url, data_file),
                }
            )
    elif case_records:
        for rec in case_records:
            items_to_merge.append(
                {
                    "name": str(rec.get("case_name") or ""),
                    "suite": str(rec.get("suite") or ""),
                    "suite_title": str(rec.get("suite_title") or ""),
                    "module": str(rec.get("module_name") or "default"),
                    "owner": str(rec.get("owner_name") or "qa-team"),
                    "engine": str(rec.get("engine_type") or "PW"),
                    "status": str(rec.get("status") or "PASSED"),
                    "duration_ms": int(rec.get("duration_ms") or 0),
                    "error_message": str(rec.get("error_message") or ""),
                    "failure_category": str(rec.get("error_category") or ""),
                    "failure_category_code": str(rec.get("failure_category_code") or ""),
                    "impact_level": str(rec.get("impact_level") or ""),
                    "block_category": str(rec.get("block_category") or ""),
                    "diagnosis_phenomenon": str(rec.get("diagnosis_phenomenon") or ""),
                    "diagnosis_summary": str(rec.get("diagnosis_summary") or rec.get("error_message") or ""),
                    "diagnosis_impact": str(rec.get("diagnosis_impact") or ""),
                    "diagnosis_suggestion": str(rec.get("diagnosis_suggestion") or ""),
                    "trace_id": str(rec.get("trace_id") or ""),
                    "has_warning": bool(rec.get("has_warning")),
                    "warning_message": str(rec.get("warning_message") or ""),
                    "data_file": "",
                    "replay_url": str(rec.get("replay_rel_path") or ""),
                }
            )

    now = datetime.utcnow()
    next_seq = max((c.seq_no for c in existing_cases), default=0)

    # Infer run_scope if not explicitly set
    if existing_cases and items_to_merge and len(items_to_merge) < len(existing_cases):
        if run.run_scope == "FULL":
            run.run_scope = "PARTIAL"

    for item in items_to_merge:
        c_name = item["name"].strip()
        if not c_name:
            continue
        c_suite = item["suite"].replace("\\", "/").strip()
        c_key = canonical_case_key(suite=c_suite, name=c_name, full_name=item.get("full_name", ""))
        eng = "YAML" if ("yaml" in item["engine"].lower() or "midscene" in item["engine"].lower()) else "PW"

        pc = _find_matching_plan_case(existing_cases, case_key=c_key, suite=c_suite, name=c_name)
        if not pc:
            next_seq += 1
            pc = UiExecutionPlanCase(
                plan_id=plan.id,
                case_key=c_key,
                name=c_name[:300],
                module_name=item["module"][:120],
                suite=c_suite[:255],
                suite_title=item["suite_title"][:255],
                engine_type=eng,
                owner_name=item["owner"][:64],
                seq_no=next_seq,
            )
            db.add(pc)
            existing_cases.append(pc)
        else:
            if c_suite and not pc.suite:
                pc.suite = c_suite[:255]
            if item["suite_title"] and not pc.suite_title:
                pc.suite_title = item["suite_title"][:255]
            if item["module"] and pc.module_name == "default":
                pc.module_name = item["module"][:120]

        st = normalize_case_status(item["status"])
        # On live start, do not overwrite already-passed/failed cases with pending
        if is_live_start and st == "NOT_RUN" and pc.latest_status != "NOT_RUN":
            continue

        if st != "NOT_RUN":
            pc.latest_status = st
            pc.latest_run_id = run.id
            pc.latest_run_key = run.run_key
            pc.latest_duration_ms = item["duration_ms"]
            pc.latest_executed_at = now
            if item["data_file"]:
                pc.latest_data_file = item["data_file"][:255]
            if item["replay_url"]:
                pc.latest_replay_url = item["replay_url"][:500]
            pc.has_warning = bool(item["has_warning"])
            pc.warning_message = item["warning_message"]

            if st == "PASSED":
                pc.block_category = ""
                pc.impact_level = ""
                pc.failure_category = ""
                pc.diagnosis_phenomenon = ""
                pc.diagnosis_summary = ""
                pc.diagnosis_impact = ""
                pc.diagnosis_suggestion = ""
                pc.error_message = ""
                pc.trace_id = ""
                pc.execution_count = (pc.execution_count or 0) + 1
                pc.pass_count = (pc.pass_count or 0) + 1
            elif st in ("FAILED", "BLOCKED"):
                bcat = classify_block_category(
                    status=st,
                    explicit_block_category=item["block_category"],
                    impact_level=item["impact_level"],
                    failure_category_code=item["failure_category_code"],
                    failure_category=item["failure_category"],
                    diagnosis_phenomenon=item["diagnosis_phenomenon"],
                    diagnosis_summary=item["diagnosis_summary"],
                    error_message=item["error_message"],
                )
                pc.block_category = bcat
                pc.impact_level = item["impact_level"][:32]
                pc.failure_category = (item["failure_category"] or BLOCK_CATEGORY_LABELS.get(bcat, ""))[:64]
                pc.diagnosis_phenomenon = item["diagnosis_phenomenon"]
                pc.diagnosis_summary = item["diagnosis_summary"] or item["error_message"]
                pc.diagnosis_impact = item["diagnosis_impact"]
                pc.diagnosis_suggestion = item["diagnosis_suggestion"]
                pc.error_message = item["error_message"]
                pc.trace_id = item["trace_id"][:128]
                pc.execution_count = (pc.execution_count or 0) + 1
                pc.fail_count = (pc.fail_count or 0) + 1
            pc.updated_at = now

    db.flush()
    recompute_plan_metrics(db, plan)
    return plan


def update_plan_case_live(
    db: Session,
    *,
    run: UiExecutionRun,
    case_name: str,
    suite: str = "",
    status: str = "running",
    duration_ms: int = 0,
    failure_message: str = "",
    data_file: str = "",
    data_url: str = "",
    replay_data: dict[str, Any] | None = None,
) -> UiExecutionPlan | None:
    """Update a single case on the run's linked ExecutionPlan during live execution."""
    if not run.plan_id:
        return None
    plan = db.get(UiExecutionPlan, run.plan_id)
    if not plan:
        return None
    existing_cases = list(
        db.scalars(
            select(UiExecutionPlanCase).where(UiExecutionPlanCase.plan_id == plan.id)
        ).all()
    )
    pc = _find_matching_plan_case(existing_cases, suite=suite, name=case_name)
    if not pc:
        pc = UiExecutionPlanCase(
            plan_id=plan.id,
            case_key=canonical_case_key(suite=suite, name=case_name),
            name=case_name[:300],
            suite=suite[:255],
            seq_no=len(existing_cases) + 1,
        )
        db.add(pc)
        db.flush()

    st = normalize_case_status(status)
    now = datetime.utcnow()
    pc.latest_status = st
    pc.latest_run_id = run.id
    pc.latest_run_key = run.run_key
    pc.latest_duration_ms = duration_ms
    if st != "RUNNING":
        pc.latest_executed_at = now
    if data_file:
        pc.latest_data_file = data_file[:255]
    player_url = _build_player_url(run.run_key, data_url, data_file)
    if player_url:
        pc.latest_replay_url = player_url[:500]

    if st == "PASSED":
        pc.block_category = ""
        pc.impact_level = ""
        pc.failure_category = ""
        pc.diagnosis_phenomenon = ""
        pc.diagnosis_summary = ""
        pc.diagnosis_impact = ""
        pc.diagnosis_suggestion = ""
        pc.error_message = ""
        pc.execution_count = (pc.execution_count or 0) + 1
        pc.pass_count = (pc.pass_count or 0) + 1
    elif st in ("FAILED", "BLOCKED"):
        diag = (replay_data or {}).get("failureDiagnosis") or {}
        bcat = classify_block_category(
            status=st,
            explicit_block_category=str(diag.get("blockCategory") or ""),
            impact_level=str(diag.get("impactLevel") or ""),
            failure_category_code=str(diag.get("category") or ""),
            failure_category=str(diag.get("categoryLabel") or ""),
            diagnosis_phenomenon=str(diag.get("phenomenon") or ""),
            diagnosis_summary=str(diag.get("summary") or ""),
            error_message=failure_message,
        )
        pc.block_category = bcat
        pc.impact_level = str(diag.get("impactLevel") or "")[:32]
        pc.failure_category = str(diag.get("categoryLabel") or BLOCK_CATEGORY_LABELS.get(bcat, ""))[:64]
        pc.diagnosis_phenomenon = str(diag.get("phenomenon") or "")
        pc.diagnosis_summary = str(diag.get("summary") or failure_message)
        pc.diagnosis_impact = str(diag.get("impact") or "")
        pc.diagnosis_suggestion = str(diag.get("suggestion") or "")
        pc.error_message = failure_message
        pc.trace_id = str(diag.get("traceId") or "")[:128]
        pc.execution_count = (pc.execution_count or 0) + 1
        pc.fail_count = (pc.fail_count or 0) + 1

    pc.updated_at = now
    db.flush()
    recompute_plan_metrics(db, plan)
    return plan


def build_plan_analysis(plan: UiExecutionPlan, cases: list[UiExecutionPlanCase]) -> dict[str, Any]:
    """Build PM & Agent-friendly structured completion, coverage, and blocker breakdown."""
    by_module: dict[str, dict[str, int]] = {}
    buckets: dict[str, list[dict[str, Any]]] = {
        "DATA_BLOCKED": [],
        "BUSINESS_ISSUE": [],
        "SCRIPT_ISSUE": [],
        "OTHER_FAILED": [],
        "NOT_RUN": [],
    }

    for c in cases:
        mod = c.module_name or "default"
        m = by_module.setdefault(
            mod,
            {
                "total": 0,
                "passed": 0,
                "data_blocked": 0,
                "business_issue": 0,
                "script_issue": 0,
                "other_failed": 0,
                "not_run": 0,
                "running": 0,
            },
        )
        m["total"] += 1
        st = normalize_case_status(c.latest_status)
        if st == "PASSED":
            m["passed"] += 1
        elif st == "RUNNING":
            m["running"] += 1
        elif st in ("NOT_RUN", "SKIPPED"):
            m["not_run"] += 1
            buckets["NOT_RUN"].append(
                {
                    "case_key": c.case_key,
                    "case_code": c.case_code,
                    "name": c.name,
                    "module_name": mod,
                    "suite": c.suite,
                    "owner_name": c.owner_name,
                    "source_case_ref": c.source_case_ref,
                }
            )
        else:
            bcat = c.block_category or "OTHER_FAILED"
            if bcat == "DATA_BLOCKED":
                m["data_blocked"] += 1
            elif bcat == "BUSINESS_ISSUE":
                m["business_issue"] += 1
            elif bcat == "SCRIPT_ISSUE":
                m["script_issue"] += 1
            else:
                m["other_failed"] += 1
                bcat = "OTHER_FAILED"
            buckets[bcat].append(
                {
                    "case_key": c.case_key,
                    "case_code": c.case_code,
                    "name": c.name,
                    "module_name": mod,
                    "suite": c.suite,
                    "latest_run_key": c.latest_run_key,
                    "failure_category": c.failure_category,
                    "phenomenon": c.diagnosis_phenomenon or c.diagnosis_summary or c.error_message,
                    "suggestion": c.diagnosis_suggestion,
                    "trace_id": c.trace_id,
                }
            )

    executed_pass_rate = (
        round(plan.passed_count / plan.executed_cases * 100, 2) if plan.executed_cases > 0 else 0.0
    )

    return {
        "plan_key": plan.plan_key,
        "name": plan.name,
        "status": plan.status,
        "source_type": plan.source_type,
        "source_ref": plan.source_ref,
        "totals": {
            "total_cases": plan.total_cases,
            "executed_cases": plan.executed_cases,
            "not_run_count": plan.not_run_count,
            "running_count": plan.running_count,
            "passed_count": plan.passed_count,
            "failed_count": plan.failed_count,
            "data_blocked_count": plan.data_blocked_count,
            "business_issue_count": plan.business_issue_count,
            "script_issue_count": plan.script_issue_count,
            "other_failed_count": plan.other_failed_count,
            "warning_count": plan.warning_count,
            "run_count": plan.run_count,
            "completion_rate": float(plan.completion_rate),
            "pass_rate": float(plan.pass_rate),
            "executed_pass_rate": executed_pass_rate,
        },
        "by_module": [
            {
                "module": mod,
                **stats,
                "pass_rate": round(stats["passed"] / stats["total"] * 100, 1) if stats["total"] else 0.0,
            }
            for mod, stats in sorted(
                by_module.items(),
                key=lambda kv: (
                    -(kv[1]["data_blocked"] + kv[1]["business_issue"] + kv[1]["script_issue"] + kv[1]["other_failed"]),
                    -kv[1]["not_run"],
                    kv[0],
                ),
            )
        ],
        "blockers": {
            "data_blocked": buckets["DATA_BLOCKED"],
            "business_issue": buckets["BUSINESS_ISSUE"],
            "script_issue": buckets["SCRIPT_ISSUE"],
            "other_failed": buckets["OTHER_FAILED"],
            "not_run": buckets["NOT_RUN"],
        },
    }
