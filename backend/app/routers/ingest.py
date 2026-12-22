from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    DeliveryArtifact,
    DeliveryBatch,
    EvidenceRef,
    FunctionalCase,
    KnowledgeBlock,
    KnowledgeDoc,
    Module,
    Project,
    Requirement,
    TelemetryEvent,
    TestPoint,
    UiAutoRepo,
    UiCaseExecRecord,
    UiExecutionRun,
    Version,
)
from app.schemas import (
    DeliveryArtifactOut,
    GenericArtifactIngest,
    KnowledgeDocCreate,
    KnowledgeDocDetailOut,
    MindmapBundleIngest,
    TelemetryEventInput,
    UiExecutionRunOut,
    UiRunIngest,
)
from app.services.execution_plan_service import attach_run_and_rollup_plan
from app.services.markdown_slicer import sha256_text, slice_markdown
from app.services.metric_engine import recompute_project_metrics
from app.services.report_materializer import materialize_ui_report
from app.routers.execution_plans import build_smart_plan_name

router = APIRouter(prefix="/api/v1/ingest", tags=["External Ingest OpenAPI"])


def _resolve_project_and_version(
    db: Session, project_key: str, version_name: str | None = None
) -> tuple[Project, Version | None]:
    proj = db.scalar(select(Project).where(Project.project_key == project_key))
    if not proj:
        raise HTTPException(status_code=404, detail=f"未找到项目 project_key={project_key}")
    ver = None
    if version_name:
        ver = db.scalar(
            select(Version).where(
                Version.project_id == proj.id, Version.name == version_name
            )
        )
        if not ver:
            ver = Version(project_id=proj.id, name=version_name, enabled=True)
            db.add(ver)
            db.flush()
    return proj, ver


@router.post("/knowledge-docs", response_model=KnowledgeDocDetailOut)
def ingest_knowledge_doc(payload: KnowledgeDocCreate, db: Session = Depends(get_db)):
    """外部 Agent 平台上报需求原文 Markdown，后端自动按标题与段落切片生成 block_key 锚点。"""
    if not payload.project_key and not payload.project_id:
        raise HTTPException(status_code=400, detail="必须提供 project_key 或 project_id")
    proj = (
        db.get(Project, payload.project_id)
        if payload.project_id
        else db.scalar(select(Project).where(Project.project_key == payload.project_key))
    )
    if not proj:
        raise HTTPException(status_code=404, detail="项目不存在")

    req_id = payload.requirement_id
    if not req_id and payload.requirement_external_id:
        req = db.scalar(
            select(Requirement).where(
                Requirement.project_id == proj.id,
                Requirement.external_id == payload.requirement_external_id,
            )
        )
        if req:
            req_id = req.id

    doc = KnowledgeDoc(
        project_id=proj.id,
        requirement_id=req_id,
        title=payload.title,
        doc_version=payload.doc_version,
        markdown_content=payload.markdown_content,
        content_hash=sha256_text(payload.markdown_content),
        source_url=payload.source_url,
    )
    db.add(doc)
    db.flush()

    blocks = []
    for b in slice_markdown(payload.markdown_content):
        kb = KnowledgeBlock(
            doc_id=doc.id,
            block_key=b.block_key,
            heading_path=b.heading_path,
            block_type=b.block_type,
            content=b.content,
            content_hash=b.content_hash,
            seq_no=b.seq_no,
        )
        db.add(kb)
        blocks.append(kb)
    db.commit()
    db.refresh(doc)
    return KnowledgeDocDetailOut(
        id=doc.id,
        project_id=doc.project_id,
        requirement_id=doc.requirement_id,
        title=doc.title,
        doc_version=doc.doc_version,
        content_hash=doc.content_hash,
        source_url=doc.source_url,
        created_at=doc.created_at,
        block_count=len(blocks),
        markdown_content=doc.markdown_content,
        blocks=blocks,
    )


@router.post("/mindmap-bundle", response_model=DeliveryArtifactOut)
def ingest_mindmap_bundle(payload: MindmapBundleIngest, db: Session = Depends(get_db)):
    """外部 Agent 平台一次性上报测试点树 + 功能用例 + 原文证据，自动生成可预览脑图产物。"""
    proj, ver = _resolve_project_and_version(db, payload.project_key, payload.version_name)
    req_id = None
    if payload.requirement_external_id:
        req = db.scalar(
            select(Requirement).where(
                Requirement.project_id == proj.id,
                Requirement.external_id == payload.requirement_external_id,
            )
        )
        if req:
            req_id = req.id

    batch = DeliveryBatch(
        project_id=proj.id,
        version_id=ver.id if ver else None,
        requirement_id=req_id,
        source_system=payload.producer_name,
        batch_type="MINDMAP",
        external_task_id=payload.external_task_id,
        model_name=payload.model_name,
        status="SUCCESS",
        prompt_tokens=payload.prompt_tokens,
        completion_tokens=payload.completion_tokens,
        duration_ms=payload.duration_ms,
        trace_id=payload.trace_id,
    )
    db.add(batch)
    db.flush()

    existing_mods = {
        m.name: m
        for m in db.scalars(select(Module).where(Module.project_id == proj.id)).all()
    }

    def get_or_create_mod(name: str) -> Module:
        if name in existing_mods:
            return existing_mods[name]
        m = Module(project_id=proj.id, name=name, pos=len(existing_mods) + 1)
        db.add(m)
        db.flush()
        existing_mods[name] = m
        return m

    def save_evidences(target_type: str, target_id: str, evi_list):
        for ev in evi_list:
            blk_id = ev.block_id
            if not blk_id and ev.block_key:
                blk = db.scalar(
                    select(KnowledgeBlock).where(
                        KnowledgeBlock.doc_id == ev.doc_id,
                        KnowledgeBlock.block_key == ev.block_key,
                    )
                )
                if blk:
                    blk_id = blk.id
            db.add(
                EvidenceRef(
                    target_type=target_type,
                    target_id=target_id,
                    doc_id=ev.doc_id,
                    block_id=blk_id,
                    quote_text=ev.quote_text,
                    quote_start=ev.quote_start,
                    quote_end=ev.quote_end,
                    quote_hash=sha256_text(ev.quote_text),
                )
            )

    total_cases = 0
    for tp_in in payload.test_points:
        mod = get_or_create_mod(tp_in.module_name)
        tp = TestPoint(
            project_id=proj.id,
            batch_id=batch.id,
            module_id=mod.id,
            name=tp_in.name,
            category=tp_in.category,
            priority=tp_in.priority,
            verification=tp_in.verification,
        )
        db.add(tp)
        db.flush()
        save_evidences("TEST_POINT", tp.id, tp_in.evidences)

        for idx, c_in in enumerate(tp_in.cases, start=1):
            total_cases += 1
            fc = FunctionalCase(
                project_id=proj.id,
                module_id=mod.id,
                version_id=ver.id if ver else None,
                batch_id=batch.id,
                test_point_id=tp.id,
                case_code=c_in.case_code or f"TC-{total_cases:03d}",
                name=c_in.name,
                priority=c_in.priority,
                precondition=c_in.precondition,
                steps=c_in.steps,
                tags=c_in.tags,
                ai_created=True,
            )
            db.add(fc)
            db.flush()
            save_evidences("FUNCTIONAL_CASE", fc.id, c_in.evidences)

    art = DeliveryArtifact(
        project_id=proj.id,
        version_id=ver.id if ver else None,
        requirement_id=req_id,
        batch_id=batch.id,
        artifact_type="MINDMAP",
        render_mode="MINDMAP",
        title=payload.title,
        producer_name=payload.producer_name,
        summary_json={
            "test_points": len(payload.test_points),
            "cases": total_cases,
            "model": payload.model_name,
        },
        review_status="PENDING",
    )
    db.add(art)
    db.commit()
    db.refresh(art)
    recompute_project_metrics(db, proj.id)
    return art


@router.post("/artifacts", response_model=DeliveryArtifactOut)
def ingest_generic_artifact(
    payload: GenericArtifactIngest, db: Session = Depends(get_db)
):
    """外部 Agent 平台上报通用交付产物（测试方案 Markdown、测试数据 JSON、验收报告等）。"""
    proj, ver = _resolve_project_and_version(db, payload.project_key, payload.version_name)
    req_id = None
    if payload.requirement_external_id:
        req = db.scalar(
            select(Requirement).where(
                Requirement.project_id == proj.id,
                Requirement.external_id == payload.requirement_external_id,
            )
        )
        if req:
            req_id = req.id

    batch = DeliveryBatch(
        project_id=proj.id,
        version_id=ver.id if ver else None,
        requirement_id=req_id,
        source_system=payload.producer_name,
        batch_type=payload.artifact_type,
        external_task_id=payload.external_task_id,
        model_name=payload.model_name,
        status="SUCCESS",
        prompt_tokens=payload.prompt_tokens,
        completion_tokens=payload.completion_tokens,
        duration_ms=payload.duration_ms,
        trace_id=payload.trace_id,
    )
    db.add(batch)
    db.flush()

    art = DeliveryArtifact(
        project_id=proj.id,
        version_id=ver.id if ver else None,
        requirement_id=req_id,
        batch_id=batch.id,
        artifact_type=payload.artifact_type,
        render_mode=payload.render_mode,
        title=payload.title,
        producer_name=payload.producer_name,
        entry_url=payload.entry_url,
        content_text=payload.content_text,
        summary_json=payload.summary_json,
        review_status="PENDING",
    )
    db.add(art)
    db.commit()
    db.refresh(art)
    recompute_project_metrics(db, proj.id)
    return art


@router.post("/ui-runs", response_model=UiExecutionRunOut)
def ingest_ui_run(payload: UiRunIngest, db: Session = Depends(get_db)):
    """接收外部上报的 UI 自动化 JSON 报告数据，自动落库并物化标准静态报告视图。"""
    proj, ver = _resolve_project_and_version(db, payload.project_key, payload.version_name)
    repo = None
    repo_id = None
    if payload.repo_key:
        repo = db.scalar(select(UiAutoRepo).where(UiAutoRepo.repo_key == payload.repo_key))
        if repo:
            repo_id = repo.id

    modules_in = list({c.module_name for c in payload.case_records if c.module_name})
    if not modules_in and payload.replay_index:
        modules_in = list({str(v.get("module", "")) for v in payload.replay_index.values() if v.get("module")})
    report_name = build_smart_plan_name(
        explicit_name=payload.report_name,
        repo_key=payload.repo_key or payload.project_key,
        branch=payload.branch,
        trigger_type=payload.trigger_type,
        modules=modules_in,
    )
    final_summary = materialize_ui_report(
        run_key=payload.run_key,
        report_name=report_name,
        summary_json=payload.summary_json or None,
        replay_index=payload.replay_index,
        replay_data=payload.replay_data,
        history_jsonl=payload.history_jsonl,
        case_records=[c.model_dump() for c in payload.case_records],
        duration_ms=payload.duration_ms,
    )

    st = final_summary.get("statistic", {})
    total = int(st.get("total", len(payload.case_records)))
    passed = int(st.get("passed", 0))
    failed = int(st.get("failed", 0)) + int(st.get("broken", 0))
    pass_rate = Decimal(str(final_summary.get("passRate", round(passed / total * 100, 2) if total else 0.0)))
    resolved_status = payload.status or ("FAILED" if failed > 0 else "PASSED")
    if failed > 0 and payload.status == "PASSED":
        resolved_status = "FAILED"

    report_url = payload.report_url or f"/reports/{payload.run_key}/index.html"

    existing = db.scalar(
        select(UiExecutionRun).where(UiExecutionRun.run_key == payload.run_key)
    )
    if existing:
        db.delete(existing)
        db.flush()

    effective_plan_key = (payload.plan_key or "").strip()
    if not effective_plan_key or effective_plan_key == "default":
        effective_plan_key = f"plan-{payload.repo_key or payload.project_key}-{payload.branch.replace('/', '-')}"

    run = UiExecutionRun(
        project_id=proj.id,
        version_id=ver.id if ver else None,
        repo_id=repo_id,
        run_key=payload.run_key,
        pipeline_id=payload.pipeline_id,
        branch=payload.branch,
        plan_key=effective_plan_key,
        run_scope=(payload.run_scope or "FULL").upper(),
        trigger_type=payload.trigger_type,
        env_name=payload.env_name,
        runner_node=payload.runner_node,
        status=resolved_status,
        total_count=total,
        passed_count=passed,
        failed_count=failed,
        pass_rate=pass_rate,
        duration_ms=payload.duration_ms or int(final_summary.get("time", {}).get("duration", 0)),
        report_url=report_url,
        summary_json=final_summary,
        finished_at=datetime.utcnow(),
    )
    db.add(run)
    db.flush()

    if payload.case_records:
        for rec in payload.case_records:
            db.add(
                UiCaseExecRecord(
                    run_id=run.id,
                    case_name=rec.case_name,
                    module_name=rec.module_name,
                    engine_type=rec.engine_type,
                    status=rec.status,
                    retry_count=rec.retry_count,
                    duration_ms=rec.duration_ms,
                    error_category=rec.error_category,
                    error_message=rec.error_message,
                    step_snapshots=rec.step_snapshots,
                    ai_token_usage=rec.ai_token_usage,
                    replay_rel_path=rec.replay_rel_path,
                )
            )
    elif payload.replay_index:
        for item in payload.replay_index.values():
            db.add(
                UiCaseExecRecord(
                    run_id=run.id,
                    case_name=item.get("name", ""),
                    module_name=item.get("module", ""),
                    engine_type="YAML" if "yaml" in str(item.get("engine", "")).lower() else "PW",
                    status=str(item.get("status", "PASSED")).upper(),
                    duration_ms=int(item.get("durationMs") or 0),
                    error_category=item.get("failureCategory", ""),
                    error_message=item.get("failureMessage", ""),
                    replay_rel_path=item.get("dataUrl", ""),
                )
            )

    attach_run_and_rollup_plan(
        db,
        project=proj,
        run=run,
        plan_key=effective_plan_key,
        plan_name=payload.plan_name or report_name,
        version=ver,
        repo=repo,
        replay_index=payload.replay_index,
        replay_data=payload.replay_data,
        case_records=[c.model_dump() for c in payload.case_records] if payload.case_records else None,
        source_ref=payload.source_ref,
    )

    db.add(
        DeliveryArtifact(
            project_id=proj.id,
            version_id=ver.id if ver else None,
            ui_run_id=run.id,
            artifact_type="UI_REPORT",
            render_mode="ALLURE_IFRAME",
            title=report_name,
            producer_name=payload.runner_node or "e2e-sdk-reporter",
            entry_url=report_url,
            summary_json=final_summary,
            review_status="PENDING",
        )
    )
    # Auto-record sdk.report_generated telemetry if summary_json embeds SDK telemetry snapshot
    tel = (final_summary or {}).get("telemetry")
    if isinstance(tel, dict):
        rep_ev_id = f"sdk-ui-run-report-{payload.run_key}"
        if not db.scalar(select(TelemetryEvent.id).where(TelemetryEvent.event_id == rep_ev_id)):
            perf = tel.get("performance") or {}
            cost = tel.get("cost") or {}
            db.add(
                TelemetryEvent(
                    event_id=rep_ev_id,
                    project_id=proj.id,
                    version_id=ver.id if ver else None,
                    event_name="sdk.report_generated",
                    source="SDK",
                    producer_name=payload.runner_node or "@company/e2e-sdk",
                    trace_id=payload.run_key,
                    dimensions={
                        "repo_key": payload.repo_key or payload.project_key,
                        "run_key": payload.run_key,
                        "trigger_type": payload.trigger_type,
                        "env_name": payload.env_name,
                    },
                    metrics={
                        "total_ms": int(perf.get("reportTotalMs") or 0),
                        "translate_ms": int(perf.get("translateMs") or 0),
                        "diagnose_ms": int(perf.get("diagnoseMs") or 0),
                        "total_cases": total,
                        "failed_cases": failed,
                        "total_tokens": int(cost.get("totalTokens") or 0),
                        "estimated_cost_cny": float(cost.get("estimatedCostCny") or 0.0),
                    },
                    occurred_at=datetime.utcnow(),
                )
            )
    db.commit()
    db.refresh(run)
    recompute_project_metrics(db, proj.id)
    db.refresh(run)
    return UiExecutionRunOut.model_validate(run)


@router.post("/telemetry/events")
def ingest_telemetry_events(
    payload: TelemetryEventInput | list[TelemetryEventInput],
    db: Session = Depends(get_db),
):
    """供外部 Agent 平台 / SDK / CI 单条或批量上报过程埋点事件（按 event_id 幂等去重）。"""
    items = payload if isinstance(payload, list) else [payload]
    inserted = 0
    skipped = 0
    touched_projects: set[str] = set()

    for item in items:
        if db.scalar(
            select(TelemetryEvent.id).where(TelemetryEvent.event_id == item.event_id)
        ):
            skipped += 1
            continue
        proj, ver = _resolve_project_and_version(db, item.project_key, item.version_name)
        db.add(
            TelemetryEvent(
                event_id=item.event_id,
                project_id=proj.id,
                version_id=ver.id if ver else None,
                event_name=item.event_name,
                source=item.source,
                producer_name=item.producer_name,
                trace_id=item.trace_id,
                dimensions=item.dimensions,
                metrics=item.metrics,
                occurred_at=item.occurred_at or datetime.utcnow(),
            )
        )
        inserted += 1
        touched_projects.add(proj.id)

    db.commit()
    for pid in touched_projects:
        recompute_project_metrics(db, pid)
    return {"inserted": inserted, "skipped_duplicate": skipped}
