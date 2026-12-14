from collections import defaultdict
from datetime import datetime, timedelta
import math
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    DeliveryBatch,
    ProcessRecord,
    TelemetryEvent,
    UiCaseExecRecord,
    UiExecutionRun,
)

# Transparent CNY pricing per 1M tokens: (regex, input_price, output_price)
MODEL_PRICING_CNY_PER_1M: list[tuple[re.Pattern[str], float, float]] = [
    (re.compile(r"doubao.*lite|seed.*lite", re.I), 0.3, 0.6),
    (re.compile(r"doubao.*turbo|seed.*turbo|doubao-seed|doubao.*pro|doubao-1\.5", re.I), 0.8, 2.0),
    (re.compile(r"deepseek-chat|deepseek-v3", re.I), 2.0, 8.0),
    (re.compile(r"deepseek-reasoner|deepseek-r1", re.I), 4.0, 16.0),
    (re.compile(r"qwen.*turbo|qwen.*flash", re.I), 0.3, 0.6),
    (re.compile(r"qwen.*vl|qwen.*max|qwen.*plus", re.I), 2.4, 9.6),
    (re.compile(r"gemini.*flash", re.I), 1.0, 4.0),
    (re.compile(r"gemini.*pro", re.I), 9.0, 36.0),
    (re.compile(r"gpt-4o-mini", re.I), 1.1, 4.4),
    (re.compile(r"gpt-4o|gpt-4\.1", re.I), 18.0, 72.0),
    (re.compile(r"claude", re.I), 21.0, 105.0),
]

CAPABILITY_LABELS: dict[str, str] = {
    "midscene_vision": "Midscene 视觉执行",
    "react_diagnosis": "ReAct 根因排查",
    "silent_audit": "静默异常巡检",
    "ai_translate": "AI 思考翻译",
    "case_generation": "AI 用例生成",
}

TOOL_LABELS: dict[str, str] = {
    "search_network_timeline": "网络时间线检索",
    "read_case_source": "源码定位查阅",
    "get_case_steps": "步骤轨迹回溯",
    "http_sls_query": "阿里云 SLS 查栈",
}


def estimate_cost_cny(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    safe_in = max(0, int(prompt_tokens or 0))
    safe_out = max(0, int(completion_tokens or 0))
    if safe_in == 0 and safe_out == 0:
        return 0.0
    m = (model or "").strip()
    in_price, out_price = 1.0, 3.0
    for pattern, ip, op in MODEL_PRICING_CNY_PER_1M:
        if pattern.search(m):
            in_price, out_price = ip, op
            break
    return round((safe_in * in_price + safe_out * out_price) / 1_000_000.0, 6)


def percentile(values: list[int | float], p: float) -> int:
    if not values:
        return 0
    s = sorted(float(v) for v in values)
    idx = min(len(s) - 1, max(0, math.ceil((p / 100.0) * len(s)) - 1))
    return int(round(s[idx]))


def _safe_num(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or isinstance(val, bool):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _normalize_engine(raw: str) -> str:
    s = (raw or "").strip().lower()
    if "yaml" in s or "midscene" in s:
        return "midscene-yaml"
    return "playwright"


def compute_cost_perf_usage(
    db: Session,
    project_id: str | None = None,
    days: int = 7,
) -> dict[str, Any]:
    """
    Compute actionable Cost (成本), Performance (性能), and Call Volume (调用量)
    metrics by unifying SDK telemetry events, UI execution runs, case records,
    and AI delivery batches with strict deduplication.
    """
    days = max(1, min(90, int(days or 7)))
    now = datetime.utcnow()
    cutoff = now - timedelta(days=days)
    today = now.date()
    day_keys = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    day_set = set(day_keys)

    # 1. Load TelemetryEvents in window
    ev_q = select(TelemetryEvent).where(TelemetryEvent.occurred_at >= cutoff)
    if project_id:
        ev_q = ev_q.where(TelemetryEvent.project_id == project_id)
    events = db.scalars(ev_q.order_by(TelemetryEvent.occurred_at.asc())).all()

    # 2. Load UiExecutionRuns & UiCaseExecRecords in window
    run_q = select(UiExecutionRun).where(UiExecutionRun.started_at >= cutoff)
    if project_id:
        run_q = run_q.where(UiExecutionRun.project_id == project_id)
    runs = db.scalars(run_q.order_by(UiExecutionRun.started_at.desc())).all()
    run_by_id = {r.id: r for r in runs}
    case_records: list[UiCaseExecRecord] = []
    if run_by_id:
        case_records = db.scalars(
            select(UiCaseExecRecord).where(UiCaseExecRecord.run_id.in_(list(run_by_id.keys())))
        ).all()

    # 3. Load DeliveryBatches (AI case generation) in window
    batch_q = select(DeliveryBatch).where(DeliveryBatch.created_at >= cutoff)
    if project_id:
        batch_q = batch_q.where(DeliveryBatch.project_id == project_id)
    batches = db.scalars(batch_q).all()

    # 4. Load ProcessRecords (UI_GEN tokens if any) in window
    proc_q = select(ProcessRecord).where(ProcessRecord.occurred_at >= cutoff)
    if project_id:
        proc_q = proc_q.where(ProcessRecord.project_id == project_id)
    proc_records = db.scalars(proc_q).all()

    # --- Aggregation containers ---
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_tokens = 0
    total_cost_cny = 0.0
    wasted_tokens = 0

    cap_stats: dict[str, dict[str, Any]] = {}
    model_stats: dict[str, dict[str, Any]] = {}

    llm_latencies: list[float] = []
    llm_latencies_by_cap: dict[str, list[float]] = defaultdict(list)
    llm_calls_total = 0
    llm_calls_ok = 0
    llm_calls_timeout = 0
    llm_calls_error = 0

    # Tool calls & SLS queries
    tool_calls_total = 0
    tool_by_name: dict[str, dict[str, Any]] = {}
    sls_query_total = 0
    sls_query_hit = 0

    # Report generation overhead
    report_total_durs: list[float] = []
    report_translate_durs: list[float] = []
    report_diagnose_durs: list[float] = []

    # Daily trend buckets
    daily: dict[str, dict[str, Any]] = {
        k: {
            "case_execs": 0,
            "llm_calls": 0,
            "total_tokens": 0,
            "cost_cny": 0.0,
            "case_durs": [],
            "llm_durs": [],
        }
        for k in day_keys
    }

    # Domain/module ops buckets
    domain_ops_map: dict[str, dict[str, Any]] = {}

    def _touch_domain(dom: str) -> dict[str, Any]:
        key = (dom or "default").strip() or "default"
        if key not in domain_ops_map:
            domain_ops_map[key] = {
                "domain_module": key,
                "case_execs": 0,
                "llm_calls": 0,
                "total_tokens": 0,
                "cost_cny": 0.0,
                "case_durs": [],
            }
        return domain_ops_map[key]

    def _add_llm_metric(
        *,
        capability: str,
        model: str,
        prompt_tok: int,
        comp_tok: int,
        tot_tok: int,
        cost_cny: float | None,
        calls: int,
        latency_ms: float,
        status: str,
        module: str,
        day_key: str,
    ) -> None:
        nonlocal total_prompt_tokens, total_completion_tokens, total_tokens, total_cost_cny
        nonlocal wasted_tokens, llm_calls_total, llm_calls_ok, llm_calls_timeout, llm_calls_error

        p_tok = max(0, int(prompt_tok))
        c_tok = max(0, int(comp_tok))
        t_tok = max(p_tok + c_tok, int(tot_tok))
        if p_tok == 0 and c_tok == 0 and t_tok > 0:
            p_tok = int(round(t_tok * 0.75))
            c_tok = max(0, t_tok - p_tok)
        eff_cost = (
            float(cost_cny)
            if cost_cny is not None and cost_cny > 0
            else estimate_cost_cny(model, p_tok, c_tok)
        )

        total_prompt_tokens += p_tok
        total_completion_tokens += c_tok
        total_tokens += t_tok
        total_cost_cny += eff_cost
        llm_calls_total += calls

        st_low = (status or "ok").lower()
        if st_low in ("ok", "success", "passed"):
            llm_calls_ok += calls
        elif st_low == "timeout":
            llm_calls_timeout += calls
            wasted_tokens += t_tok
        else:
            llm_calls_error += calls
            wasted_tokens += t_tok

        if latency_ms > 0:
            llm_latencies.append(latency_ms)
            llm_latencies_by_cap[capability].append(latency_ms)

        cs = cap_stats.setdefault(
            capability,
            {
                "capability": capability,
                "label": CAPABILITY_LABELS.get(capability, capability),
                "calls": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "cost_cny": 0.0,
            },
        )
        cs["calls"] += calls
        cs["prompt_tokens"] += p_tok
        cs["completion_tokens"] += c_tok
        cs["total_tokens"] += t_tok
        cs["cost_cny"] += eff_cost

        m_name = model or "unknown"
        ms = model_stats.setdefault(
            m_name,
            {
                "model": m_name,
                "calls": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "cost_cny": 0.0,
            },
        )
        ms["calls"] += calls
        ms["prompt_tokens"] += p_tok
        ms["completion_tokens"] += c_tok
        ms["total_tokens"] += t_tok
        ms["cost_cny"] += eff_cost

        dom = _touch_domain(module)
        dom["llm_calls"] += calls
        dom["total_tokens"] += t_tok
        dom["cost_cny"] += eff_cost

        if day_key in day_set:
            daily[day_key]["llm_calls"] += calls
            daily[day_key]["total_tokens"] += t_tok
            daily[day_key]["cost_cny"] += eff_cost
            if latency_ms > 0:
                daily[day_key]["llm_durs"].append(latency_ms)

    # Track runs/cases seen via SDK telemetry to avoid double-counting with UiCaseExecRecord
    sdk_case_keys: set[tuple[str, str]] = set()
    sdk_vision_runs: set[str] = set()
    seen_runs: dict[str, str] = {}  # run_key -> trigger_type

    case_exec_entries: list[dict[str, Any]] = []

    # Process TelemetryEvents
    for ev in events:
        dims = ev.dimensions or {}
        mets = ev.metrics or {}
        day_key = ev.occurred_at.date().isoformat()
        run_key = str(dims.get("run_key") or ev.trace_id or "")
        trigger = str(dims.get("trigger_type") or "CI").upper()

        if ev.event_name == "sdk.llm_call":
            cap = str(dims.get("capability") or "react_diagnosis")
            if cap == "midscene_vision" and run_key:
                sdk_vision_runs.add(run_key)
            _add_llm_metric(
                capability=cap,
                model=str(dims.get("model") or "unknown"),
                prompt_tok=int(_safe_num(mets.get("prompt_tokens"))),
                comp_tok=int(_safe_num(mets.get("completion_tokens"))),
                tot_tok=int(_safe_num(mets.get("total_tokens"))),
                cost_cny=_safe_num(mets.get("estimated_cost_cny"), -1.0)
                if "estimated_cost_cny" in mets
                else None,
                calls=max(1, int(_safe_num(mets.get("call_count"), 1))),
                latency_ms=_safe_num(mets.get("latency_ms")),
                status=str(dims.get("status") or "ok"),
                module=str(dims.get("module") or "default"),
                day_key=day_key,
            )
        elif ev.event_name == "sdk.case_exec":
            cname = str(dims.get("case_name") or dims.get("case_id") or "")
            mod = str(dims.get("module") or "default")
            eng = _normalize_engine(str(dims.get("engine") or "playwright"))
            dur = int(_safe_num(mets.get("duration_ms")))
            retries = int(_safe_num(mets.get("retry_count")))
            ai_calls = int(_safe_num(mets.get("ai_call_count")))
            if run_key and cname:
                sdk_case_keys.add((run_key, cname))
            if retries > 0:
                wasted_tokens += int(_safe_num(mets.get("total_tokens")))
            case_exec_entries.append(
                {
                    "case_name": cname or "未命名用例",
                    "module": mod,
                    "engine": eng,
                    "duration_ms": dur,
                    "status": str(dims.get("status") or "passed").lower(),
                    "ai_call_count": ai_calls,
                    "retry_count": retries,
                    "day_key": day_key,
                }
            )
        elif ev.event_name == "sdk.tool_call":
            tname = str(dims.get("tool_name") or "unknown")
            dur = _safe_num(mets.get("duration_ms"))
            st = str(dims.get("status") or "ok").lower()
            tool_calls_total += 1
            tb = tool_by_name.setdefault(
                tname,
                {
                    "tool_name": tname,
                    "label": TOOL_LABELS.get(tname, tname),
                    "calls": 0,
                    "error_calls": 0,
                    "blocked_calls": 0,
                    "durs": [],
                },
            )
            tb["calls"] += 1
            if st == "error":
                tb["error_calls"] += 1
            elif st == "blocked":
                tb["blocked_calls"] += 1
            if dur >= 0:
                tb["durs"].append(dur)
            if tname == "http_sls_query":
                sls_query_total += 1
                if dims.get("sls_hit") is True:
                    sls_query_hit += 1
        elif ev.event_name == "sdk.report_generated":
            if run_key:
                seen_runs.setdefault(run_key, trigger)
            t_ms = _safe_num(mets.get("total_ms"))
            tr_ms = _safe_num(mets.get("translate_ms"))
            dg_ms = _safe_num(mets.get("diagnose_ms"))
            if t_ms > 0:
                report_total_durs.append(t_ms)
            if tr_ms > 0:
                report_translate_durs.append(tr_ms)
            if dg_ms > 0:
                report_diagnose_durs.append(dg_ms)
        elif ev.event_name == "sdk.run_completed":
            if run_key:
                seen_runs.setdefault(run_key, trigger)

    # Merge UiExecutionRun + UiCaseExecRecord (only adding items not already reported via SDK events)
    for r in runs:
        seen_runs[r.run_key] = (r.trigger_type or "CI").upper()

    for rec in case_records:
        parent_run = run_by_id.get(rec.run_id)
        if not parent_run:
            continue
        rk = parent_run.run_key
        day_key = parent_run.started_at.date().isoformat()
        if (rk, rec.case_name) not in sdk_case_keys:
            eng = _normalize_engine(rec.engine_type)
            case_exec_entries.append(
                {
                    "case_name": rec.case_name,
                    "module": rec.module_name or "default",
                    "engine": eng,
                    "duration_ms": int(rec.duration_ms or 0),
                    "status": (rec.status or "PASSED").lower(),
                    "ai_call_count": int(_safe_num((rec.ai_token_usage or {}).get("calls"), 0)),
                    "retry_count": int(rec.retry_count or 0),
                    "day_key": day_key,
                }
            )
        # Fallback Midscene token usage if no sdk.llm_call(midscene_vision) was logged for this run
        tok_usage = rec.ai_token_usage or {}
        if rk not in sdk_vision_runs and tok_usage:
            p_tok = int(_safe_num(tok_usage.get("prompt_tokens")))
            c_tok = int(_safe_num(tok_usage.get("completion_tokens")))
            t_tok = int(_safe_num(tok_usage.get("total_tokens"), p_tok + c_tok))
            if t_tok > 0:
                _add_llm_metric(
                    capability="midscene_vision",
                    model=str(tok_usage.get("model") or "midscene-vision"),
                    prompt_tok=p_tok,
                    comp_tok=c_tok,
                    tot_tok=t_tok,
                    cost_cny=None,
                    calls=max(1, int(_safe_num(tok_usage.get("calls"), 1))),
                    latency_ms=float(rec.duration_ms or 0),
                    status="ok" if (rec.status or "").upper() == "PASSED" else "error",
                    module=rec.module_name or "default",
                    day_key=day_key,
                )

    # Merge DeliveryBatch (external AI case generation cost)
    for b in batches:
        t_tok = int(b.prompt_tokens or 0) + int(b.completion_tokens or 0)
        if t_tok <= 0:
            continue
        _add_llm_metric(
            capability="case_generation",
            model=b.model_name or "external-llm",
            prompt_tok=int(b.prompt_tokens or 0),
            comp_tok=int(b.completion_tokens or 0),
            tot_tok=t_tok,
            cost_cny=None,
            calls=1,
            latency_ms=float(b.duration_ms or 0),
            status="ok" if (b.status or "").upper() == "SUCCESS" else "error",
            module="用例生成",
            day_key=b.created_at.date().isoformat(),
        )

    # Merge ProcessRecord UI_GEN tokens if present and not zero
    for pr in proc_records:
        if pr.stage == "UI_GEN" and (pr.input_tokens > 0 or pr.output_tokens > 0):
            model_name = str((pr.extra_dims or {}).get("model") or "case-gen-llm")
            _add_llm_metric(
                capability="case_generation",
                model=model_name,
                prompt_tok=int(pr.input_tokens or 0),
                comp_tok=int(pr.output_tokens or 0),
                tot_tok=int(pr.input_tokens or 0) + int(pr.output_tokens or 0),
                cost_cny=None,
                calls=1,
                latency_ms=float(pr.duration_ms or 0),
                status="ok" if (pr.status or "").upper() == "SUCCESS" else "error",
                module=pr.domain_module or "default",
                day_key=pr.occurred_date,
            )

    # Aggregate case execution performance & domain counts
    all_case_durs: list[int] = []
    engine_durs: dict[str, list[int]] = defaultdict(list)
    for item in case_exec_entries:
        dur = max(0, int(item["duration_ms"]))
        all_case_durs.append(dur)
        engine_durs[item["engine"]].append(dur)

        dom = _touch_domain(item["module"])
        dom["case_execs"] += 1
        dom["case_durs"].append(dur)

        dk = item["day_key"]
        if dk in day_set:
            daily[dk]["case_execs"] += 1
            daily[dk]["case_durs"].append(dur)

    total_case_execs = len(case_exec_entries)
    total_runs = len(seen_runs)

    # Trigger distribution
    trigger_counter: dict[str, int] = defaultdict(int)
    for trig in seen_runs.values():
        trigger_counter[trig] += 1

    # Format breakdowns
    by_capability = []
    for cs in sorted(cap_stats.values(), key=lambda x: -x["cost_cny"]):
        cap_durs = llm_latencies_by_cap.get(cs["capability"], [])
        by_capability.append(
            {
                "capability": cs["capability"],
                "label": cs["label"],
                "calls": cs["calls"],
                "total_tokens": cs["total_tokens"],
                "cost_cny": round(cs["cost_cny"], 4),
                "cost_pct": round(cs["cost_cny"] / total_cost_cny * 100, 1) if total_cost_cny > 0 else 0.0,
                "p50_ms": percentile(cap_durs, 50),
                "p95_ms": percentile(cap_durs, 95),
            }
        )

    by_model = [
        {
            "model": ms["model"],
            "calls": ms["calls"],
            "prompt_tokens": ms["prompt_tokens"],
            "completion_tokens": ms["completion_tokens"],
            "total_tokens": ms["total_tokens"],
            "cost_cny": round(ms["cost_cny"], 4),
            "cost_pct": round(ms["cost_cny"] / total_cost_cny * 100, 1) if total_cost_cny > 0 else 0.0,
        }
        for ms in sorted(model_stats.values(), key=lambda x: -x["cost_cny"])
    ]

    by_engine = []
    for eng, durs in sorted(engine_durs.items(), key=lambda x: -len(x[1])):
        by_engine.append(
            {
                "engine": eng,
                "label": "Midscene YAML" if eng == "midscene-yaml" else "Playwright",
                "count": len(durs),
                "avg_ms": int(round(sum(durs) / len(durs))) if durs else 0,
                "p50_ms": percentile(durs, 50),
                "p95_ms": percentile(durs, 95),
            }
        )

    slow_cases = sorted(
        [
            {
                "case_name": item["case_name"],
                "module": item["module"],
                "engine": item["engine"],
                "duration_ms": item["duration_ms"],
                "status": item["status"],
                "ai_call_count": item["ai_call_count"],
            }
            for item in case_exec_entries
            if item["duration_ms"] > 0
        ],
        key=lambda x: -x["duration_ms"],
    )[:5]

    by_tool = [
        {
            "tool_name": tb["tool_name"],
            "label": tb["label"],
            "calls": tb["calls"],
            "error_calls": tb["error_calls"],
            "blocked_calls": tb["blocked_calls"],
            "avg_ms": int(round(sum(tb["durs"]) / len(tb["durs"]))) if tb["durs"] else 0,
            "p95_ms": percentile(tb["durs"], 95),
        }
        for tb in sorted(tool_by_name.values(), key=lambda x: -x["calls"])
    ]

    by_trigger = [
        {"trigger": k, "count": v}
        for k, v in sorted(trigger_counter.items(), key=lambda x: -x[1])
    ]

    daily_ops_trend = [
        {
            "date": dk[5:],
            "full_date": dk,
            "case_execs": daily[dk]["case_execs"],
            "llm_calls": daily[dk]["llm_calls"],
            "total_tokens": daily[dk]["total_tokens"],
            "cost_cny": round(daily[dk]["cost_cny"], 4),
            "case_p95_ms": percentile(daily[dk]["case_durs"], 95),
            "llm_p95_ms": percentile(daily[dk]["llm_durs"], 95),
        }
        for dk in day_keys
    ]

    domain_ops = [
        {
            "domain_module": d["domain_module"],
            "case_execs": d["case_execs"],
            "llm_calls": d["llm_calls"],
            "total_tokens": d["total_tokens"],
            "cost_cny": round(d["cost_cny"], 4),
            "case_p95_ms": percentile(d["case_durs"], 95),
        }
        for d in sorted(domain_ops_map.values(), key=lambda x: -(x["cost_cny"] + x["case_execs"] * 0.0001))
    ]

    return {
        "window_days": days,
        "cost": {
            "total_tokens": total_tokens,
            "prompt_tokens": total_prompt_tokens,
            "completion_tokens": total_completion_tokens,
            "estimated_cost_cny": round(total_cost_cny, 4),
            "avg_cost_per_case_cny": round(total_cost_cny / total_case_execs, 4)
            if total_case_execs
            else 0.0,
            "avg_tokens_per_case": int(round(total_tokens / total_case_execs))
            if total_case_execs
            else 0,
            "wasted_tokens": wasted_tokens,
            "wasted_ratio_pct": round(wasted_tokens / total_tokens * 100, 1)
            if total_tokens > 0
            else 0.0,
            "by_capability": by_capability,
            "by_model": by_model,
        },
        "performance": {
            "case_avg_ms": int(round(sum(all_case_durs) / len(all_case_durs)))
            if all_case_durs
            else 0,
            "case_p50_ms": percentile(all_case_durs, 50),
            "case_p95_ms": percentile(all_case_durs, 95),
            "llm_avg_ms": int(round(sum(llm_latencies) / len(llm_latencies)))
            if llm_latencies
            else 0,
            "llm_p50_ms": percentile(llm_latencies, 50),
            "llm_p95_ms": percentile(llm_latencies, 95),
            "report_avg_ms": int(round(sum(report_total_durs) / len(report_total_durs)))
            if report_total_durs
            else 0,
            "report_translate_avg_ms": int(
                round(sum(report_translate_durs) / len(report_translate_durs))
            )
            if report_translate_durs
            else 0,
            "report_diagnose_avg_ms": int(
                round(sum(report_diagnose_durs) / len(report_diagnose_durs))
            )
            if report_diagnose_durs
            else 0,
            "by_engine": by_engine,
            "slow_cases": slow_cases,
        },
        "usage": {
            "total_runs": total_runs,
            "total_case_execs": total_case_execs,
            "llm_call_total": llm_calls_total,
            "llm_calls_ok": llm_calls_ok,
            "llm_calls_timeout": llm_calls_timeout,
            "llm_calls_error": llm_calls_error,
            "llm_success_rate": round(llm_calls_ok / llm_calls_total * 100, 1)
            if llm_calls_total
            else 100.0,
            "react_tool_calls": tool_calls_total,
            "sls_query_total": sls_query_total,
            "sls_query_hit": sls_query_hit,
            "sls_hit_rate": round(sls_query_hit / sls_query_total * 100, 1)
            if sls_query_total
            else 0.0,
            "by_trigger": by_trigger,
            "by_tool": by_tool,
        },
        "daily_ops_trend": daily_ops_trend,
        "domain_ops": domain_ops,
    }
