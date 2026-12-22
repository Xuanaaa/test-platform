"""Versioned fact storage, immutable snapshot engine, drill-down queries, and human annotations."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import hashlib
import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.evaluation.business import compute_business
from app.evaluation.generation import compute_generation
from app.evaluation.models import (
    EvalAnnotation,
    EvalFact,
    EvalFactConflict,
    EvalJob,
    EvalMetricConfig,
    EvalQualitySignal,
    EvalSnapshot,
    EvalSnapshotMember,
    EvalSnapshotView,
)
from app.evaluation.observability import (
    build_flattened_workitems,
    build_observability_payload,
    build_workitem_detail_payload,
)
from app.evaluation.types import (
    COLLECTOR_VERSION,
    DEFAULT_METRIC_DEFINITIONS,
    RULE_VERSION,
    AnnotationIn,
    FactIn,
    MetricConfigItemIn,
    fact_content_hash,
    format_iso_utc,
    parse_iso_utc,
    utcnow_naive,
    validate_annotation_value,
)
from app.models import MetricDefinition, ProcessRecord

FILTER_KEYS: tuple[str, ...] = (
    "product_id",
    "module",
    "iteration",
    "requirement_id",
    "workitem_id",
    "batch_id",
    "agent",
    "model",
    "from_date",
    "to_date",
)


def fact_row_to_dict(row: EvalFact) -> dict[str, Any]:
    return {
        "kind": row.kind,
        "object_id": row.object_id,
        "version": row.version,
        "occurred_at": format_iso_utc(row.occurred_at) or "",
        "source": row.source,
        "title": row.title,
        "workspace_id": row.workspace_id,
        "workitem_id": row.workitem_id,
        "batch_id": row.batch_id,
        "dispatch_id": row.dispatch_id,
        "product_id": row.product_id,
        "module": row.module,
        "iteration": row.iteration,
        "requirement_id": row.requirement_id,
        "agent": row.agent,
        "agent_version": row.agent_version,
        "trace_id": row.trace_id,
        "stage": row.stage,
        "action": row.action,
        "status": row.status,
        "duration_ms": row.duration_ms,
        "evidence": list(row.evidence_json or []),
        "data": dict(row.data_json or {}),
    }


def annotation_row_to_dict(row: EvalAnnotation) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "object_id": row.object_id,
        "version": row.target_version,
        "field": row.field,
        "revision": row.revision,
        "previous": (row.previous_value_json or {}).get("value"),
        "value": (row.new_value_json or {}).get("value"),
        "operator": row.operator,
        "operator_source": row.operator_source,
        "reason": row.reason,
        "evidence": list(row.evidence_json or []),
        "created_at": format_iso_utc(row.created_at),
    }


def job_row_to_dict(row: EvalJob) -> dict[str, Any]:
    return {
        "id": row.id,
        "parent_id": row.parent_id,
        "mode": row.mode,
        "project_id": row.project_id,
        "workspace_id": row.workspace_id,
        "workitem_id": row.workitem_id,
        "scene": row.scene,
        "trigger": row.trigger,
        "status": row.status,
        "progress": row.progress,
        "input_version": row.input_version,
        "collector_version": row.collector_version,
        "rule_version": row.rule_version,
        "created_at": format_iso_utc(row.created_at),
        "started_at": format_iso_utc(row.started_at),
        "finished_at": format_iso_utc(row.finished_at),
        "error": row.error,
        "retries": row.retries,
        "snapshot_id": row.snapshot_id,
        "output": dict(row.output_json or {}),
    }


def ensure_metric_configs(db: Session, project_id: str) -> list[EvalMetricConfig]:
    existing = db.scalars(
        select(EvalMetricConfig)
        .where(EvalMetricConfig.project_id == project_id)
        .order_by(EvalMetricConfig.position.asc())
    ).all()
    existing_codes = {c.code for c in existing}
    added = False
    for item in DEFAULT_METRIC_DEFINITIONS:
        if item["code"] not in existing_codes:
            db.add(
                EvalMetricConfig(
                    project_id=project_id,
                    code=item["code"],
                    name=item["name"],
                    unit=item["unit"],
                    group=item["group"],
                    position=item["position"],
                    dimensions_json=list(item["dimensions"]),
                    target=item["target"],
                    enabled=bool(item["enabled"]),
                )
            )
            added = True
        # Also mirror into shared tp_metric_definition catalog if absent
        mcode = f"eval_{item['code']}"
        if not db.get(MetricDefinition, mcode):
            db.add(
                MetricDefinition(
                    metric_code=mcode,
                    metric_name=item["name"],
                    category="EVALUATION",
                    agg_formula=f"backend_rule:{RULE_VERSION}:{item['code']}",
                    unit=item["unit"],
                    supported_dims=list(item["dimensions"]),
                    description=f"自动化效果评测指标（后端规则 {RULE_VERSION} 统一计算）",
                    enabled=bool(item["enabled"]),
                )
            )
            added = True
    if added:
        db.commit()
        existing = db.scalars(
            select(EvalMetricConfig)
            .where(EvalMetricConfig.project_id == project_id)
            .order_by(EvalMetricConfig.position.asc())
        ).all()
    return existing


def update_metric_configs(
    db: Session, project_id: str, items: list[MetricConfigItemIn]
) -> list[EvalMetricConfig]:
    existing = {c.code: c for c in ensure_metric_configs(db, project_id)}
    for item in items:
        if item.code not in existing:
            raise HTTPException(
                status_code=400,
                detail=f"指标编码 {item.code} 为只读系统规则，不允许新增未知编码",
            )
        cfg = existing[item.code]
        cfg.name = item.name
        cfg.unit = item.unit
        cfg.group = item.group
        cfg.position = item.position
        cfg.dimensions_json = list(item.dimensions)
        cfg.target = item.target
        cfg.enabled = item.enabled
    db.commit()
    return db.scalars(
        select(EvalMetricConfig)
        .where(EvalMetricConfig.project_id == project_id)
        .order_by(EvalMetricConfig.position.asc())
    ).all()


def metric_config_to_dict(cfg: EvalMetricConfig) -> dict[str, Any]:
    return {
        "code": cfg.code,
        "name": cfg.name,
        "unit": cfg.unit,
        "group": cfg.group,
        "position": cfg.position,
        "dimensions": list(cfg.dimensions_json or []),
        "target": cfg.target,
        "enabled": cfg.enabled,
    }


def ingest_facts(
    db: Session,
    project_id: str,
    facts: list[FactIn],
) -> dict[str, Any]:
    """
    Idempotent, versioned, out-of-order-safe ingestion of structured business facts.
    - Same (project_id, kind, object_id, version) & same hash -> skipped_duplicate.
    - Same (project_id, kind, object_id, version) & different hash -> quarantined in tp_eval_fact_conflict.
    - Higher version -> becomes active, links supersedes_id to prior active row.
    - Lower version arriving out-of-order -> stored as inactive historical version.
    """
    inserted = 0
    updated_versions = 0
    skipped_duplicate = 0
    conflicts: list[dict[str, Any]] = []

    for f_in in facts:
        f_dict = f_in.to_fact_dict()
        chash = fact_content_hash(f_dict)
        occ_dt = parse_iso_utc(f_in.occurred_at) or utcnow_naive()
        occ_date = occ_dt.date().isoformat()

        same_ver = db.scalar(
            select(EvalFact).where(
                EvalFact.project_id == project_id,
                EvalFact.kind == f_in.kind,
                EvalFact.object_id == f_in.object_id,
                EvalFact.version == f_in.version,
            )
        )
        if same_ver is not None:
            if same_ver.content_hash == chash:
                skipped_duplicate += 1
                continue
            # Conflict on same object + version -> quarantine, never silently overwrite!
            db.add(
                EvalFactConflict(
                    project_id=project_id,
                    kind=f_in.kind,
                    object_id=f_in.object_id,
                    version=f_in.version,
                    existing_hash=same_ver.content_hash,
                    incoming_hash=chash,
                    incoming_payload=f_dict,
                )
            )
            conflicts.append(
                {
                    "kind": f_in.kind,
                    "object_id": f_in.object_id,
                    "version": f_in.version,
                    "reason": "同版本事实内容冲突，已隔离待核验",
                }
            )
            continue

        # Check all existing versions for this (project_id, kind, object_id)
        existing_rows = db.scalars(
            select(EvalFact)
            .where(
                EvalFact.project_id == project_id,
                EvalFact.kind == f_in.kind,
                EvalFact.object_id == f_in.object_id,
            )
            .order_by(EvalFact.version.desc())
        ).all()

        max_ver = existing_rows[0].version if existing_rows else 0
        prev_active = next((r for r in existing_rows if r.is_active), None)
        make_active = f_in.version > max_ver

        if make_active and prev_active is not None:
            prev_active.is_active = False

        # Mirror lightweight, non-sensitive activity into tp_process_record under stage="EVAL_FACT"
        rec_uid = f"eval:{project_id[:12]}:{f_in.kind}:{hashlib.sha256(f_in.object_id.encode('utf-8')).hexdigest()[:20]}:v{f_in.version}"
        proc_row = db.scalar(select(ProcessRecord).where(ProcessRecord.record_uid == rec_uid))
        if proc_row is None:
            proc_row = ProcessRecord(
                record_uid=rec_uid,
                project_id=project_id,
                source_system=(f_in.source or "agentops").upper()[:64],
                actor_type="EVAL_FACT",
                actor_name=(f_in.agent or f_in.source or "evaluator")[:120],
                stage="EVAL_FACT",
                action_type=(f_in.action or f_in.kind).upper()[:64],
                domain_module=(f_in.module or "default")[:120],
                status=(f_in.status or "RECORDED").upper()[:32],
                summary=(f_in.title or f"{f_in.kind}:{f_in.object_id}")[:500],
                duration_ms=max(0, int(f_in.duration_ms or 0)),
                trace_id=(f_in.trace_id or "")[:128],
                external_ref_id=(f_in.workitem_id or f_in.object_id)[:128],
                extra_dims={
                    "eval_kind": f_in.kind,
                    "object_id": f_in.object_id,
                    "version": f_in.version,
                    "workitem_id": f_in.workitem_id,
                    "batch_id": f_in.batch_id,
                    "product_id": f_in.product_id,
                    "requirement_id": f_in.requirement_id,
                },
                extra_metrics={},
                raw_payload={},  # Never duplicate sensitive/raw payloads in wide table
                occurred_at=occ_dt,
                occurred_date=occ_date,
            )
            db.add(proc_row)
            db.flush()

        new_fact = EvalFact(
            project_id=project_id,
            kind=f_in.kind,
            object_id=f_in.object_id,
            version=f_in.version,
            is_active=make_active,
            content_hash=chash,
            process_record_id=proc_row.id,
            supersedes_id=prev_active.id if (make_active and prev_active) else None,
            source=f_in.source,
            title=f_in.title,
            workspace_id=f_in.workspace_id,
            workitem_id=f_in.workitem_id,
            batch_id=f_in.batch_id,
            dispatch_id=f_in.dispatch_id,
            product_id=f_in.product_id,
            module=f_in.module,
            iteration=f_in.iteration,
            requirement_id=f_in.requirement_id,
            agent=f_in.agent,
            agent_version=f_in.agent_version,
            trace_id=f_in.trace_id,
            stage=f_in.stage,
            action=f_in.action,
            status=f_in.status,
            duration_ms=f_in.duration_ms,
            occurred_at=occ_dt,
            occurred_date=occ_date,
            evidence_json=list(f_in.evidence),
            data_json=dict(f_in.data),
        )
        db.add(new_fact)
        db.flush()
        if existing_rows:
            updated_versions += 1
        else:
            inserted += 1

    db.commit()
    return {
        "inserted": inserted,
        "updated_versions": updated_versions,
        "skipped_duplicate": skipped_duplicate,
        "conflicts": conflicts,
    }


def normalize_filters(raw_filters: dict[str, Any] | None) -> tuple[dict[str, str], str]:
    clean: dict[str, str] = {}
    for k in FILTER_KEYS:
        v = (raw_filters or {}).get(k)
        if v is not None and str(v).strip():
            clean[k] = str(v).strip()
    if not clean:
        return {}, "all"
    canonical = json.dumps(clean, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    fid = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return clean, fid


def _build_facets(facts: list[dict[str, Any]]) -> dict[str, list[str]]:
    sets: dict[str, set[str]] = {
        "product_id": set(),
        "module": set(),
        "iteration": set(),
        "requirement_id": set(),
        "workitem_id": set(),
        "batch_id": set(),
        "agent": set(),
        "model": set(),
    }
    for f in facts:
        for k in ("product_id", "module", "iteration", "requirement_id", "workitem_id", "batch_id", "agent"):
            val = str(f.get(k) or "").strip()
            if val:
                sets[k].add(val)
        if f.get("kind") == "call":
            m = str((f.get("data") or {}).get("model") or "").strip()
            if m:
                sets["model"].add(m)
    return {k: sorted(v) for k, v in sets.items()}


def _apply_filters(
    facts: list[dict[str, Any]],
    filters: dict[str, str],
) -> tuple[list[dict[str, Any]], list[str]]:
    if not filters:
        return facts, []

    warnings: list[str] = []
    has_work_dim = any(filters.get(k) for k in ("workitem_id", "batch_id", "agent"))
    if has_work_dim:
        warnings.append(
            "当前按工单/批次/Agent 筛选，产品台账类指标（如产品覆盖率）不按单工单裁剪，已保留完整适用提示。"
        )
    if filters.get("model"):
        warnings.append("模型维度仅筛选模型调用及成本性能数据，不影响业务用例与缺陷分母。")

    from_date = filters.get("from_date")
    to_date = filters.get("to_date")

    result: list[dict[str, Any]] = []
    for f in facts:
        kind = f.get("kind")
        if kind == "ledger":
            # Keep ledger metadata intact unless filtered by incompatible product_id
            if filters.get("product_id") and f.get("product_id") and f["product_id"] != filters["product_id"]:
                continue
            result.append(f)
            continue

        # Product entities do not carry workitem/batch/agent; keep full eligible product set when only those are set
        if kind == "product" and has_work_dim and not filters.get("product_id"):
            continue

        matched = True
        for dim in ("product_id", "module", "iteration", "requirement_id", "workitem_id", "batch_id", "agent"):
            fval = filters.get(dim)
            if not fval:
                continue
            if kind == "product" and dim == "product_id":
                if f.get("object_id") != fval and f.get("product_id") != fval:
                    matched = False
                    break
            elif kind == "requirement" and dim == "requirement_id":
                if f.get("object_id") != fval and f.get("requirement_id") != fval:
                    matched = False
                    break
            else:
                if str(f.get(dim) or "") != fval:
                    matched = False
                    break
        if not matched:
            continue

        if filters.get("model") and kind == "call":
            if str((f.get("data") or {}).get("model") or "") != filters["model"]:
                continue

        if (from_date or to_date) and kind not in ("scope", "product"):
            occ = str(f.get("occurred_at") or "")[:10]
            if occ:
                if from_date and occ < from_date:
                    continue
                if to_date and occ > to_date:
                    continue

        result.append(f)

    return result, warnings


def _build_reviews_map(
    annotations: list[EvalAnnotation],
    active_version_by_key: dict[tuple[str, str], int],
) -> dict[tuple[str, str], dict[str, Any]]:
    """
    Map (kind, object_id) -> {field: latest_human_value} strictly scoped to matching target_version.
    Newer fact versions do NOT inherit stale human approvals from older versions!
    """
    ordered = sorted(annotations, key=lambda a: (a.revision, a.created_at))
    reviews: dict[tuple[str, str], dict[str, Any]] = defaultdict(dict)
    for ann in ordered:
        key = (ann.kind, ann.object_id)
        if active_version_by_key.get(key) != ann.target_version:
            continue
        reviews[key][ann.field] = (ann.new_value_json or {}).get("value")
    return reviews


def _finalize_metric_list(
    configs: list[EvalMetricConfig],
    raw_metrics: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    metrics_out: list[dict[str, Any]] = []
    members_by_code: dict[str, list[dict[str, Any]]] = {}

    for cfg in configs:
        spec = raw_metrics.get(cfg.code) or {"members": [], "status": "unverified", "reason": "暂无计算数据"}
        members = list(spec.get("members") or [])
        members_by_code[cfg.code] = members

        status = str(spec.get("status") or "confirmed")
        reason = str(spec.get("reason") or "")
        pending_cnt = sum(1 for m in members if m.get("pending") is True)
        den = len(members)
        num = sum(1 for m in members if m.get("passed") is True)

        display_name = cfg.name
        if cfg.code == "case_accuracy" and spec.get("sampled") is True:
            display_name = f"{cfg.name}（抽检）"

        if status == "not_entered":
            final_num: int | None = None
            final_den: int | None = den if den > 0 else None
            final_val: float | None = None
        elif status in ("na", "unverified"):
            final_num = None
            final_den = 0 if status == "na" else (den if den > 0 else None)
            final_val = None
        else:
            final_num = num
            final_den = den
            final_val = round(num / den * 100.0, 2) if den > 0 else None

        metrics_out.append(
            {
                "code": cfg.code,
                "name": display_name,
                "unit": cfg.unit,
                "group": cfg.group,
                "position": cfg.position,
                "dimensions": list(cfg.dimensions_json or []),
                "target": cfg.target,
                "enabled": cfg.enabled,
                "numerator": final_num,
                "denominator": final_den,
                "pending": pending_cnt,
                "value": final_val,
                "status": status,
                "reason": reason,
            }
        )
    return metrics_out, members_by_code


def _compute_trend_and_distribution(
    filtered_facts: list[dict[str, Any]],
    reviews: dict[tuple[str, str], dict[str, Any]],
    cutoff_iso: str,
    configs: list[EvalMetricConfig],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    # Group by occurred date (YYYY-MM-DD) and recompute metrics by business objects (never average %!)
    dates = sorted(
        {
            str(f.get("occurred_at") or "")[:10]
            for f in filtered_facts
            if f.get("kind") not in ("ledger", "product") and len(str(f.get("occurred_at") or "")) >= 10
        }
    )
    ledgers = [f for f in filtered_facts if f.get("kind") == "ledger"]
    scopes = [f for f in filtered_facts if f.get("kind") == "scope"]

    trend: list[dict[str, Any]] = []
    for day in dates[-14:]:
        day_facts = [
            f for f in filtered_facts
            if f.get("kind") in ("ledger", "product") or str(f.get("occurred_at") or "")[:10] <= day
        ]
        # Only include cases/attempts/alerts/defects up to that day for cumulative trend or exact day?
        # Use day-scoped facts for alerts/defects/requirements & batch-matching scope for cases
        exact_day_facts = [
            f for f in filtered_facts
            if str(f.get("occurred_at") or "")[:10] == day
        ]
        day_batches = {str(f.get("batch_id") or "") for f in exact_day_facts if f.get("batch_id")}
        day_scopes = [s for s in scopes if str(s.get("batch_id") or "") in day_batches]
        subset = exact_day_facts + day_scopes + ledgers
        if not exact_day_facts:
            continue
        gen_r = compute_generation(subset, reviews)
        biz_r = compute_business(
            subset,
            reviews,
            cutoff=f"{day}T23:59:59Z",
            merged=gen_r["generation"]["merged"],
        )
        merged_raw = {**gen_r["metrics"], **biz_r["metrics"]}
        m_list, _ = _finalize_metric_list(configs, merged_raw)
        trend.append(
            {
                "date": day,
                "values": {m["code"]: m["value"] for m in m_list},
            }
        )

    # Distribution by product_id and module
    distribution: list[dict[str, Any]] = []
    for dim in ("product_id", "module"):
        labels = sorted(
            {
                str(f.get(dim) or "").strip()
                for f in filtered_facts
                if str(f.get(dim) or "").strip()
            }
        )
        for lbl in labels[:20]:
            sub = [
                f for f in filtered_facts
                if f.get("kind") == "ledger"
                or str(f.get(dim) or "").strip() == lbl
                or (dim == "product_id" and f.get("kind") == "product" and f.get("object_id") == lbl)
            ]
            gen_r = compute_generation(sub, reviews)
            biz_r = compute_business(
                sub,
                reviews,
                cutoff=cutoff_iso,
                merged=gen_r["generation"]["merged"],
            )
            merged_raw = {**gen_r["metrics"], **biz_r["metrics"]}
            m_list, _ = _finalize_metric_list(configs, merged_raw)
            distribution.append(
                {
                    "dimension": dim,
                    "label": lbl,
                    "values": {m["code"]: m["value"] for m in m_list},
                }
            )

    return trend, distribution


def get_or_build_snapshot_view(
    db: Session,
    snapshot: EvalSnapshot,
    raw_filters: dict[str, Any] | None = None,
    filter_id_override: str | None = None,
) -> EvalSnapshotView:
    clean_filters, computed_fid = normalize_filters(raw_filters)
    if filter_id_override and not clean_filters:
        existing_by_id = db.scalar(
            select(EvalSnapshotView).where(
                EvalSnapshotView.snapshot_id == snapshot.id,
                EvalSnapshotView.filter_id == filter_id_override,
            )
        )
        if existing_by_id is not None:
            return existing_by_id
        if filter_id_override != snapshot.unfiltered_filter_id:
            raise HTTPException(
                status_code=404,
                detail="指定筛选快照已过期或不存在，请返回看板重新选择快照",
            )

    fid = computed_fid
    existing = db.scalar(
        select(EvalSnapshotView).where(
            EvalSnapshotView.snapshot_id == snapshot.id,
            EvalSnapshotView.filter_id == fid,
        )
    )
    if existing is not None:
        return existing

    # Load strictly frozen facts & frozen annotations of this snapshot!
    fact_ids = list(snapshot.frozen_fact_ids_json or [])
    ann_ids = list(snapshot.frozen_annotation_ids_json or [])

    fact_rows: list[EvalFact] = []
    if fact_ids:
        fact_rows = db.scalars(
            select(EvalFact).where(EvalFact.id.in_(fact_ids))
        ).all()
    ann_rows: list[EvalAnnotation] = []
    if ann_ids:
        ann_rows = db.scalars(
            select(EvalAnnotation).where(EvalAnnotation.id.in_(ann_ids))
        ).all()

    fact_dicts = [fact_row_to_dict(r) for r in fact_rows]
    fact_lookup: dict[tuple[str, str], dict[str, Any]] = {
        (f["kind"], f["object_id"]): f for f in fact_dicts
    }
    active_ver_map = {(f["kind"], f["object_id"]): int(f["version"]) for f in fact_dicts}
    reviews = _build_reviews_map(ann_rows, active_ver_map)
    facets = _build_facets(fact_dicts)

    filtered_facts, warnings = _apply_filters(fact_dicts, clean_filters)
    cutoff_iso = format_iso_utc(snapshot.cutoff_at) or format_iso_utc(utcnow_naive()) or ""

    gen_res = compute_generation(filtered_facts, reviews)
    biz_res = compute_business(
        filtered_facts,
        reviews,
        cutoff=cutoff_iso,
        merged=gen_res["generation"]["merged"],
    )

    configs = ensure_metric_configs(db, snapshot.project_id)
    raw_metrics = {**gen_res["metrics"], **biz_res["metrics"]}
    metrics_list, members_by_code = _finalize_metric_list(configs, raw_metrics)

    # Check if there are quarantined conflicts for this project
    conflict_cnt = db.scalar(
        select(func.count(EvalFactConflict.id)).where(
            EvalFactConflict.project_id == snapshot.project_id
        )
    ) or 0
    if conflict_cnt > 0:
        warnings.append(f"检测到 {conflict_cnt} 条同版本事实内容冲突，已隔离待核验，未覆盖既有事实。")

    trend, distribution = _compute_trend_and_distribution(
        filtered_facts, reviews, cutoff_iso, configs
    )

    view = EvalSnapshotView(
        snapshot_id=snapshot.id,
        project_id=snapshot.project_id,
        filter_id=fid,
        filters_json=clean_filters,
        facets_json=facets,
        metrics_json=metrics_list,
        generation_json=gen_res["generation"],
        execution_json=biz_res["execution"],
        badcase_json=biz_res["badcase"],
        usage_json=biz_res["usage"],
        trend_json=trend,
        distribution_json=distribution,
        warnings_json=warnings,
        case_summaries_json=gen_res["cases"],
    )
    db.add(view)
    db.flush()

    # Persist exact member rows for this (snapshot_id, filter_id)
    for code, mlist in members_by_code.items():
        for m in mlist:
            fobj = fact_lookup.get((m["kind"], m["object_id"])) or {}
            occ_dt = parse_iso_utc(fobj.get("occurred_at"))
            db.add(
                EvalSnapshotMember(
                    snapshot_id=snapshot.id,
                    filter_id=fid,
                    metric_code=code,
                    kind=str(m["kind"]),
                    object_id=str(m["object_id"]),
                    version=int(fobj.get("version") or 1),
                    label=str(m.get("label") or m["object_id"])[:300],
                    status=str(m.get("status") or "")[:64],
                    reason=str(m.get("reason") or ""),
                    passed=m.get("passed"),
                    pending=bool(m.get("pending")),
                    group_label=str(m.get("group") or "")[:128],
                    workitem_id=str(fobj.get("workitem_id") or "")[:128],
                    batch_id=str(fobj.get("batch_id") or "")[:128],
                    product_id=str(fobj.get("product_id") or "")[:128],
                    module=str(fobj.get("module") or "")[:128],
                    agent=str(fobj.get("agent") or "")[:128],
                    occurred_at=occ_dt,
                )
            )
    db.commit()
    db.refresh(view)
    return view


def publish_snapshot(
    db: Session,
    project_id: str,
    *,
    job_id: str | None = None,
    cutoff_at: datetime | None = None,
    input_version: str = "",
) -> EvalSnapshot:
    now = utcnow_naive()
    eff_cutoff = cutoff_at or now

    active_facts = db.scalars(
        select(EvalFact).where(
            EvalFact.project_id == project_id,
            EvalFact.is_active == True,  # noqa: E712
        )
    ).all()
    all_anns = db.scalars(
        select(EvalAnnotation).where(EvalAnnotation.project_id == project_id)
    ).all()

    fact_ids = [f.id for f in active_facts]
    ann_ids = [a.id for a in all_anns]
    if not input_version:
        sig = hashlib.sha256(
            ",".join(sorted(fact_ids) + ["|"] + sorted(ann_ids)).encode("utf-8")
        ).hexdigest()[:16]
        input_version = f"in-{sig}"

    snap = EvalSnapshot(
        project_id=project_id,
        job_id=job_id,
        rule_version=RULE_VERSION,
        input_version=input_version,
        cutoff_at=eff_cutoff,
        fact_watermark_at=now,
        annotation_watermark_at=now,
        unfiltered_filter_id="all",
        frozen_fact_ids_json=fact_ids,
        frozen_annotation_ids_json=ann_ids,
    )
    db.add(snap)
    db.commit()
    db.refresh(snap)

    # Pre-materialize unfiltered view atomically
    get_or_build_snapshot_view(db, snap, {})
    return snap


def get_latest_snapshot(db: Session, project_id: str) -> EvalSnapshot | None:
    return db.scalar(
        select(EvalSnapshot)
        .where(EvalSnapshot.project_id == project_id)
        .order_by(EvalSnapshot.created_at.desc(), EvalSnapshot.id.desc())
        .limit(1)
    )


def resolve_snapshot(
    db: Session, project_id: str, snapshot_id: str | None = None
) -> EvalSnapshot | None:
    if snapshot_id:
        snap = db.scalar(
            select(EvalSnapshot).where(
                EvalSnapshot.id == snapshot_id,
                EvalSnapshot.project_id == project_id,
            )
        )
        if snap is None:
            raise HTTPException(
                status_code=404,
                detail="指定评测快照不存在或不属于当前项目，请重新选择快照",
            )
        return snap
    return get_latest_snapshot(db, project_id)


def get_dashboard_payload(
    db: Session,
    project_id: str,
    raw_filters: dict[str, Any] | None = None,
    *,
    snapshot_id: str | None = None,
    filter_id: str | None = None,
    window: str = "7d",
    env: str | None = None,
) -> dict[str, Any]:
    pending_jobs = db.scalar(
        select(func.count(EvalJob.id)).where(
            EvalJob.project_id == project_id,
            EvalJob.status.in_(["queued", "running"]),
        )
    ) or 0
    latest_failed = db.scalar(
        select(EvalJob)
        .where(
            EvalJob.project_id == project_id,
            EvalJob.status == "failed",
        )
        .order_by(EvalJob.created_at.desc())
        .limit(1)
    )

    snap = resolve_snapshot(db, project_id, snapshot_id)
    if snap is None:
        ensure_metric_configs(db, project_id)
        return {
            "snapshot_id": None,
            "filter_id": None,
            "created_at": None,
            "rule_version": RULE_VERSION,
            "filters": {},
            "facets": {k: [] for k in ("product_id", "module", "iteration", "requirement_id", "workitem_id", "batch_id", "agent", "model")},
            "metrics": [],
            "generation": {
                "original": 0,
                "excluded": 0,
                "unknown": 0,
                "in_scope": 0,
                "merged": 0,
                "exempt": 0,
                "overlap": 0,
                "states": {"待补信息": 0, "可重跑": 0, "运行中": 0, "已通过": 0, "未通过": 0, "待核验": 0},
                "direct": 0,
                "healed": 0,
                "final_deliveries": 0,
                "reviewed_deliveries": 0,
            },
            "execution": {"alert_verdicts": {"TRUE": 0, "FALSE": 0, "PENDING": 0}, "defect_sources": {"AUTO": 0, "MANUAL": 0, "UNKNOWN": 0}},
            "badcase": {"causes": {}, "issues": 0, "affected": 0, "open": 0, "repeated": 0, "false_positive": 0, "missing_diagnosis": 0, "failures": 0},
            "usage": {"business": {}, "evaluator": {}},
            "trend": [],
            "distribution": [],
            "warnings": (
                [f"最近一次评测任务失败：{latest_failed.error}"]
                if latest_failed and latest_failed.error
                else []
            ),
            "pending_jobs": int(pending_jobs),
            "latest_snapshot_id": None,
            "observability": build_observability_payload(
                [],
                {},
                {"generation": {}, "cases": {}},
                {"execution": {}, "badcase": {}},
                window=window,
                env=env,
            ),
        }

    view = get_or_build_snapshot_view(db, snap, raw_filters, filter_id_override=filter_id)
    latest_snap = get_latest_snapshot(db, project_id)

    # Load frozen facts & annotations to build rich 6-dashboard observability projection
    fact_ids = list(snap.frozen_fact_ids_json or [])
    ann_ids = list(snap.frozen_annotation_ids_json or [])
    fact_rows = db.scalars(select(EvalFact).where(EvalFact.id.in_(fact_ids))).all() if fact_ids else []
    ann_rows = db.scalars(select(EvalAnnotation).where(EvalAnnotation.id.in_(ann_ids))).all() if ann_ids else []
    fact_dicts = [fact_row_to_dict(r) for r in fact_rows]
    active_ver_map = {(f["kind"], f["object_id"]): int(f["version"]) for f in fact_dicts}
    reviews = _build_reviews_map(ann_rows, active_ver_map)
    filtered_facts, _ = _apply_filters(fact_dicts, dict(view.filters_json or {}))
    observability = build_observability_payload(
        filtered_facts,
        reviews,
        {"generation": dict(view.generation_json or {}), "cases": dict(view.case_summaries_json or {})},
        {"execution": dict(view.execution_json or {}), "badcase": dict(view.badcase_json or {})},
        window=window,
        env=env,
    )

    # Apply latest display config (name/position/enabled/target) dynamically without changing frozen numbers!
    configs = {c.code: c for c in ensure_metric_configs(db, project_id)}
    metrics_merged = []
    for m in list(view.metrics_json or []):
        cfg = configs.get(m["code"])
        if cfg:
            item = dict(m)
            # Keep sampled suffix if present
            if m["code"] == "case_accuracy" and "抽检" in str(m.get("name", "")):
                item["name"] = f"{cfg.name}（抽检）"
            else:
                item["name"] = cfg.name
            item["unit"] = cfg.unit
            item["group"] = cfg.group
            item["position"] = cfg.position
            item["dimensions"] = list(cfg.dimensions_json or [])
            item["target"] = cfg.target
            item["enabled"] = cfg.enabled
            metrics_merged.append(item)
        else:
            metrics_merged.append(m)
    metrics_merged.sort(key=lambda x: x["position"])

    warnings = list(view.warnings_json or [])
    if latest_failed and latest_failed.finished_at and latest_failed.finished_at > snap.created_at:
        warnings.append(
            f"最近一次评测任务失败（{format_iso_utc(latest_failed.finished_at)}），当前保留上次已发布快照：{latest_failed.error}"
        )

    return {
        "snapshot_id": snap.id,
        "filter_id": view.filter_id,
        "created_at": format_iso_utc(snap.created_at),
        "cutoff_at": format_iso_utc(snap.cutoff_at),
        "rule_version": snap.rule_version,
        "filters": dict(view.filters_json or {}),
        "facets": dict(view.facets_json or {}),
        "metrics": metrics_merged,
        "generation": dict(view.generation_json or {}),
        "execution": dict(view.execution_json or {}),
        "badcase": dict(view.badcase_json or {}),
        "usage": dict(view.usage_json or {}),
        "trend": list(view.trend_json or []),
        "distribution": list(view.distribution_json or []),
        "warnings": warnings,
        "pending_jobs": int(pending_jobs),
        "latest_snapshot_id": latest_snap.id if latest_snap else snap.id,
        "observability": observability,
    }


def list_workitems_payload(
    db: Session,
    project_id: str,
    *,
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
) -> dict[str, Any]:
    snap = resolve_snapshot(db, project_id, snapshot_id)
    latest_snap = get_latest_snapshot(db, project_id)
    if snap is None:
        return {
            "snapshot_id": None,
            "latest_snapshot_id": None,
            "created_at": None,
            "items": [],
            "counts": {"all": 0, "case_gen": 0, "case_exec": 0, "manual_gen": 0},
            "total": 0,
            "page": page,
            "page_size": page_size,
        }
    view = get_or_build_snapshot_view(db, snap, {})
    fact_ids = list(snap.frozen_fact_ids_json or [])
    ann_ids = list(snap.frozen_annotation_ids_json or [])
    fact_rows = db.scalars(select(EvalFact).where(EvalFact.id.in_(fact_ids))).all() if fact_ids else []
    ann_rows = db.scalars(select(EvalAnnotation).where(EvalAnnotation.id.in_(ann_ids))).all() if ann_ids else []
    fact_dicts = [fact_row_to_dict(r) for r in fact_rows]
    active_ver_map = {(f["kind"], f["object_id"]): int(f["version"]) for f in fact_dicts}
    reviews = _build_reviews_map(ann_rows, active_ver_map)

    proj = build_flattened_workitems(
        fact_dicts,
        reviews,
        dict(view.case_summaries_json or {}),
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
    return {
        "snapshot_id": snap.id,
        "latest_snapshot_id": latest_snap.id if latest_snap else snap.id,
        "created_at": format_iso_utc(snap.created_at),
        **proj,
    }


def get_workitem_detail_payload(
    db: Session,
    project_id: str,
    workitem_id: str,
    *,
    snapshot_id: str | None = None,
) -> dict[str, Any]:
    snap = resolve_snapshot(db, project_id, snapshot_id)
    if snap is None:
        raise HTTPException(status_code=404, detail="当前项目暂无评测快照")
    view = get_or_build_snapshot_view(db, snap, {})
    fact_ids = list(snap.frozen_fact_ids_json or [])
    ann_ids = list(snap.frozen_annotation_ids_json or [])
    fact_rows = db.scalars(select(EvalFact).where(EvalFact.id.in_(fact_ids))).all() if fact_ids else []
    ann_rows = db.scalars(select(EvalAnnotation).where(EvalAnnotation.id.in_(ann_ids))).all() if ann_ids else []
    fact_dicts = [fact_row_to_dict(r) for r in fact_rows]
    active_ver_map = {(f["kind"], f["object_id"]): int(f["version"]) for f in fact_dicts}
    reviews = _build_reviews_map(ann_rows, active_ver_map)

    sig_rows = db.scalars(
        select(EvalQualitySignal)
        .where(
            EvalQualitySignal.project_id == project_id,
            EvalQualitySignal.workitem_id == workitem_id,
        )
        .order_by(EvalQualitySignal.created_at.desc())
        .limit(50)
    ).all()
    sig_dicts = [
        {
            "id": s.id,
            "signal_type": s.signal_type,
            "source": s.source,
            "eval_mode": s.eval_mode,
            "status": s.status,
            "operator": s.operator,
            "payload": dict(s.payload_json or {}),
            "result": dict(s.result_json or {}),
            "created_at": format_iso_utc(s.created_at),
            "evaluated_at": format_iso_utc(s.evaluated_at),
        }
        for s in sig_rows
    ]

    detail = build_workitem_detail_payload(
        workitem_id,
        fact_dicts,
        reviews,
        dict(view.case_summaries_json or {}),
        [annotation_row_to_dict(a) for a in ann_rows],
        sig_dicts,
    )
    if detail is None:
        raise HTTPException(status_code=404, detail=f"未找到 AgentOps 工单：{workitem_id}")
    return {
        "snapshot_id": snap.id,
        "created_at": format_iso_utc(snap.created_at),
        **detail,
    }


def get_perf_stages_payload(
    db: Session,
    project_id: str,
    *,
    window: str = "7d",
    agent: str | None = None,
    env: str | None = None,
    snapshot_id: str | None = None,
) -> dict[str, Any]:
    dash = get_dashboard_payload(
        db,
        project_id,
        {"agent": agent} if agent and agent != "all" else None,
        snapshot_id=snapshot_id,
        window=window,
        env=env,
    )
    obs = dash.get("observability") or {}
    perf = obs.get("perf") or {}
    return {
        "project_id": project_id,
        "snapshot_id": dash.get("snapshot_id"),
        "window": window,
        "dates": obs.get("dates") or [],
        "date_labels": obs.get("date_labels") or [],
        "stages": perf.get("stages") or [],
        "schema_contract": {
            "endpoint": "GET /api/v1/evaluations/perf/stages",
            "ingest_endpoint": "POST /api/v1/evaluations/signals/ingest (signal_type='stage_timing')",
            "stage_fields": ["stage_key", "stage_label", "p50_ms", "p95_ms", "share", "daily_sec", "drill_filter"],
        },
    }


def get_metric_members(
    db: Session,
    project_id: str,
    code: str,
    *,
    snapshot_id: str | None = None,
    filter_id: str | None = None,
    bucket: str = "denominator",
    page: int = 1,
    page_size: int = 20,
    keyword: str | None = None,
) -> dict[str, Any]:
    snap = resolve_snapshot(db, project_id, snapshot_id)
    latest_snap = get_latest_snapshot(db, project_id)
    if snap is None:
        return {
            "snapshot_id": None,
            "filter_id": None,
            "created_at": None,
            "rule_version": RULE_VERSION,
            "items": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
            "metric": None,
            "latest_snapshot_id": None,
        }

    view = get_or_build_snapshot_view(db, snap, None, filter_id_override=filter_id or snap.unfiltered_filter_id)
    metric_obj = next((m for m in (view.metrics_json or []) if m["code"] == code), None)

    q = select(EvalSnapshotMember).where(
        EvalSnapshotMember.snapshot_id == snap.id,
        EvalSnapshotMember.filter_id == view.filter_id,
        EvalSnapshotMember.metric_code == code,
    )
    b = (bucket or "denominator").strip().lower()
    if b == "numerator":
        q = q.where(EvalSnapshotMember.passed == True)  # noqa: E712
    elif b == "complement":
        q = q.where(or_(EvalSnapshotMember.passed == False, EvalSnapshotMember.passed.is_(None)))  # noqa: E712
    elif b == "pending":
        q = q.where(EvalSnapshotMember.pending == True)  # noqa: E712

    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        q = q.where(
            or_(
                EvalSnapshotMember.label.ilike(kw),
                EvalSnapshotMember.object_id.ilike(kw),
                EvalSnapshotMember.reason.ilike(kw),
                EvalSnapshotMember.group_label.ilike(kw),
                EvalSnapshotMember.status.ilike(kw),
            )
        )

    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    page = max(1, int(page))
    page_size = max(1, min(200, int(page_size)))
    rows = db.scalars(
        q.order_by(EvalSnapshotMember.occurred_at.desc(), EvalSnapshotMember.object_id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = [
        {
            "kind": r.kind,
            "object_id": r.object_id,
            "version": r.version,
            "label": r.label,
            "status": r.status,
            "reason": r.reason,
            "passed": r.passed,
            "pending": r.pending,
            "group": r.group_label,
            "workitem_id": r.workitem_id,
            "batch_id": r.batch_id,
            "product_id": r.product_id,
            "module": r.module,
            "agent": r.agent,
            "occurred_at": format_iso_utc(r.occurred_at),
        }
        for r in rows
    ]

    return {
        "snapshot_id": snap.id,
        "filter_id": view.filter_id,
        "created_at": format_iso_utc(snap.created_at),
        "rule_version": snap.rule_version,
        "items": items,
        "total": int(total),
        "page": page,
        "page_size": page_size,
        "metric": metric_obj,
        "latest_snapshot_id": latest_snap.id if latest_snap else snap.id,
    }


def list_evaluation_objects(
    db: Session,
    project_id: str,
    *,
    snapshot_id: str | None = None,
    filter_id: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    cause: str | None = None,
    keyword: str | None = None,
    review: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    snap = resolve_snapshot(db, project_id, snapshot_id)
    latest_snap = get_latest_snapshot(db, project_id)
    if snap is None:
        return {
            "snapshot_id": None,
            "filter_id": None,
            "created_at": None,
            "rule_version": RULE_VERSION,
            "items": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
            "latest_snapshot_id": None,
        }

    view = get_or_build_snapshot_view(db, snap, None, filter_id_override=filter_id or snap.unfiltered_filter_id)
    fact_ids = list(snap.frozen_fact_ids_json or [])
    ann_ids = list(snap.frozen_annotation_ids_json or [])
    fact_rows = db.scalars(select(EvalFact).where(EvalFact.id.in_(fact_ids))).all() if fact_ids else []
    ann_rows = db.scalars(select(EvalAnnotation).where(EvalAnnotation.id.in_(ann_ids))).all() if ann_ids else []

    all_dicts = [fact_row_to_dict(r) for r in fact_rows]
    active_ver_map = {(f["kind"], f["object_id"]): int(f["version"]) for f in all_dicts}
    reviews = _build_reviews_map(ann_rows, active_ver_map)
    filtered_facts, _ = _apply_filters(all_dicts, dict(view.filters_json or {}))
    case_summaries = dict(view.case_summaries_json or {})

    # Build cause -> case_ids lookup from badcases (respecting human review override)
    badcase_by_case: dict[str, str] = {}
    for f in filtered_facts:
        if f["kind"] == "badcase":
            bdata = f.get("data") or {}
            brev = reviews.get(("badcase", f["object_id"]), {})
            eff_cause = str(brev.get("cause") or bdata.get("cause") or "UNKNOWN").upper()
            cid = str(bdata.get("case_id") or "")
            if cid:
                badcase_by_case[cid] = eff_cause

    items: list[dict[str, Any]] = []
    display_kinds = {"case", "delivery", "product", "requirement", "alert", "defect", "badcase", "workitem"}
    for f in filtered_facts:
        fkind = f["kind"]
        if fkind not in display_kinds:
            continue
        if kind and fkind != kind:
            continue

        oid = f["object_id"]
        fdata = f.get("data") or {}
        frev = reviews.get((fkind, oid), {})

        eff_status = str(f.get("status") or "")
        eff_reason = ""
        eff_passed: bool | None = None
        eff_pending = False
        eff_group = fkind

        if fkind == "case":
            cs = case_summaries.get(oid) or {}
            eff_status = str(cs.get("state") or "未知")
            eff_group = f"第 {cs.get('round', 1)} 轮" if cs.get("round") else "范围外"
            eff_passed = cs.get("first_pass")
            eff_pending = eff_status in ("待补信息", "可重跑", "运行中", "待核验")
            rounds = cs.get("rounds") or []
            if rounds:
                eff_reason = str(rounds[-1].get("reason") or "")
            elif cs.get("excluded_reason"):
                eff_reason = str(cs["excluded_reason"])
        elif fkind == "delivery":
            corr = frev.get("correct") if "correct" in frev else fdata.get("correct")
            eff_passed = corr is True if isinstance(corr, bool) else None
            eff_pending = not isinstance(corr, bool)
            eff_status = "业务正确" if corr is True else ("存在错误" if corr is False else "待人工复核")
            eff_group = fdata.get("branch") or "交付脚本"
            eff_reason = f"分支 {fdata.get('branch') or '-'} · 版本 {fdata.get('script_version') or '-'}"
        elif fkind == "alert":
            verdict = str(frev.get("verdict") or fdata.get("verdict") or "PENDING").upper()
            eff_passed = verdict == "TRUE"
            eff_pending = verdict == "PENDING"
            eff_status = "真实缺陷" if verdict == "TRUE" else ("误报" if verdict == "FALSE" else "待确认")
            eff_group = str(fdata.get("channel") or "UI")
            eff_reason = str(fdata.get("checkpoint") or fdata.get("signature") or "")
        elif fkind == "defect":
            fb = str(fdata.get("found_by") or "UNKNOWN").upper()
            rec = frev.get("recallable") if "recallable" in frev else fdata.get("recallable")
            eff_passed = fb == "AUTO"
            eff_pending = fb == "UNKNOWN" or (fb == "MANUAL" and not isinstance(rec, bool))
            eff_status = "自动化发现" if fb == "AUTO" else ("人工发现" if fb == "MANUAL" else "来源未知")
            eff_group = "可自动化" if rec is True else ("不适合自动化" if rec is False else "待评估")
            eff_reason = str(fdata.get("reason") or fdata.get("state") or "")
        elif fkind == "badcase":
            eff_cause = str(frev.get("cause") or fdata.get("cause") or "UNKNOWN").upper()
            eff_status = eff_cause
            eff_group = str(fdata.get("state") or "OPEN")
            eff_pending = eff_cause == "UNKNOWN" or eff_group != "RESOLVED"
            eff_reason = str(fdata.get("symptom") or fdata.get("suggestion") or "")
        elif fkind == "product":
            conn = bool(fdata.get("connected"))
            eff_passed = conn
            eff_status = "已接入自动化" if conn else "未接入自动化"
            eff_group = "应接入产品" if fdata.get("eligible", True) else "范围外产品"
        elif fkind == "requirement":
            val = bool(fdata.get("validated"))
            eff_passed = val
            eff_status = "已有效测新" if val else "未有效测新"
            eff_group = "核心需求" if fdata.get("core", True) else "普通需求"
        elif fkind == "workitem":
            eff_status = str(fdata.get("state") or f.get("status") or "UNKNOWN")
            eff_group = str(fdata.get("scene") or "case2autocase")

        if status and eff_status != status:
            continue
        if cause:
            c_up = cause.strip().upper()
            if fkind == "badcase":
                if eff_status != c_up:
                    continue
            elif fkind == "case":
                if badcase_by_case.get(oid) != c_up:
                    continue
            else:
                continue
        if review == "pending" and not eff_pending:
            continue
        if keyword and keyword.strip():
            kw = keyword.strip().lower()
            hay = " ".join(
                [
                    str(f.get("title") or ""),
                    oid,
                    eff_status,
                    eff_reason,
                    str(f.get("module") or ""),
                    str(f.get("workitem_id") or ""),
                ]
            ).lower()
            if kw not in hay:
                continue

        items.append(
            {
                "kind": fkind,
                "object_id": oid,
                "version": f["version"],
                "label": str(f.get("title") or oid),
                "status": eff_status,
                "reason": eff_reason,
                "passed": eff_passed,
                "pending": eff_pending,
                "group": eff_group,
                "workitem_id": f.get("workitem_id", ""),
                "batch_id": f.get("batch_id", ""),
                "product_id": f.get("product_id", ""),
                "module": f.get("module", ""),
                "agent": f.get("agent", ""),
                "occurred_at": f.get("occurred_at"),
            }
        )

    items.sort(key=lambda x: (str(x.get("occurred_at") or ""), x["object_id"]), reverse=True)
    total = len(items)
    page = max(1, int(page))
    page_size = max(1, min(200, int(page_size)))
    sliced = items[(page - 1) * page_size : page * page_size]

    return {
        "snapshot_id": snap.id,
        "filter_id": view.filter_id,
        "created_at": format_iso_utc(snap.created_at),
        "rule_version": snap.rule_version,
        "items": sliced,
        "total": total,
        "page": page,
        "page_size": page_size,
        "latest_snapshot_id": latest_snap.id if latest_snap else snap.id,
    }


def get_object_detail(
    db: Session,
    project_id: str,
    kind: str,
    object_id: str,
    *,
    snapshot_id: str | None = None,
    filter_id: str | None = None,
) -> dict[str, Any]:
    snap = resolve_snapshot(db, project_id, snapshot_id)
    latest_snap = get_latest_snapshot(db, project_id)
    if snap is None:
        raise HTTPException(status_code=404, detail="当前项目暂无评测快照")

    view = get_or_build_snapshot_view(db, snap, None, filter_id_override=filter_id or snap.unfiltered_filter_id)
    fact_ids = list(snap.frozen_fact_ids_json or [])
    ann_ids = list(snap.frozen_annotation_ids_json or [])

    fact_rows = db.scalars(select(EvalFact).where(EvalFact.id.in_(fact_ids))).all() if fact_ids else []
    ann_rows = db.scalars(select(EvalAnnotation).where(EvalAnnotation.id.in_(ann_ids))).all() if ann_ids else []

    facts = [fact_row_to_dict(r) for r in fact_rows]
    target = next((f for f in facts if f["kind"] == kind and f["object_id"] == object_id), None)
    if target is None:
        # Fallback to latest active row if not in snapshot
        row = db.scalar(
            select(EvalFact).where(
                EvalFact.project_id == project_id,
                EvalFact.kind == kind,
                EvalFact.object_id == object_id,
                EvalFact.is_active == True,  # noqa: E712
            )
        )
        if row is None:
            raise HTTPException(status_code=404, detail=f"未找到评测对象 {kind}/{object_id}")
        target = fact_row_to_dict(row)

    # Collect related timeline facts
    related: list[dict[str, Any]] = []
    related_keys: set[tuple[str, str]] = {(kind, object_id)}

    def _add_rel(f: dict[str, Any]) -> None:
        k = (f["kind"], f["object_id"])
        if k not in related_keys:
            related_keys.add(k)
            related.append(f)

    if kind == "case":
        for f in facts:
            fk = f["kind"]
            fd = f.get("data") or {}
            if fk == "problem" and object_id in (fd.get("case_ids") or []):
                _add_rel(f)
            elif fk == "release" and fd.get("case_id") == object_id:
                _add_rel(f)
            elif fk == "attempt":
                links = fd.get("links") or []
                if any(isinstance(l, dict) and l.get("case_id") == object_id for l in links) or fd.get("case_id") == object_id:
                    _add_rel(f)
            elif fk == "delivery" and object_id in (fd.get("case_ids") or []):
                _add_rel(f)
            elif fk == "badcase" and fd.get("case_id") == object_id:
                _add_rel(f)
            elif fk == "workitem" and target.get("workitem_id") and f.get("workitem_id") == target["workitem_id"]:
                _add_rel(f)
            elif fk == "scope" and target.get("batch_id") and f.get("batch_id") == target["batch_id"]:
                _add_rel(f)
    elif kind == "delivery":
        cids = set((target.get("data") or {}).get("case_ids") or [])
        tid = str((target.get("data") or {}).get("test_id") or "")
        for f in facts:
            if f["kind"] == "case" and f["object_id"] in cids:
                _add_rel(f)
            elif f["kind"] == "attempt" and tid and (f.get("data") or {}).get("test_id") == tid:
                _add_rel(f)
    elif kind == "requirement":
        att_ids = set((target.get("data") or {}).get("attempt_ids") or [])
        for f in facts:
            if f["kind"] == "attempt" and (f["object_id"] in att_ids or f.get("requirement_id") == object_id):
                _add_rel(f)
            elif f["kind"] in ("case", "defect") and f.get("requirement_id") == object_id:
                _add_rel(f)
    elif kind == "alert":
        did = str((target.get("data") or {}).get("defect_id") or "")
        for f in facts:
            if did and f["kind"] == "defect" and (f["object_id"] == did or (f.get("data") or {}).get("defect_id") == did):
                _add_rel(f)
            elif f["kind"] == "attempt" and target.get("batch_id") and f.get("batch_id") == target["batch_id"]:
                _add_rel(f)
    elif kind == "badcase":
        cid = str((target.get("data") or {}).get("case_id") or "")
        aid = str((target.get("data") or {}).get("attempt_id") or "")
        for f in facts:
            if cid and f["kind"] == "case" and f["object_id"] == cid:
                _add_rel(f)
            elif aid and f["kind"] == "attempt" and f["object_id"] == aid:
                _add_rel(f)

    timeline = sorted(
        [target] + related,
        key=lambda x: (str(x.get("occurred_at") or ""), x["kind"], x["object_id"]),
    )

    # All annotations for target + related timeline objects up to this snapshot
    rel_anns = [
        annotation_row_to_dict(a)
        for a in sorted(ann_rows, key=lambda x: (x.created_at, x.revision), reverse=True)
        if (a.kind, a.object_id) in related_keys
    ]

    # Also compute current live revision map (so UI knows expected_revision even when viewing a snapshot)
    live_anns = db.scalars(
        select(EvalAnnotation).where(
            EvalAnnotation.project_id == project_id,
            EvalAnnotation.object_id.in_([k[1] for k in related_keys]),
        )
    ).all()
    current_revisions: dict[str, int] = {}
    for la in live_anns:
        rkey = f"{la.kind}:{la.object_id}:v{la.target_version}:{la.field}"
        current_revisions[rkey] = max(current_revisions.get(rkey, 0), int(la.revision))

    case_summary = None
    if kind == "case":
        case_summary = (view.case_summaries_json or {}).get(object_id)

    return {
        "snapshot_id": snap.id,
        "filter_id": view.filter_id,
        "target": target,
        "timeline": timeline,
        "related": related,
        "annotations": rel_anns,
        "current_revisions": current_revisions,
        "case_summary": case_summary,
        "latest_snapshot_id": latest_snap.id if latest_snap else snap.id,
    }


def submit_annotation(
    db: Session,
    project_id: str,
    payload: AnnotationIn,
    *,
    operator_source: str = "SELF_REPORTED",
) -> tuple[EvalAnnotation, EvalJob]:
    """
    Append an immutable human annotation + enqueue recompute job in ONE atomic transaction.
    Enforces optimistic concurrency via expected_revision; never mutates raw execution facts.
    """
    try:
        validated_val = validate_annotation_value(payload.kind, payload.field, payload.value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    target_fact = db.scalar(
        select(EvalFact).where(
            EvalFact.project_id == project_id,
            EvalFact.kind == payload.kind,
            EvalFact.object_id == payload.object_id,
            EvalFact.version == payload.version,
        )
    )
    if target_fact is None:
        raise HTTPException(
            status_code=404,
            detail=f"未找到指定版本的评测对象：{payload.kind}/{payload.object_id} (v{payload.version})",
        )

    prev_ann = db.scalar(
        select(EvalAnnotation)
        .where(
            EvalAnnotation.project_id == project_id,
            EvalAnnotation.kind == payload.kind,
            EvalAnnotation.object_id == payload.object_id,
            EvalAnnotation.target_version == payload.version,
            EvalAnnotation.field == payload.field,
        )
        .order_by(EvalAnnotation.revision.desc())
        .limit(1)
    )
    current_rev = prev_ann.revision if prev_ann else 0
    if current_rev != payload.expected_revision:
        raise HTTPException(
            status_code=409,
            detail=f"标注版本冲突（当前版本为 {current_rev}，提交期望为 {payload.expected_revision}），请刷新后再提交",
        )

    if prev_ann is not None:
        prev_val = (prev_ann.new_value_json or {}).get("value")
    else:
        fdata = target_fact.data_json or {}
        if payload.kind == "case" and payload.field == "exempt":
            prev_val = fdata.get("exemption_approved")
        else:
            prev_val = fdata.get(payload.field)

    ann = EvalAnnotation(
        project_id=project_id,
        kind=payload.kind,
        object_id=payload.object_id,
        target_version=payload.version,
        field=payload.field,
        revision=current_rev + 1,
        previous_value_json={"value": prev_val},
        new_value_json={"value": validated_val},
        operator=payload.operator.strip(),
        operator_source=operator_source,
        reason=payload.reason.strip(),
        evidence_json=list(payload.evidence),
        supersedes_id=prev_ann.id if prev_ann else None,
    )
    job = EvalJob(
        project_id=project_id,
        mode="recompute",
        trigger="annotation",
        status="queued",
        progress=0,
        collector_version=COLLECTOR_VERSION,
        rule_version=RULE_VERSION,
        output_json={"annotation_target": f"{payload.kind}:{payload.object_id}:v{payload.version}:{payload.field}"},
    )
    db.add(ann)
    db.add(job)
    db.commit()
    db.refresh(ann)
    db.refresh(job)
    return ann, job


def list_annotations(
    db: Session,
    project_id: str,
    *,
    kind: str | None = None,
    object_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    q = select(EvalAnnotation).where(EvalAnnotation.project_id == project_id)
    if kind:
        q = q.where(EvalAnnotation.kind == kind)
    if object_id:
        q = q.where(EvalAnnotation.object_id == object_id)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    page = max(1, int(page))
    page_size = max(1, min(200, int(page_size)))
    rows = db.scalars(
        q.order_by(EvalAnnotation.created_at.desc(), EvalAnnotation.revision.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [annotation_row_to_dict(r) for r in rows],
        "total": int(total),
        "page": page,
        "page_size": page_size,
    }
