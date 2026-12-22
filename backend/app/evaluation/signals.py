"""Unified quality signal table (质量表) ingestion & automated code/Agent evaluation pipeline."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.evaluation.models import EvalAnnotation, EvalFact, EvalJob, EvalQualitySignal
from app.evaluation.storage import (
    annotation_row_to_dict,
    ingest_facts,
    job_row_to_dict,
    publish_snapshot,
)
from app.evaluation.types import (
    BADCASE_CAUSES,
    COLLECTOR_VERSION,
    RULE_VERSION,
    FactIn,
    QualitySignalItemIn,
    format_iso_utc,
    parse_iso_utc,
    utcnow_naive,
    validate_annotation_value,
)


def signal_row_to_dict(row: EvalQualitySignal) -> dict[str, Any]:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "signal_uid": row.signal_uid,
        "signal_type": row.signal_type,
        "source": row.source,
        "workitem_id": row.workitem_id,
        "target_kind": row.target_kind,
        "target_id": row.target_id,
        "eval_mode": row.eval_mode,
        "status": row.status,
        "operator": row.operator,
        "operator_source": row.operator_source,
        "payload": dict(row.payload_json or {}),
        "result": dict(row.result_json or {}),
        "job_id": row.job_id,
        "snapshot_id": row.snapshot_id,
        "occurred_at": format_iso_utc(row.occurred_at),
        "created_at": format_iso_utc(row.created_at),
        "evaluated_at": format_iso_utc(row.evaluated_at),
    }


def _next_fact_version(db: Session, project_id: str, kind: str, object_id: str) -> int:
    max_ver = db.scalar(
        select(func.max(EvalFact.version)).where(
            EvalFact.project_id == project_id,
            EvalFact.kind == kind,
            EvalFact.object_id == object_id,
        )
    )
    return int(max_ver or 0) + 1


def _upsert_annotation_direct(
    db: Session,
    *,
    project_id: str,
    kind: str,
    object_id: str,
    field: str,
    value: Any,
    operator: str,
    operator_source: str,
    reason: str = "",
    evidence: list[str] | None = None,
    version: int | None = None,
    expected_revision: int | None = None,
) -> EvalAnnotation:
    validated_val = validate_annotation_value(kind, field, value)

    if version is None:
        target_fact = db.scalar(
            select(EvalFact)
            .where(
                EvalFact.project_id == project_id,
                EvalFact.kind == kind,
                EvalFact.object_id == object_id,
                EvalFact.is_active == True,  # noqa: E712
            )
            .order_by(EvalFact.version.desc())
            .limit(1)
        )
        target_version = int(target_fact.version) if target_fact else 1
    else:
        target_fact = db.scalar(
            select(EvalFact).where(
                EvalFact.project_id == project_id,
                EvalFact.kind == kind,
                EvalFact.object_id == object_id,
                EvalFact.version == version,
            )
        )
        target_version = int(version)

    prev_ann = db.scalar(
        select(EvalAnnotation)
        .where(
            EvalAnnotation.project_id == project_id,
            EvalAnnotation.kind == kind,
            EvalAnnotation.object_id == object_id,
            EvalAnnotation.target_version == target_version,
            EvalAnnotation.field == field,
        )
        .order_by(EvalAnnotation.revision.desc())
        .limit(1)
    )
    current_rev = int(prev_ann.revision) if prev_ann else 0
    if expected_revision is not None and current_rev != expected_revision:
        raise HTTPException(
            status_code=409,
            detail=f"标注版本冲突（当前版本为 {current_rev}，提交期望为 {expected_revision}），请刷新后再提交",
        )

    if prev_ann is not None:
        prev_val = (prev_ann.new_value_json or {}).get("value")
    elif target_fact is not None:
        fdata = target_fact.data_json or {}
        prev_val = fdata.get("exemption_approved") if (kind == "case" and field == "exempt") else fdata.get(field)
    else:
        prev_val = None

    ann = EvalAnnotation(
        project_id=project_id,
        kind=kind,
        object_id=object_id,
        target_version=target_version,
        field=field,
        revision=current_rev + 1,
        previous_value_json={"value": prev_val},
        new_value_json={"value": validated_val},
        operator=(operator or "匿名审核人").strip(),
        operator_source=operator_source,
        reason=(reason or "").strip(),
        evidence_json=list(evidence or []),
        supersedes_id=prev_ann.id if prev_ann else None,
    )
    db.add(ann)
    db.flush()
    return ann


def _materialize_single_signal(
    db: Session,
    project_id: str,
    sig: EvalQualitySignal,
) -> dict[str, Any]:
    """
    Deterministic code evaluator converting one quality-table signal into structured
    versioned facts and/or append-only human annotations.
    """
    payload = dict(sig.payload_json or {})
    occ_iso = format_iso_utc(sig.occurred_at) or format_iso_utc(utcnow_naive()) or "2026-01-01T00:00:00Z"
    facts_to_ingest: list[FactIn] = []
    created_annotations: list[dict[str, Any]] = []

    if sig.signal_type == "platform_review":
        t_kind = (sig.target_kind or "workitem").strip().lower()
        t_id = (sig.target_id or sig.workitem_id or "").strip()
        if not t_id:
            raise ValueError("platform_review 必须提供 target_id 或 workitem_id")

        reason = str(payload.get("reason") or "")
        evidence = list(payload.get("evidence") or [])
        expected_rev = payload.get("expected_revision")
        target_ver = payload.get("version")

        # Support batch field updates or single field/value or workitem quick review actions
        updates: list[tuple[str, str, str, Any]] = []
        if payload.get("field") and "value" in payload:
            updates.append((t_kind, t_id, str(payload["field"]), payload["value"]))
        if payload.get("eval_state"):
            updates.append(("workitem", sig.workitem_id or t_id, "eval_state", payload["eval_state"]))
        if payload.get("cause"):
            cause_val = str(payload["cause"]).strip().upper()
            if cause_val not in BADCASE_CAUSES:
                raise ValueError(f"无效的归因分类: {cause_val}")
            if t_kind == "badcase":
                updates.append(("badcase", t_id, "cause", cause_val))
            else:
                wi_id = sig.workitem_id or t_id
                updates.append(("workitem", wi_id, "cause", cause_val))
                # Also override linked active badcase facts under this workitem so dashboard Badcase charts update immediately!
                linked_badcases = db.scalars(
                    select(EvalFact).where(
                        EvalFact.project_id == project_id,
                        EvalFact.kind == "badcase",
                        EvalFact.workitem_id == wi_id,
                        EvalFact.is_active == True,  # noqa: E712
                    )
                ).all()
                for bc in linked_badcases:
                    updates.append(("badcase", bc.object_id, "cause", cause_val))
        if isinstance(payload.get("misjudged"), bool):
            updates.append(("workitem", sig.workitem_id or t_id, "misjudged", payload["misjudged"]))
            if payload["misjudged"] and not payload.get("eval_state"):
                updates.append(("workitem", sig.workitem_id or t_id, "eval_state", "已标误判待重算"))

        if not updates:
            raise ValueError("platform_review 缺少可写入的评审字段（如 eval_state / cause / field+value）")

        seen_pairs: set[tuple[str, str, str]] = set()
        for u_kind, u_id, u_field, u_val in updates:
            if (u_kind, u_id, u_field) in seen_pairs:
                continue
            seen_pairs.add((u_kind, u_id, u_field))
            ann = _upsert_annotation_direct(
                db,
                project_id=project_id,
                kind=u_kind,
                object_id=u_id,
                field=u_field,
                value=u_val,
                operator=sig.operator,
                operator_source=sig.operator_source,
                reason=reason,
                evidence=evidence,
                version=int(target_ver) if (target_ver is not None and u_kind == t_kind and u_id == t_id) else None,
                expected_revision=int(expected_rev) if (expected_rev is not None and u_kind == t_kind and u_id == t_id) else None,
            )
            created_annotations.append(annotation_row_to_dict(ann))

    elif sig.signal_type == "stage_timing":
        stages = payload.get("stages")
        if not isinstance(stages, list):
            stages = [payload]
        wi_id = sig.workitem_id or str(payload.get("workitem_id") or "")
        agent = str(payload.get("agent") or "")
        product_id = str(payload.get("product_id") or "")
        for idx, st in enumerate(stages):
            if not isinstance(st, dict):
                continue
            s_key = str(st.get("stage_key") or "").strip()
            s_label = str(st.get("stage_label") or s_key).strip()
            dur_ms = st.get("duration_ms")
            if not s_key or dur_ms is None:
                continue
            oid = f"stage:{wi_id or sig.signal_uid}:{s_key}:{idx}"
            facts_to_ingest.append(
                FactIn(
                    kind="stage_span",
                    object_id=oid,
                    version=_next_fact_version(db, project_id, "stage_span", oid),
                    occurred_at=str(st.get("occurred_at") or occ_iso),
                    source=sig.source or "stage_timing_api",
                    title=s_label[:300],
                    workitem_id=wi_id,
                    product_id=str(st.get("product_id") or product_id),
                    agent=str(st.get("agent") or agent),
                    stage=s_key,
                    status=str(st.get("status") or "SUCCEEDED"),
                    duration_ms=max(0, int(dur_ms)),
                    data={
                        "stage_key": s_key,
                        "stage_label": s_label,
                        "start_ms": max(0, int(st.get("start_ms") or 0)),
                        "duration_ms": max(0, int(dur_ms)),
                        "model": str(st.get("model") or ""),
                    },
                )
            )

    elif sig.signal_type == "metric_supplement":
        mtype = str(payload.get("metric_type") or "").strip().lower()
        product_id = str(payload.get("product_id") or "")
        product_name = str(payload.get("product_name") or product_id or "默认产品线")

        if mtype == "feishu_tag_recall":
            ver_name = str(payload.get("version_name") or payload.get("iteration") or "current")
            oid = f"feishu-tag:{product_id or 'all'}:{ver_name}"
            facts_to_ingest.append(
                FactIn(
                    kind="feishu_tag_metric",
                    object_id=oid,
                    version=_next_fact_version(db, project_id, "feishu_tag_metric", oid),
                    occurred_at=occ_iso,
                    source=sig.source or "feishu_tag_sync",
                    title=f"{product_name} · 飞书标签缺陷聚合 ({ver_name})"[:300],
                    product_id=product_id,
                    iteration=ver_name,
                    data={
                        "product_name": product_name,
                        "version_name": ver_name,
                        "tag_name": str(payload.get("tag_name") or "自动化拦截"),
                        "total_process_defects": max(0, int(payload.get("total_process_defects") or 0)),
                        "auto_intercepted_defects": max(0, int(payload.get("auto_intercepted_defects") or 0)),
                        "gap": str(payload.get("gap") or ""),
                    },
                )
            )
        elif mtype == "manual_gen_adoption":
            wi_id = sig.workitem_id or str(payload.get("workitem_id") or sig.target_id or sig.signal_uid)
            oid = f"manual-gen:{wi_id}"
            facts_to_ingest.append(
                FactIn(
                    kind="manual_gen_output",
                    object_id=oid,
                    version=_next_fact_version(db, project_id, "manual_gen_output", oid),
                    occurred_at=occ_iso,
                    source=sig.source or "manual_supplement",
                    title=str(payload.get("title") or f"手工用例生成评估 {wi_id}")[:300],
                    workitem_id=wi_id,
                    product_id=product_id,
                    requirement_id=str(payload.get("requirement_id") or ""),
                    agent=str(payload.get("agent") or "manual-case-gen-agent"),
                    data={
                        "generated_cases": max(0, int(payload.get("generated_cases") or 0)),
                        "adopted_cases": max(0, int(payload.get("adopted_cases") or 0)),
                        "traced_cases": max(0, int(payload.get("traced_cases") or 0)),
                    },
                )
            )
        elif mtype == "product_coverage":
            pid_obj = product_id or sig.target_id or sig.signal_uid
            facts_to_ingest.append(
                FactIn(
                    kind="product",
                    object_id=pid_obj,
                    version=_next_fact_version(db, project_id, "product", pid_obj),
                    occurred_at=occ_iso,
                    source=sig.source or "manual_supplement",
                    title=product_name[:300],
                    product_id=pid_obj,
                    data={
                        "eligible": bool(payload.get("eligible", True)),
                        "connected": bool(payload.get("connected", True)),
                        "gap": str(payload.get("gap") or ""),
                    },
                )
            )
            facts_to_ingest.append(
                FactIn(
                    kind="ledger",
                    object_id=f"ledger-product-{project_id[:8]}",
                    version=_next_fact_version(db, project_id, "ledger", f"ledger-product-{project_id[:8]}"),
                    occurred_at=occ_iso,
                    source=sig.source or "manual_supplement",
                    title="应接入产品台账",
                    data={"entity": "product", "complete": True},
                )
            )
        elif mtype == "requirement_coverage":
            rid = str(payload.get("requirement_id") or sig.target_id or sig.signal_uid)
            facts_to_ingest.append(
                FactIn(
                    kind="requirement",
                    object_id=rid,
                    version=_next_fact_version(db, project_id, "requirement", rid),
                    occurred_at=occ_iso,
                    source=sig.source or "manual_supplement",
                    title=str(payload.get("title") or rid)[:300],
                    product_id=product_id,
                    requirement_id=rid,
                    agent=str(payload.get("agent") or ""),
                    data={
                        "core": bool(payload.get("core", True)),
                        "validated": bool(payload.get("validated", True)),
                        "attempt_ids": list(payload.get("attempt_ids") or []),
                    },
                )
            )
            facts_to_ingest.append(
                FactIn(
                    kind="ledger",
                    object_id=f"ledger-req-{project_id[:8]}",
                    version=_next_fact_version(db, project_id, "ledger", f"ledger-req-{project_id[:8]}"),
                    occurred_at=occ_iso,
                    source=sig.source or "manual_supplement",
                    title="核心需求台账",
                    data={"entity": "requirement", "complete": True},
                )
            )
        elif isinstance(payload.get("facts"), list):
            for raw_f in payload["facts"]:
                if isinstance(raw_f, dict):
                    raw_copy = dict(raw_f)
                    raw_copy.setdefault("occurred_at", occ_iso)
                    raw_copy.setdefault("source", sig.source or "manual_supplement")
                    facts_to_ingest.append(FactIn.model_validate(raw_copy))
        else:
            # Generic extensible supplement: store as structured ledger/supplement fact
            oid = sig.target_id or f"supplement:{sig.signal_uid}"
            facts_to_ingest.append(
                FactIn(
                    kind="ledger",
                    object_id=oid,
                    version=_next_fact_version(db, project_id, "ledger", oid),
                    occurred_at=occ_iso,
                    source=sig.source or "manual_supplement",
                    title=str(payload.get("title") or f"补充指标 {mtype or oid}")[:300],
                    product_id=product_id,
                    workitem_id=sig.workitem_id,
                    data={"entity": mtype or "custom", "complete": True, **payload},
                )
            )

    elif sig.signal_type == "workitem_dialogue":
        wi_id = sig.workitem_id or sig.target_id
        if not wi_id:
            raise ValueError("workitem_dialogue 必须提供 workitem_id")
        modified_cases = list(payload.get("modified_cases") or [])
        data_changes = list(payload.get("data_changes") or [])
        reply_summary = str(payload.get("summary") or payload.get("reply_summary") or "工单用户回复触发自动评估")
        agent = str(payload.get("agent") or "")
        product_id = str(payload.get("product_id") or "")

        # 1. Record structured dialogue_change fact for traceability in Drawer
        dc_oid = f"dlg:{wi_id}:{sig.signal_uid[:20]}"
        facts_to_ingest.append(
            FactIn(
                kind="dialogue_change",
                object_id=dc_oid,
                version=_next_fact_version(db, project_id, "dialogue_change", dc_oid),
                occurred_at=occ_iso,
                source=sig.source or "agentops_dialogue",
                title=reply_summary[:300],
                workitem_id=wi_id,
                product_id=product_id,
                agent=agent,
                data={
                    "summary": reply_summary,
                    "modified_cases": modified_cases,
                    "data_changes": data_changes,
                    "operator": sig.operator,
                },
            )
        )

        # 2. Automatically translate user dialogue case modifications into versioned facts so metrics compute directly!
        for mc in modified_cases:
            if not isinstance(mc, dict):
                continue
            cid = str(mc.get("case_id") or "").strip()
            if not cid:
                continue
            existing_case = db.scalar(
                select(EvalFact)
                .where(
                    EvalFact.project_id == project_id,
                    EvalFact.kind == "case",
                    EvalFact.object_id == cid,
                    EvalFact.is_active == True,  # noqa: E712
                )
                .order_by(EvalFact.version.desc())
                .limit(1)
            )
            base_data = dict(existing_case.data_json or {}) if existing_case else {"source_id": cid, "scope": "IN_SCOPE"}
            if mc.get("scope"):
                base_data["scope"] = str(mc["scope"]).upper()
            if isinstance(mc.get("merged"), bool):
                base_data["merged"] = mc["merged"]
                if mc["merged"]:
                    base_data.setdefault("branch", "master")
                    base_data.setdefault("delivery_confirmed", True)
            if isinstance(mc.get("exempt"), bool):
                base_data["exemption_approved"] = mc["exempt"]
            if mc.get("data_changes"):
                base_data["dialogue_data_changes"] = mc["data_changes"]
            if mc.get("input_version"):
                base_data["input_version"] = str(mc["input_version"])

            facts_to_ingest.append(
                FactIn(
                    kind="case",
                    object_id=cid,
                    version=_next_fact_version(db, project_id, "case", cid),
                    occurred_at=occ_iso,
                    source=sig.source or "agentops_dialogue",
                    title=str(mc.get("title") or (existing_case.title if existing_case else cid))[:300],
                    workitem_id=wi_id,
                    batch_id=existing_case.batch_id if existing_case else f"batch-{wi_id}",
                    product_id=existing_case.product_id if existing_case else product_id,
                    module=existing_case.module if existing_case else "",
                    requirement_id=existing_case.requirement_id if existing_case else "",
                    agent=existing_case.agent if existing_case else agent,
                    data=base_data,
                )
            )

            # If user dialogue validated a pending problem & released for R2
            if mc.get("validated_problem_id"):
                pid_prob = str(mc["validated_problem_id"])
                rel_id = f"rel-dlg-{wi_id}-{cid}"
                facts_to_ingest.append(
                    FactIn(
                        kind="problem",
                        object_id=pid_prob,
                        version=_next_fact_version(db, project_id, "problem", pid_prob),
                        occurred_at=occ_iso,
                        source=sig.source or "agentops_dialogue",
                        title=f"用户回复补齐问题 {pid_prob}"[:300],
                        workitem_id=wi_id,
                        product_id=product_id,
                        data={
                            "case_ids": [cid],
                            "round": int(mc.get("round") or 1),
                            "required": True,
                            "validated": True,
                            "validation_reason": reply_summary[:200],
                        },
                    )
                )
                facts_to_ingest.append(
                    FactIn(
                        kind="release",
                        object_id=rel_id,
                        version=_next_fact_version(db, project_id, "release", rel_id),
                        occurred_at=occ_iso,
                        source=sig.source or "agentops_dialogue",
                        title=f"对话确认放行 {cid}"[:300],
                        workitem_id=wi_id,
                        product_id=product_id,
                        data={
                            "case_id": cid,
                            "problem_ids": [pid_prob],
                            "confirmed": True,
                            "input_version": str(mc.get("input_version") or "v2"),
                            "release_id": rel_id,
                        },
                    )
                )

            # If user dialogue includes a rerun pass/fail result
            if isinstance(mc.get("passed"), bool):
                att_id = f"att-dlg-{wi_id}-{cid}-{sig.signal_uid[:8]}"
                test_id = str(mc.get("test_id") or f"auto-{cid}")
                req_tests = base_data.get("required_tests") or []
                cps = []
                for rt in req_tests:
                    if isinstance(rt, dict) and str(rt.get("test_id")) == test_id:
                        cps = list(rt.get("checkpoints") or [])
                facts_to_ingest.append(
                    FactIn(
                        kind="attempt",
                        object_id=att_id,
                        version=1,
                        occurred_at=occ_iso,
                        source=sig.source or "agentops_dialogue",
                        title=f"对话更新后执行 {cid}"[:300],
                        workitem_id=wi_id,
                        batch_id=existing_case.batch_id if existing_case else f"batch-{wi_id}",
                        product_id=existing_case.product_id if existing_case else product_id,
                        agent=existing_case.agent if existing_case else agent,
                        status="PASSED" if mc["passed"] else "FAILED",
                        data={
                            "test_id": test_id,
                            "attempt_no": int(mc.get("attempt_no") or 2),
                            "result": "PASSED" if mc["passed"] else "FAILED",
                            "healed": bool(mc.get("healed", False)),
                            "links": [
                                {
                                    "case_id": cid,
                                    "passed_checks": cps if mc["passed"] else [],
                                    "input_version": str(mc.get("input_version") or base_data.get("input_version") or "v2"),
                                }
                            ],
                        },
                    )
                )

    ingest_res = ingest_facts(db, project_id, facts_to_ingest) if facts_to_ingest else {
        "inserted": 0,
        "updated_versions": 0,
        "skipped_duplicate": 0,
        "conflicts": [],
    }
    return {
        "facts_ingest": ingest_res,
        "annotations_created": len(created_annotations),
        "annotations": created_annotations,
    }


def evaluate_quality_signals(
    db: Session,
    project_id: str,
    *,
    signal_ids: list[str] | None = None,
    eval_mode: str = "code",
    job_id: str | None = None,
) -> dict[str, Any]:
    """
    Evaluate pending signals in the quality table (tp_eval_quality_signal),
    materialize derived facts/annotations, and publish a fresh immutable snapshot.
    """
    q = select(EvalQualitySignal).where(EvalQualitySignal.project_id == project_id)
    if signal_ids:
        q = q.where(EvalQualitySignal.id.in_(signal_ids))
    else:
        q = q.where(EvalQualitySignal.status.in_(["pending_eval", "dispatched_to_agent"]))

    rows = db.scalars(q.order_by(EvalQualitySignal.created_at.asc())).all()
    evaluated_count = 0
    failed_count = 0
    results: list[dict[str, Any]] = []

    for row in rows:
        try:
            res = _materialize_single_signal(db, project_id, row)
            row.status = "evaluated"
            row.evaluated_at = utcnow_naive()
            row.job_id = job_id
            row.result_json = {
                **res,
                "evaluated_by": "evaluator_agent_fallback_code" if eval_mode == "agent" else "deterministic_code",
            }
            evaluated_count += 1
            results.append({"signal_id": row.id, "status": "evaluated", **res})
        except HTTPException:
            raise
        except Exception as exc:
            row.status = "failed"
            row.result_json = {"error": str(exc)[:500]}
            failed_count += 1
            results.append({"signal_id": row.id, "status": "failed", "error": str(exc)[:500]})

    db.commit()

    snapshot_id: str | None = None
    if evaluated_count > 0:
        snap = publish_snapshot(db, project_id, job_id=job_id)
        snapshot_id = snap.id
        for row in rows:
            if row.status == "evaluated":
                row.snapshot_id = snap.id
        db.commit()

    return {
        "evaluated": evaluated_count,
        "failed": failed_count,
        "snapshot_id": snapshot_id,
        "results": results,
    }


def ingest_quality_signals(
    db: Session,
    project_id: str,
    signals: list[QualitySignalItemIn],
    *,
    eval_mode: str = "code",
    auto_evaluate: bool = True,
    operator_source: str = "SELF_REPORTED",
    default_operator: str = "system",
    inline_worker: bool = True,
) -> dict[str, Any]:
    """
    Unified generic ingestion entry point into the quality table (tp_eval_quality_signal).
    Used by:
      1. Missing / supplementary metric reporting
      2. Company-specific pluggable execution stage timing reporting
      3. AgentOps workitem user-dialogue case/data change reporting
      4. Platform UI human review & tagging actions
    """
    now = utcnow_naive()
    created_rows: list[EvalQualitySignal] = []
    skipped_duplicates = 0

    for idx, item in enumerate(signals):
        occ_dt = parse_iso_utc(item.occurred_at) if item.occurred_at else now
        if item.signal_uid and item.signal_uid.strip():
            uid = item.signal_uid.strip()
        else:
            raw_sig = json.dumps(
                {
                    "type": item.signal_type,
                    "source": item.source,
                    "wi": item.workitem_id,
                    "tk": item.target_kind,
                    "tid": item.target_id,
                    "payload": item.payload,
                    "ts": format_iso_utc(now),
                    "idx": idx,
                },
                sort_keys=True,
                ensure_ascii=False,
            )
            uid = f"sig-{hashlib.sha256(raw_sig.encode('utf-8')).hexdigest()[:24]}"

        existing = db.scalar(
            select(EvalQualitySignal).where(
                EvalQualitySignal.project_id == project_id,
                EvalQualitySignal.signal_uid == uid,
            )
        )
        if existing is not None:
            skipped_duplicates += 1
            continue

        row_payload = dict(item.payload or {})
        if item.reason and "reason" not in row_payload:
            row_payload["reason"] = item.reason
        if item.evidence and "evidence" not in row_payload:
            row_payload["evidence"] = list(item.evidence)

        row = EvalQualitySignal(
            project_id=project_id,
            signal_uid=uid,
            signal_type=item.signal_type,
            source=item.source,
            workitem_id=item.workitem_id,
            target_kind=item.target_kind,
            target_id=item.target_id or item.workitem_id,
            eval_mode=eval_mode,
            status="pending_eval" if eval_mode == "code" else "dispatched_to_agent",
            operator=(item.operator or default_operator or "system").strip(),
            operator_source=operator_source,
            payload_json=row_payload,
            occurred_at=occ_dt or now,
        )
        db.add(row)
        db.flush()
        created_rows.append(row)

    job: EvalJob | None = None
    eval_summary: dict[str, Any] = {"evaluated": 0, "failed": 0, "snapshot_id": None}

    if created_rows and auto_evaluate:
        job = EvalJob(
            project_id=project_id,
            mode="evaluate_signals",
            trigger="quality_signal",
            status="queued",
            progress=0,
            collector_version=COLLECTOR_VERSION,
            rule_version=RULE_VERSION,
            output_json={
                "signal_ids": [r.id for r in created_rows],
                "eval_mode": eval_mode,
            },
        )
        db.add(job)
        db.commit()
        db.refresh(job)

        if eval_mode == "code" and inline_worker:
            job.status = "running"
            job.started_at = utcnow_naive()
            job.progress = 30
            db.commit()

            eval_summary = evaluate_quality_signals(
                db,
                project_id,
                signal_ids=[r.id for r in created_rows],
                eval_mode=eval_mode,
                job_id=job.id,
            )
            job.snapshot_id = eval_summary.get("snapshot_id")
            job.progress = 100
            job.status = "partial" if eval_summary.get("failed") else "succeeded"
            job.finished_at = utcnow_naive()
            job.output_json = {**(job.output_json or {}), **eval_summary}
            db.commit()
            db.refresh(job)
    else:
        db.commit()

    for r in created_rows:
        db.refresh(r)

    return {
        "project_id": project_id,
        "accepted": len(created_rows),
        "skipped_duplicate": skipped_duplicates,
        "eval_mode": eval_mode,
        "snapshot_id": eval_summary.get("snapshot_id"),
        "evaluated": eval_summary.get("evaluated", 0),
        "failed": eval_summary.get("failed", 0),
        "job": job_row_to_dict(job) if job else None,
        "signals": [signal_row_to_dict(r) for r in created_rows],
    }


def list_quality_signals(
    db: Session,
    project_id: str,
    *,
    signal_type: str | None = None,
    status: str | None = None,
    workitem_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    q = select(EvalQualitySignal).where(EvalQualitySignal.project_id == project_id)
    if signal_type:
        q = q.where(EvalQualitySignal.signal_type == signal_type)
    if status:
        q = q.where(EvalQualitySignal.status == status)
    if workitem_id:
        q = q.where(EvalQualitySignal.workitem_id == workitem_id)

    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    page = max(1, int(page))
    page_size = max(1, min(200, int(page_size)))
    rows = db.scalars(
        q.order_by(EvalQualitySignal.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [signal_row_to_dict(r) for r in rows],
        "total": int(total),
        "page": page,
        "page_size": page_size,
    }
