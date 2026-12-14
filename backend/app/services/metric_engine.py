from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    DeliveryArtifact,
    DeliveryBatch,
    EvidenceRef,
    FunctionalCase,
    MetricAggregate,
    MetricDefinition,
    TelemetryEvent,
    TestPoint,
    UiCaseExecRecord,
    UiExecutionRun,
)

PRESET_METRICS = [
    {
        "metric_code": "ai_artifact_count",
        "metric_name": "AI 交付产物数",
        "category": "AI_EFFICIENCY",
        "agg_formula": "count(tp_delivery_artifact)",
        "unit": "份",
        "supported_dims": ["project", "version", "producer_name", "artifact_type"],
        "description": "统计外部 AI Agent 平台推送并挂载到本平台的交付产物总份数。",
    },
    {
        "metric_code": "ai_case_gen_count",
        "metric_name": "AI 生成用例数",
        "category": "AI_EFFICIENCY",
        "agg_formula": "count(tp_functional_case where ai_created=true)",
        "unit": "条",
        "supported_dims": ["project", "version", "module", "model_name"],
        "description": "统计外部 AI Agent 产出的功能测试用例总数。",
    },
    {
        "metric_code": "evidence_coverage_rate",
        "metric_name": "原文证据覆盖率",
        "category": "QUALITY",
        "agg_formula": "count(nodes_with_evidence) / count(total_nodes) * 100",
        "unit": "%",
        "supported_dims": ["project", "version", "requirement", "producer_name"],
        "description": "绑定了可溯源原文切片（tp_evidence_ref）的测试点与用例占比。",
    },
    {
        "metric_code": "artifact_flag_rate",
        "metric_name": "产物审阅疑问率",
        "category": "QUALITY",
        "agg_formula": "count(review_status='FLAGGED') / count(reviewed) * 100",
        "unit": "%",
        "supported_dims": ["project", "producer_name", "artifact_type"],
        "description": "人工 Review 后标记为「有疑问」的交付产物占比，用于衡量外部 Agent 交付质量。",
    },
    {
        "metric_code": "ui_pass_rate",
        "metric_name": "UI 自动化通过率",
        "category": "AUTOMATION",
        "agg_formula": "sum(passed_count) / sum(total_count) * 100",
        "unit": "%",
        "supported_dims": ["project", "version", "repo", "engine_type"],
        "description": "所有 UI 自动化执行批次汇总通过率（覆盖 Midscene YAML 与 Playwright 双引擎）。",
    },
    {
        "metric_code": "ui_flaky_rate",
        "metric_name": "UI 用例抖动率",
        "category": "AUTOMATION",
        "agg_formula": "count(retry_count>0 and status='PASSED') / count(total) * 100",
        "unit": "%",
        "supported_dims": ["repo", "module", "engine_type"],
        "description": "经重试后才通过的 UI 用例占比，用于识别不稳定用例。",
    },
    {
        "metric_code": "ai_avg_duration_ms",
        "metric_name": "单批次平均交付耗时",
        "category": "COST",
        "agg_formula": "avg(tp_delivery_batch.duration_ms)",
        "unit": "ms",
        "supported_dims": ["project", "source_system", "batch_type", "model_name"],
        "description": "外部 Agent 平台完成一次交付批次的平均耗时。",
    },
    {
        "metric_code": "ai_token_total",
        "metric_name": "AI Token 消耗总量",
        "category": "COST",
        "agg_formula": "sum(prompt_tokens + completion_tokens)",
        "unit": "tokens",
        "supported_dims": ["project", "source_system", "model_name"],
        "description": "汇总外部 Agent 交付批次与过程埋点上报的 Token 消耗。",
    },
    {
        "metric_code": "sdk_llm_cost_cny",
        "metric_name": "AI 预估总成本",
        "category": "COST",
        "agg_formula": "sum(sdk.llm_call.estimated_cost_cny)",
        "unit": "元",
        "supported_dims": ["project", "capability", "model", "module"],
        "description": "按模型千 Token 单价折算的 AI 执行/排查/翻译/生成总成本（人民币）。",
    },
    {
        "metric_code": "sdk_case_p95_ms",
        "metric_name": "用例执行 P95 耗时",
        "category": "PERFORMANCE",
        "agg_formula": "percentile(sdk.case_exec.duration_ms, 95)",
        "unit": "ms",
        "supported_dims": ["project", "engine", "module"],
        "description": "UI 自动化单条用例执行耗时的 95 分位值，用于识别长尾慢用例。",
    },
    {
        "metric_code": "sdk_llm_p95_ms",
        "metric_name": "LLM 单次调用 P95 耗时",
        "category": "PERFORMANCE",
        "agg_formula": "percentile(sdk.llm_call.latency_ms, 95)",
        "unit": "ms",
        "supported_dims": ["project", "capability", "model"],
        "description": "视觉定位、ReAct 归因与思考翻译单次模型接口响应的 95 分位耗时。",
    },
    {
        "metric_code": "sdk_llm_call_count",
        "metric_name": "LLM 总调用量",
        "category": "USAGE",
        "agg_formula": "sum(sdk.llm_call.call_count)",
        "unit": "次",
        "supported_dims": ["project", "capability", "model", "status"],
        "description": "统计 Midscene 视觉、ReAct 排查、AI 翻译与用例生成的模型调用总次数。",
    },
    {
        "metric_code": "sdk_llm_success_rate",
        "metric_name": "LLM 调用成功率",
        "category": "USAGE",
        "agg_formula": "count(status='ok') / count(total) * 100",
        "unit": "%",
        "supported_dims": ["project", "capability", "model"],
        "description": "衡量模型网关与推理服务可用性，监控超时与错误降级比例。",
    },
    {
        "metric_code": "sdk_sls_query_count",
        "metric_name": "ReAct 阿里云 SLS 查栈次数",
        "category": "USAGE",
        "agg_formula": "count(sdk.tool_call where tool_name='http_sls_query')",
        "unit": "次",
        "supported_dims": ["project", "module", "sls_hit"],
        "description": "Error 级别失败排查触发阿里云 SLS 日志查栈的总次数与命中情况。",
    },
]


def ensure_preset_metrics(db: Session) -> None:
    existing = {
        row[0] for row in db.execute(select(MetricDefinition.metric_code)).all()
    }
    for item in PRESET_METRICS:
        if item["metric_code"] not in existing:
            db.add(MetricDefinition(**item, enabled=True))
    db.commit()


def compute_dashboard_overview(
    db: Session, project_id: str | None = None, version_id: str | None = None
) -> dict:
    art_q = select(DeliveryArtifact)
    if project_id:
        art_q = art_q.where(DeliveryArtifact.project_id == project_id)
    if version_id:
        art_q = art_q.where(DeliveryArtifact.version_id == version_id)
    artifacts = db.scalars(art_q.order_by(DeliveryArtifact.created_at.desc())).all()
    artifact_total = len(artifacts)
    artifact_pending = sum(1 for a in artifacts if a.review_status == "PENDING")

    # Evidence coverage across test points and functional cases
    tp_q = select(TestPoint.id)
    fc_q = select(FunctionalCase.id)
    if project_id:
        tp_q = tp_q.where(TestPoint.project_id == project_id)
        fc_q = fc_q.where(FunctionalCase.project_id == project_id)
    if version_id:
        fc_q = fc_q.where(FunctionalCase.version_id == version_id)
    tp_ids = set(db.scalars(tp_q).all())
    fc_ids = set(db.scalars(fc_q).all())
    total_nodes = len(tp_ids) + len(fc_ids)

    evi_rows = db.execute(
        select(EvidenceRef.target_type, EvidenceRef.target_id).distinct()
    ).all()
    covered_nodes = sum(
        1
        for ttype, tid in evi_rows
        if (ttype == "TEST_POINT" and tid in tp_ids)
        or (ttype == "FUNCTIONAL_CASE" and tid in fc_ids)
    )
    evidence_coverage_rate = (
        round(covered_nodes / total_nodes * 100, 1) if total_nodes else 0.0
    )

    # UI automation pass rate
    run_q = select(UiExecutionRun)
    if project_id:
        run_q = run_q.where(UiExecutionRun.project_id == project_id)
    if version_id:
        run_q = run_q.where(UiExecutionRun.version_id == version_id)
    runs = db.scalars(run_q).all()
    ui_total = sum(r.total_count for r in runs)
    ui_passed = sum(r.passed_count for r in runs)
    ui_failed = sum(r.failed_count for r in runs)
    ui_pass_rate = round(ui_passed / ui_total * 100, 1) if ui_total else 0.0

    # Failure categories
    run_ids = [r.id for r in runs]
    failure_counter: dict[str, int] = defaultdict(int)
    if run_ids:
        failed_recs = db.scalars(
            select(UiCaseExecRecord).where(
                UiCaseExecRecord.run_id.in_(run_ids),
                UiCaseExecRecord.status != "PASSED",
            )
        ).all()
        for rec in failed_recs:
            cat = rec.error_category or "未分类失败"
            failure_counter[cat] += 1
    total_fail_recs = sum(failure_counter.values()) or 1
    failure_categories = [
        {
            "category": k,
            "count": v,
            "percent": round(v / total_fail_recs * 100, 1),
        }
        for k, v in sorted(failure_counter.items(), key=lambda x: -x[1])
    ]

    # Tokens & avg duration from delivery batches + telemetry events
    batch_q = select(DeliveryBatch)
    if project_id:
        batch_q = batch_q.where(DeliveryBatch.project_id == project_id)
    if version_id:
        batch_q = batch_q.where(DeliveryBatch.version_id == version_id)
    batches = db.scalars(batch_q).all()
    total_tokens = sum(b.prompt_tokens + b.completion_tokens for b in batches)
    durations = [b.duration_ms for b in batches if b.duration_ms > 0]
    avg_duration = int(sum(durations) / len(durations)) if durations else 0

    # 7-day trend from telemetry events (fallback to dates with 0)
    today = datetime.utcnow().date()
    day_keys = [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    ev_q = select(TelemetryEvent)
    if project_id:
        ev_q = ev_q.where(TelemetryEvent.project_id == project_id)
    events = db.scalars(ev_q).all()

    day_cases: dict[str, int] = {k: 0 for k in day_keys}
    day_events: dict[str, int] = {k: 0 for k in day_keys}
    for ev in events:
        d = ev.occurred_at.date().isoformat()
        if d in day_events:
            day_events[d] += 1
            cases_val = ev.metrics.get("cases") or ev.metrics.get("case_count") or 0
            if isinstance(cases_val, (int, float)):
                day_cases[d] += int(cases_val)

    daily_trend = [
        {"date": d[5:], "full_date": d, "cases": day_cases[d], "events": day_events[d]}
        for d in day_keys
    ]

    return {
        "artifact_total": artifact_total,
        "artifact_pending": artifact_pending,
        "evidence_coverage_rate": evidence_coverage_rate,
        "evidence_covered_nodes": covered_nodes,
        "evidence_total_nodes": total_nodes,
        "ui_pass_rate": ui_pass_rate,
        "ui_total_cases": ui_total,
        "ui_failed_cases": ui_failed,
        "total_tokens": total_tokens,
        "avg_delivery_duration_ms": avg_duration,
        "daily_trend": daily_trend,
        "failure_categories": failure_categories,
        "recent_artifacts": artifacts[:6],
    }


def recompute_project_metrics(db: Session, project_id: str) -> int:
    """Snapshot key metrics into tp_metric_aggregate for the current day."""
    from app.services.cost_perf_engine import compute_cost_perf_usage

    overview = compute_dashboard_overview(db, project_id=project_id)
    ops = compute_cost_perf_usage(db, project_id=project_id, days=7)
    period_key = datetime.utcnow().date().isoformat()
    values = {
        "ai_artifact_count": overview["artifact_total"],
        "evidence_coverage_rate": overview["evidence_coverage_rate"],
        "ui_pass_rate": overview["ui_pass_rate"],
        "ai_avg_duration_ms": overview["avg_delivery_duration_ms"],
        "ai_token_total": max(overview["total_tokens"], ops["cost"]["total_tokens"]),
        "sdk_llm_cost_cny": ops["cost"]["estimated_cost_cny"],
        "sdk_case_p95_ms": ops["performance"]["case_p95_ms"],
        "sdk_llm_p95_ms": ops["performance"]["llm_p95_ms"],
        "sdk_llm_call_count": ops["usage"]["llm_call_total"],
        "sdk_llm_success_rate": ops["usage"]["llm_success_rate"],
        "sdk_sls_query_count": ops["usage"]["sls_query_total"],
    }
    count = 0
    for code, val in values.items():
        if not db.get(MetricDefinition, code):
            continue
        existing = db.scalar(
            select(MetricAggregate).where(
                MetricAggregate.metric_code == code,
                MetricAggregate.project_id == project_id,
                MetricAggregate.granularity == "DAY",
                MetricAggregate.period_key == period_key,
            )
        )
        if existing:
            existing.metric_value = Decimal(str(val))
            existing.computed_at = datetime.utcnow()
        else:
            db.add(
                MetricAggregate(
                    metric_code=code,
                    project_id=project_id,
                    granularity="DAY",
                    period_key=period_key,
                    dimensions={"scope": "project"},
                    metric_value=Decimal(str(val)),
                )
            )
        count += 1
    db.commit()
    return count
