"""Observability aggregation engine & flattened AgentOps workitems projector."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
import math
from typing import Any

from app.evaluation.types import (
    BADCASE_CAUSE_LABELS,
    BADCASE_CAUSES,
    WORKITEM_TASK_TYPE_LABELS,
    format_iso_utc,
    parse_iso_utc,
    utcnow_naive,
)

AGENT_DISPLAY_NAMES: dict[str, tuple[str, str]] = {
    "ui-exec-agent": ("UI 执行与视觉 Agent", "业务"),
    "autocase-agent": ("AutoCase 生成 Agent", "业务"),
    "failure-diag-agent": ("失败排查 Agent", "业务"),
    "manual-case-gen-agent": ("手工用例生成 Agent", "业务"),
    "evaluator-judge-agent": ("评测裁判 Agent", "评测"),
    "automation-digital-human": ("AutoCase 生成 Agent", "业务"),
    "qualityhub_evaluator": ("评测裁判 Agent", "评测"),
}

WINDOW_DAYS_MAP: dict[str, int] = {
    "24h": 1,
    "7d": 7,
    "30d": 30,
    "90d": 90,
}


def _pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(float(v) for v in values)
    idx = min(len(ordered) - 1, max(0, math.ceil((p / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


def _agent_meta(agent_key: str, role_hint: str = "") -> tuple[str, str]:
    key = (agent_key or "unknown-agent").strip()
    if key in AGENT_DISPLAY_NAMES:
        name, role = AGENT_DISPLAY_NAMES[key]
        return name, ("评测" if role_hint == "evaluator" else role)
    role = "评测" if (role_hint == "evaluator" or "eval" in key.lower()) else "业务"
    return key, role


def _infer_task_type(wf: dict[str, Any]) -> str:
    wdata = wf.get("data") or {}
    tt = str(wdata.get("task_type") or "").strip().lower()
    if tt in WORKITEM_TASK_TYPE_LABELS:
        return tt
    scene = str(wdata.get("scene") or "").lower()
    title = str(wf.get("title") or "").lower()
    if "manual" in scene or "手工" in title:
        return "manual_gen"
    if "exec" in scene or "regression" in scene or "回归" in title or "冒烟" in title:
        return "case_exec"
    return "case_gen"


def _normalize_workitem_status(raw_status: str) -> tuple[str, str]:
    s = (raw_status or "").strip().lower()
    if s in ("failed", "blocked", "gate_blocked", "defect_found", "发现缺陷", "闸门拦截", "异常"):
        if "缺陷" in s or s == "defect_found":
            return "failed", "发现缺陷"
        if "闸门" in s or s == "gate_blocked":
            return "failed", "闸门拦截"
        return "failed", "异常 / 拦截"
    if s in ("waiting", "waiting_human", "待补充"):
        return "waiting", "待补充"
    if s in ("warning", "alert", "执行告警"):
        return "warning", "执行告警"
    if s in ("running", "queued", "执行中"):
        return "waiting", "执行中"
    return "delivered", "已交付"


def _filter_by_window(facts: list[dict[str, Any]], window: str | None) -> list[dict[str, Any]]:
    if not window or window not in WINDOW_DAYS_MAP:
        return facts
    # Find latest timestamp across time-series facts so historical snapshots still show sensible relative windows
    dated = [
        parse_iso_utc(f.get("occurred_at"))
        for f in facts
        if f.get("kind") not in ("ledger", "product", "scope")
    ]
    valid_dates = [d for d in dated if d is not None]
    anchor = max(valid_dates) if valid_dates else utcnow_naive()
    cutoff_start = anchor - timedelta(days=WINDOW_DAYS_MAP[window])
    result: list[dict[str, Any]] = []
    for f in facts:
        if f.get("kind") in ("ledger", "product", "scope", "feishu_tag_metric", "requirement"):
            result.append(f)
            continue
        dt = parse_iso_utc(f.get("occurred_at"))
        if dt is None or dt >= cutoff_start:
            result.append(f)
    return result


def build_flattened_workitems(
    facts: list[dict[str, Any]],
    reviews: dict[tuple[str, str], dict[str, Any]],
    case_summaries: dict[str, dict[str, Any]] | None = None,
    *,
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
    """
    Project flattened AgentOps / AutoWonder Workitems (NEVER raw Feishu defects).
    Each row fuses workitem metadata + Evaluator output summary + human review overrides.
    """
    scoped_facts = _filter_by_window(facts, window)
    case_summaries = case_summaries or {}

    workitem_facts = [f for f in scoped_facts if f.get("kind") == "workitem"]
    product_names: dict[str, str] = {}
    for pf in scoped_facts:
        if pf.get("kind") == "product":
            product_names[str(pf["object_id"])] = str(pf.get("title") or pf["object_id"])

    # Index facts by workitem_id
    by_wi: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for f in scoped_facts:
        wid = str(f.get("workitem_id") or "").strip()
        if not wid and f.get("kind") == "workitem":
            wid = str(f["object_id"])
        if wid:
            by_wi[wid][str(f.get("kind"))].append(f)

    # Synthesize workitem rows if facts have workitem_id without explicit workitem fact
    explicit_wids = {str(wf["object_id"]) for wf in workitem_facts}
    for wid, groups in by_wi.items():
        if wid and wid not in explicit_wids and any(
            groups.get(k) for k in ("case", "attempt", "dispatch", "manual_gen_output")
        ):
            sample = (
                (groups.get("case") or groups.get("attempt") or groups.get("dispatch") or groups.get("manual_gen_output"))[0]
            )
            workitem_facts.append(
                {
                    "kind": "workitem",
                    "object_id": wid,
                    "version": 1,
                    "occurred_at": sample.get("occurred_at") or "",
                    "title": f"AgentOps 工单 {wid}",
                    "workitem_id": wid,
                    "product_id": sample.get("product_id") or "",
                    "module": sample.get("module") or "",
                    "requirement_id": sample.get("requirement_id") or "",
                    "agent": sample.get("agent") or "autocase-agent",
                    "status": "delivered",
                    "duration_ms": sample.get("duration_ms") or 0,
                    "data": {"task_type": "manual_gen" if groups.get("manual_gen_output") else "case_gen"},
                }
            )

    projected: list[dict[str, Any]] = []
    for wf in workitem_facts:
        wid = str(wf["object_id"])
        wdata = wf.get("data") or {}
        wrev = reviews.get(("workitem", wid), {})
        groups = by_wi.get(wid, {})

        t_type = _infer_task_type(wf)
        norm_status, status_label = _normalize_workitem_status(str(wdata.get("state") or wf.get("status") or "delivered"))
        if wdata.get("status_label"):
            status_label = str(wdata["status_label"])

        # Calls, cost, tokens, primary model
        calls = [
            c for c in groups.get("call", [])
            if str((c.get("data") or {}).get("role") or "business").lower() != "evaluator"
        ]
        total_cost = 0.0
        total_in_tok = 0
        total_out_tok = 0
        model_counts: dict[str, int] = defaultdict(int)
        for cf in calls:
            cd = cf.get("data") or {}
            if isinstance(cd.get("cost"), (int, float)):
                total_cost += float(cd["cost"])
            if isinstance(cd.get("input_tokens"), (int, float)):
                total_in_tok += int(cd["input_tokens"])
            if isinstance(cd.get("output_tokens"), (int, float)):
                total_out_tok += int(cd["output_tokens"])
            m = str(cd.get("model") or "").strip()
            if m:
                model_counts[m] += 1
        primary_model = (
            max(model_counts.items(), key=lambda x: x[1])[0]
            if model_counts
            else str(wdata.get("model") or "deepseek-v3")
        )

        # Stage spans & primary bottleneck stage
        stage_spans = sorted(
            groups.get("stage_span", []),
            key=lambda s: int((s.get("data") or {}).get("start_ms") or 0),
        )
        if stage_spans:
            top_span = max(stage_spans, key=lambda s: int(s.get("duration_ms") or (s.get("data") or {}).get("duration_ms") or 0))
            primary_stage_key = str((top_span.get("data") or {}).get("stage_key") or top_span.get("stage") or "")
            primary_stage_label = str((top_span.get("data") or {}).get("stage_label") or top_span.get("title") or primary_stage_key)
            span_total_ms = sum(int(s.get("duration_ms") or (s.get("data") or {}).get("duration_ms") or 0) for s in stage_spans)
        else:
            primary_stage_key = str(wf.get("stage") or "")
            primary_stage_label = primary_stage_key or "端到端执行"
            span_total_ms = 0

        dur_ms = int(wf.get("duration_ms") or 0)
        if not dur_ms:
            st_dt = parse_iso_utc(wdata.get("started_at") or wf.get("occurred_at"))
            fn_dt = parse_iso_utc(wdata.get("finished_at"))
            if st_dt and fn_dt and fn_dt >= st_dt:
                dur_ms = int((fn_dt - st_dt).total_seconds() * 1000)
            elif span_total_ms > 0:
                dur_ms = span_total_ms

        # Cause (workitem review override > linked badcase review override > badcase data > NONE)
        badcases = groups.get("badcase", [])
        eff_cause = "NONE"
        if wrev.get("cause"):
            eff_cause = str(wrev["cause"]).upper()
        elif badcases:
            bc = badcases[0]
            bcrev = reviews.get(("badcase", str(bc["object_id"])), {})
            eff_cause = str(bcrev.get("cause") or (bc.get("data") or {}).get("cause") or "UNKNOWN").upper()
        elif wdata.get("cause"):
            eff_cause = str(wdata["cause"]).upper()

        cause_label = (
            f"{eff_cause} · {BADCASE_CAUSE_LABELS.get(eff_cause, eff_cause)}"
            if eff_cause in BADCASE_CAUSE_LABELS
            else "正常交付"
        )

        # Evaluator output summary & cards derived automatically from workitem facts!
        cases_in_wi = groups.get("case", [])
        atts_in_wi = groups.get("attempt", [])
        alerts_in_wi = groups.get("alert", [])
        manual_outs = groups.get("manual_gen_output", [])
        dlgs_in_wi = groups.get("dialogue_change", [])
        feishu_tags = list(wdata.get("feishu_created_tags") or [])

        if t_type == "manual_gen":
            gen_c = sum(int((m.get("data") or {}).get("generated_cases") or 0) for m in manual_outs)
            ad_c = sum(int((m.get("data") or {}).get("adopted_cases") or 0) for m in manual_outs)
            tr_c = sum(int((m.get("data") or {}).get("traced_cases") or 0) for m in manual_outs)
            ad_rate = round(ad_c / gen_c * 100, 1) if gen_c > 0 else 0.0
            tr_rate = round(tr_c / gen_c * 100, 1) if gen_c > 0 else 0.0
            eval_summary = f"产出 {gen_c} 条 · 采纳率 {ad_rate:.0f}% · 溯源 {tr_rate:.0f}%" if gen_c else "待补充手工用例评估数据"
            eval_cards = [
                {"k": "生成手工用例", "v": f"{gen_c} 条"},
                {"k": "测试同学采纳率", "v": f"{ad_rate:.1f}% ({ad_c}/{gen_c})" if gen_c else "—"},
                {"k": "PRD 证据溯源率", "v": f"{tr_rate:.0f}%" if gen_c else "—"},
            ]
        elif t_type == "case_exec":
            tot_a = len(atts_in_wi)
            pass_a = sum(1 for a in atts_in_wi if str((a.get("data") or {}).get("result") or "").upper() == "PASSED")
            pass_pct = round(pass_a / tot_a * 100, 1) if tot_a > 0 else float(wdata.get("pass_rate") or 0.0)
            true_alerts = sum(
                1
                for al in alerts_in_wi
                if str(reviews.get(("alert", str(al["object_id"])), {}).get("verdict") or (al.get("data") or {}).get("verdict") or "").upper() == "TRUE"
            )
            pushed_bugs = int(wdata.get("feishu_bugs_created") or true_alerts or 0)
            silent_cnt = int(wdata.get("silent_alerts") or 0)
            if pushed_bugs > 0:
                eval_summary = f"通过 {pass_pct:.0f}% · 自动建飞书缺陷 {pushed_bugs} 个"
            elif silent_cnt > 0:
                eval_summary = f"通过 {pass_pct:.0f}% · 静默巡检拦截 {silent_cnt} 告警"
            else:
                eval_summary = f"通过 {pass_pct:.0f}% ({pass_a}/{tot_a})" if tot_a else "待汇总执行结果"
            eval_cards = [
                {"k": "回归通过率", "v": f"{pass_pct:.1f}% ({pass_a}/{tot_a})" if tot_a else f"{pass_pct:.1f}%"},
                {"k": "有效告警 / 巡检", "v": f"{true_alerts}/{len(alerts_in_wi)}" if alerts_in_wi else (f"静默 {silent_cnt} 条" if silent_cnt else "0")},
                {"k": "推送飞书缺陷", "v": f"{pushed_bugs} 单（已打标）" if pushed_bugs else "未建缺陷"},
            ]
        else:
            in_scope_c = [c for c in cases_in_wi if str((c.get("data") or {}).get("scope") or "IN_SCOPE").upper() != "OUT_OF_SCOPE"]
            n_tot = len(in_scope_c)
            r1_ok = sum(1 for c in in_scope_c if (case_summaries.get(str(c["object_id"])) or {}).get("first_pass") is True)
            r2_ok = sum(1 for c in in_scope_c if (case_summaries.get(str(c["object_id"])) or {}).get("second_pass") is True)
            merged_c = sum(1 for c in in_scope_c if (case_summaries.get(str(c["object_id"])) or {}).get("merged") is True)
            if n_tot > 0:
                r1_pct = round(r1_ok / n_tot * 100)
                r2_pct = round(r2_ok / n_tot * 100) if any((case_summaries.get(str(c["object_id"])) or {}).get("second_pass") is not None for c in in_scope_c) else None
                eval_summary = (
                    f"R1 {r1_pct}% · R2 {r2_pct}% · 合入 {merged_c}/{n_tot}"
                    if r2_pct is not None
                    else f"R1 {r1_pct}% · 合入 {merged_c}/{n_tot}"
                )
                if dlgs_in_wi:
                    eval_summary += f" · 对话更新 {len(dlgs_in_wi)} 次"
                eval_cards = [
                    {"k": "待自动化全集 N", "v": f"{n_tot} 条"},
                    {"k": "首轮 / 二轮通过率", "v": f"{r1_pct}% / {r2_pct}%" if r2_pct is not None else f"{r1_pct}% / 未入二轮"},
                    {"k": "实际合入确认", "v": f"{merged_c} 条 ({round(merged_c / n_tot * 100)}%)"},
                ]
            else:
                eval_summary = str(wdata.get("eval_summary") or "待评估")
                eval_cards = [
                    {"k": "待自动化全集 N", "v": "0 条"},
                    {"k": "首轮 / 二轮通过率", "v": "—"},
                    {"k": "实际合入确认", "v": "—"},
                ]

        # Evaluation state (human review override takes highest precedence!)
        default_eval_state = "待复核" if (norm_status in ("failed", "waiting", "warning") or eff_cause in ("SCRIPT", "KNOWLEDGE", "ENV", "UNKNOWN")) else "已评估"
        eval_state = str(wrev.get("eval_state") or wdata.get("eval_state") or default_eval_state)

        ag_key = str(wf.get("agent") or "autocase-agent")
        ag_name, ag_role = _agent_meta(ag_key, str(wdata.get("role") or ""))
        prod_id = str(wf.get("product_id") or "")
        prod_name = product_names.get(prod_id) or str(wdata.get("product_name") or prod_id or "默认产品线")
        wi_env = str(wdata.get("env") or "staging")
        dispatches_cnt = max(1, len(groups.get("dispatch", [])) or int(wdata.get("dispatches") or 1))
        total_tok = total_in_tok + total_out_tok

        projected.append(
            {
                "workitem_id": wid,
                "version": int(wf.get("version") or 1),
                "task_type": t_type,
                "task_type_label": WORKITEM_TASK_TYPE_LABELS.get(t_type, t_type),
                "title": str(wf.get("title") or wid),
                "project_name": prod_name,
                "product_id": prod_id,
                "module": str(wf.get("module") or ""),
                "requirement_id": str(wf.get("requirement_id") or ""),
                "agent": ag_key,
                "agent_name": ag_name,
                "agent_role": ag_role,
                "model": primary_model,
                "env": wi_env,
                "stage": primary_stage_key,
                "stage_label": primary_stage_label,
                "status": norm_status,
                "status_label": status_label,
                "cause": eff_cause,
                "cause_label": cause_label,
                "dispatches": dispatches_cnt,
                "duration_ms": dur_ms,
                "cost": round(total_cost, 4),
                "tokens": total_tok,
                "input_tokens": total_in_tok,
                "output_tokens": total_out_tok,
                "eval_summary": eval_summary,
                "eval_state": eval_state,
                "eval_cards": eval_cards,
                "feishu_created_tags": feishu_tags,
                "dialogue_change_count": len(dlgs_in_wi),
                "occurred_at": wf.get("occurred_at") or "",
            }
        )

    # Apply base filters (ignoring task_type first to compute Tab badge counts accurately)
    def _match(item: dict[str, Any], check_task_type: bool) -> bool:
        if check_task_type and task_type and task_type != "all" and item["task_type"] != task_type:
            return False
        if status and status != "all" and item["status"] != status:
            return False
        if cause and cause != "all" and item["cause"] != cause.upper():
            return False
        if agent and agent != "all" and item["agent"] != agent:
            return False
        if model and model != "all" and item["model"] != model:
            return False
        if stage and stage != "all" and item["stage"] != stage:
            return False
        if product_id and product_id != "all" and item["product_id"] != product_id:
            return False
        if env and env != "all" and item["env"] != env:
            return False
        if keyword and keyword.strip():
            q = keyword.strip().lower()
            hay = f"{item['workitem_id']} {item['title']} {item['project_name']} {item['agent_name']} {item['eval_summary']} {item['requirement_id']}".lower()
            if q not in hay:
                return False
        return True

    base_matched = [it for it in projected if _match(it, check_task_type=False)]
    counts = {
        "all": len(base_matched),
        "case_gen": sum(1 for x in base_matched if x["task_type"] == "case_gen"),
        "case_exec": sum(1 for x in base_matched if x["task_type"] == "case_exec"),
        "manual_gen": sum(1 for x in base_matched if x["task_type"] == "manual_gen"),
    }

    filtered = [it for it in base_matched if _match(it, check_task_type=True)]
    filtered.sort(key=lambda x: (str(x.get("occurred_at") or ""), x["workitem_id"]), reverse=True)

    total = len(filtered)
    page = max(1, int(page))
    page_size = max(1, min(200, int(page_size)))
    sliced = filtered[(page - 1) * page_size : page * page_size]

    return {
        "items": sliced,
        "counts": counts,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def build_workitem_detail_payload(
    workitem_id: str,
    facts: list[dict[str, Any]],
    reviews: dict[tuple[str, str], dict[str, Any]],
    case_summaries: dict[str, dict[str, Any]],
    annotations: list[dict[str, Any]],
    signals: list[dict[str, Any]],
) -> dict[str, Any] | None:
    proj = build_flattened_workitems(facts, reviews, case_summaries, page=1, page_size=500)
    summary = next((x for x in proj["items"] if x["workitem_id"] == workitem_id), None)
    if summary is None:
        return None

    rel_facts = [
        f for f in facts
        if str(f.get("workitem_id") or "") == workitem_id or (f.get("kind") == "workitem" and str(f.get("object_id")) == workitem_id)
    ]

    # Execution stage timing waterfall
    stage_facts = sorted(
        [f for f in rel_facts if f.get("kind") == "stage_span"],
        key=lambda s: int((s.get("data") or {}).get("start_ms") or 0),
    )
    spans = [
        {
            "stage_key": str((sf.get("data") or {}).get("stage_key") or sf.get("stage") or ""),
            "stage_label": str((sf.get("data") or {}).get("stage_label") or sf.get("title") or "执行环节"),
            "start_ms": int((sf.get("data") or {}).get("start_ms") or 0),
            "duration_ms": int(sf.get("duration_ms") or (sf.get("data") or {}).get("duration_ms") or 0),
        }
        for sf in stage_facts
    ]

    # User dialogue / reply changes extracted automatically
    dialogue_changes = [
        {
            "id": str(df["object_id"]),
            "occurred_at": df.get("occurred_at") or "",
            "summary": str((df.get("data") or {}).get("summary") or df.get("title") or ""),
            "operator": str((df.get("data") or {}).get("operator") or "用户"),
            "modified_cases": list((df.get("data") or {}).get("modified_cases") or []),
            "data_changes": list((df.get("data") or {}).get("data_changes") or []),
        }
        for df in sorted(
            [f for f in rel_facts if f.get("kind") == "dialogue_change"],
            key=lambda x: str(x.get("occurred_at") or ""),
        )
    ]

    # Activity timeline (dispatches, problems, releases, dialogue_changes, badcases, alerts, manual outputs)
    activities: list[dict[str, Any]] = []
    kind_src_map = {
        "workitem": "AgentOps 工单创建",
        "dispatch": "AgentOps 派发",
        "problem": "AgentOps 提问 / 待补充",
        "release": "人工答复 & 放行",
        "dialogue_change": "用户工单对话变更",
        "badcase": "失败排查 / 评估归因",
        "alert": "执行告警推送",
        "delivery": "代码合入 master 交付",
        "manual_gen_output": "手工用例生成评估",
    }
    for f in sorted(rel_facts, key=lambda x: str(x.get("occurred_at") or "")):
        k = str(f.get("kind") or "")
        if k not in kind_src_map:
            continue
        fd = f.get("data") or {}
        text = str(fd.get("summary") or fd.get("symptom") or fd.get("validation_reason") or f.get("title") or f["object_id"])
        activities.append(
            {
                "kind": k,
                "source": kind_src_map[k],
                "occurred_at": f.get("occurred_at") or "",
                "text": text,
            }
        )

    wi_anns = [a for a in annotations if a.get("object_id") == workitem_id or a.get("kind") == "workitem"]
    return {
        "workitem": summary,
        "spans": spans,
        "dialogue_changes": dialogue_changes,
        "activities": activities,
        "annotations": wi_anns,
        "quality_signals": signals,
    }


def build_observability_payload(
    facts: list[dict[str, Any]],
    reviews: dict[tuple[str, str], dict[str, Any]],
    gen_res: dict[str, Any],
    biz_res: dict[str, Any],
    *,
    window: str = "7d",
    env: str | None = None,
) -> dict[str, Any]:
    """
    Build unified 6-dashboard observability data strictly from live EvalFact + EvalAnnotation:
      1. perf         (Pluggable stages + Agent latency + top 2-3 Models + slow workitems)
      2. cost         (Business vs Evaluator Agents + daily stacked by Agent/Model + Model ledger)
      3. usage        (Runs + LLM/Tool calls + Tokens + error rate + daily by Agent)
      4. tool_metrics (Case Generation + Automation Execution)
      5. biz_outcomes (Product coverage + Core Req coverage + Feishu tag-aggregate recall + Manual adoption + Agent contribution)
    """
    scoped = _filter_by_window(facts, window)
    if env and env != "all":
        scoped = [
            f for f in scoped
            if f.get("kind") in ("ledger", "product", "feishu_tag_metric", "requirement")
            or str((f.get("data") or {}).get("env") or "staging") == env
        ]

    # Collect dates axis (up to 7 buckets for crisp visual charts)
    raw_dates = sorted(
        {
            str(f.get("occurred_at") or "")[:10]
            for f in scoped
            if f.get("kind") not in ("ledger", "product", "scope") and len(str(f.get("occurred_at") or "")) >= 10
        }
    )
    dates = raw_dates[-7:] if raw_dates else [utcnow_naive().date().isoformat()]
    date_labels = [d[5:] if len(d) >= 10 else d for d in dates]
    date_idx = {d: i for i, d in enumerate(dates)}

    # --- 1. Pluggable Execution Stages (Performance) ---
    stage_spans = [f for f in scoped if f.get("kind") == "stage_span"]
    stage_buckets: dict[str, dict[str, Any]] = {}
    total_stage_dur = 0.0
    for sf in stage_spans:
        sd = sf.get("data") or {}
        skey = str(sd.get("stage_key") or sf.get("stage") or "").strip()
        if not skey:
            continue
        slabel = str(sd.get("stage_label") or sf.get("title") or skey)
        dur = float(sf.get("duration_ms") or sd.get("duration_ms") or 0)
        b = stage_buckets.setdefault(
            skey,
            {
                "stage_key": skey,
                "stage_label": slabel,
                "durs": [],
                "total_ms": 0.0,
                "daily_ms": [0.0] * len(dates),
                "daily_cnt": [0] * len(dates),
            },
        )
        b["durs"].append(dur)
        b["total_ms"] += dur
        total_stage_dur += dur
        day = str(sf.get("occurred_at") or "")[:10]
        if day in date_idx:
            di = date_idx[day]
            b["daily_ms"][di] += dur
            b["daily_cnt"][di] += 1

    stages_out: list[dict[str, Any]] = []
    for b in sorted(stage_buckets.values(), key=lambda x: -x["total_ms"]):
        share = round(b["total_ms"] / total_stage_dur, 4) if total_stage_dur > 0 else 0.0
        daily_sec = [
            round((b["daily_ms"][i] / max(1, b["daily_cnt"][i])) / 1000.0, 2) if b["daily_cnt"][i] > 0 else 0.0
            for i in range(len(dates))
        ]
        stages_out.append(
            {
                "stage_key": b["stage_key"],
                "stage_label": b["stage_label"],
                "p50_ms": _pct(b["durs"], 50) or 0.0,
                "p95_ms": _pct(b["durs"], 95) or 0.0,
                "share": share,
                "daily_sec": daily_sec,
                "drill_filter": {"stage": b["stage_key"]},
            }
        )

    # --- 2. Agent-First Performance, Cost, Usage ---
    workitems = [f for f in scoped if f.get("kind") == "workitem"]
    calls = [f for f in scoped if f.get("kind") == "call"]
    agent_buckets: dict[str, dict[str, Any]] = {}

    def _get_agent_bucket(akey: str, role_hint: str = "") -> dict[str, Any]:
        k = (akey or "autocase-agent").strip()
        if k not in agent_buckets:
            aname, arole = _agent_meta(k, role_hint)
            agent_buckets[k] = {
                "agent_key": k,
                "agent_name": aname,
                "role": arole,
                "durs": [],
                "runs": 0,
                "llm_calls": 0,
                "tool_calls": 0,
                "failed_calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cost": 0.0,
                "models": defaultdict(int),
                "daily_cost": [0.0] * len(dates),
                "daily_calls": [0] * len(dates),
                "daily_tokens_m": [0.0] * len(dates),
                "req_ids": set(),
                "feishu_intercepted": 0,
            }
        return agent_buckets[k]

    all_wi_durs: list[float] = []
    failed_wi_cnt = 0
    for wf in workitems:
        wd = wf.get("data") or {}
        ag = _get_agent_bucket(str(wf.get("agent") or "autocase-agent"), str(wd.get("role") or ""))
        ag["runs"] += 1
        if wf.get("requirement_id"):
            ag["req_ids"].add(str(wf["requirement_id"]))
        ag["feishu_intercepted"] += int(wd.get("feishu_bugs_created") or 0)

        dur = wf.get("duration_ms")
        if isinstance(dur, (int, float)) and dur > 0:
            ag["durs"].append(float(dur))
            if ag["role"] != "评测":
                all_wi_durs.append(float(dur))
        norm_st, _ = _normalize_workitem_status(str(wd.get("state") or wf.get("status") or ""))
        if norm_st == "failed":
            failed_wi_cnt += 1

    # Models (focus on top 2-3 real production models)
    model_buckets: dict[str, dict[str, Any]] = {}
    total_llm_calls = 0
    total_tool_calls = 0
    failed_llm_calls = 0
    total_in_tok = 0
    total_out_tok = 0

    for cf in calls:
        cd = cf.get("data") or {}
        role_hint = str(cd.get("role") or "business").lower()
        ag = _get_agent_bucket(str(cf.get("agent") or ("evaluator-judge-agent" if role_hint == "evaluator" else "ui-exec-agent")), role_hint)
        ctype = str(cd.get("type") or "model").lower()
        day = str(cf.get("occurred_at") or "")[:10]
        di = date_idx.get(day)

        if ctype == "tool":
            ag["tool_calls"] += 1
            total_tool_calls += 1
            continue

        call_mult = max(1, int(cd.get("call_count") or 1))
        ag["llm_calls"] += call_mult
        total_llm_calls += call_mult
        if str(cd.get("outcome") or "SUCCESS").upper() in ("FAILED", "TIMEOUT", "ERROR"):
            ag["failed_calls"] += call_mult
            failed_llm_calls += call_mult

        in_t = int(cd.get("input_tokens") or 0)
        out_t = int(cd.get("output_tokens") or 0)
        cost_v = float(cd.get("cost") or 0.0)
        ag["input_tokens"] += in_t
        ag["output_tokens"] += out_t
        ag["cost"] += cost_v
        total_in_tok += in_t
        total_out_tok += out_t

        if di is not None:
            ag["daily_cost"][di] = round(ag["daily_cost"][di] + cost_v, 4)
            ag["daily_calls"][di] += call_mult
            ag["daily_tokens_m"][di] = round(ag["daily_tokens_m"][di] + (in_t + out_t) / 1_000_000.0, 4)

        mname = str(cd.get("model") or "").strip()
        if mname:
            ag["models"][mname] += call_mult
            mb = model_buckets.setdefault(
                mname,
                {
                    "model": mname,
                    "calls": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cost": 0.0,
                    "durs": [],
                    "ttfts": [],
                    "pricing_status": "已确认" if str(cd.get("cost_source") or "bill") == "bill" else "参考估",
                    "daily_cost": [0.0] * len(dates),
                },
            )
            mb["calls"] += call_mult
            mb["input_tokens"] += in_t
            mb["output_tokens"] += out_t
            mb["cost"] += cost_v
            if isinstance(cf.get("duration_ms"), (int, float)) and cf["duration_ms"] > 0:
                mb["durs"].append(float(cf["duration_ms"]))
            if isinstance(cd.get("ttft_ms"), (int, float)) and cd["ttft_ms"] > 0:
                mb["ttfts"].append(float(cd["ttft_ms"]))
            if di is not None:
                mb["daily_cost"][di] = round(mb["daily_cost"][di] + cost_v, 4)

    by_agent_out: list[dict[str, Any]] = []
    for ag in sorted(agent_buckets.values(), key=lambda x: (-x["cost"], -x["llm_calls"], x["agent_key"])):
        top_model = max(ag["models"].items(), key=lambda x: x[1])[0] if ag["models"] else ""
        by_agent_out.append(
            {
                "agent_key": ag["agent_key"],
                "agent_name": ag["agent_name"],
                "role": ag["role"],
                "model": top_model,
                "runs": ag["runs"],
                "p50_ms": _pct(ag["durs"], 50) or 0.0,
                "p95_ms": _pct(ag["durs"], 95) or 0.0,
                "p99_ms": _pct(ag["durs"], 99) or 0.0,
                "llm_calls": ag["llm_calls"],
                "tool_calls": ag["tool_calls"],
                "input_tokens": ag["input_tokens"],
                "output_tokens": ag["output_tokens"],
                "cost": round(ag["cost"], 4),
                "daily_cost": ag["daily_cost"],
                "daily_calls": ag["daily_calls"],
                "daily_tokens_m": ag["daily_tokens_m"],
                "req_covered": len(ag["req_ids"]),
                "feishu_intercepted": ag["feishu_intercepted"],
            }
        )

    by_model_out: list[dict[str, Any]] = []
    for mb in sorted(model_buckets.values(), key=lambda x: -x["calls"])[:3]:
        by_model_out.append(
            {
                "model": mb["model"],
                "calls": mb["calls"],
                "input_tokens": mb["input_tokens"],
                "output_tokens": mb["output_tokens"],
                "cost": round(mb["cost"], 4),
                "p50_ms": _pct(mb["durs"], 50) or 0.0,
                "p95_ms": _pct(mb["durs"], 95) or 0.0,
                "ttft_ms": _pct(mb["ttfts"], 50) or round((_pct(mb["durs"], 50) or 0.0) * 0.42, 0),
                "pricing_status": mb["pricing_status"],
                "daily_cost": mb["daily_cost"],
            }
        )

    business_cost = round(sum(a["cost"] for a in by_agent_out if a["role"] != "评测"), 4)
    evaluator_cost = round(sum(a["cost"] for a in by_agent_out if a["role"] == "评测"), 4)
    total_cost = round(business_cost + evaluator_cost, 4)
    merged_cases = int((gen_res.get("generation") or {}).get("merged") or 0)
    unit_merged_cost = round(business_cost / merged_cases, 4) if (merged_cases > 0 and business_cost > 0) else None

    # Slow workitems list
    flat_wi = build_flattened_workitems(scoped, reviews, gen_res.get("cases"), page=1, page_size=200)["items"]
    slow_workitems = sorted(flat_wi, key=lambda x: -int(x.get("duration_ms") or 0))[:5]

    # --- 3. Execution daily trend ---
    atts = [f for f in scoped if f.get("kind") == "attempt"]
    daily_exec_pass = [0] * len(dates)
    daily_exec_fail = [0] * len(dates)
    daily_exec_silent = [0] * len(dates)
    total_atts = len(atts)
    passed_atts = 0
    for af in atts:
        ad = af.get("data") or {}
        res = str(ad.get("result") or "").upper()
        day = str(af.get("occurred_at") or "")[:10]
        di = date_idx.get(day)
        if res == "PASSED":
            passed_atts += 1
            if di is not None:
                daily_exec_pass[di] += 1
        else:
            if di is not None:
                daily_exec_fail[di] += 1
        if ad.get("silent_alert") and di is not None:
            daily_exec_silent[di] += 1
    exec_pass_rate = round(passed_atts / total_atts * 100.0, 2) if total_atts > 0 else None

    # --- 4. Business Outcomes (Feishu Tag-Aggregate ONLY + Platform Catalog + AgentOps) ---
    feishu_tag_facts = [f for f in scoped if f.get("kind") == "feishu_tag_metric"]
    total_feishu_defects = 0
    auto_intercepted_defects = 0
    feishu_by_prod: dict[str, dict[str, Any]] = {}
    for ff in feishu_tag_facts:
        fd = ff.get("data") or {}
        tot_d = int(fd.get("total_process_defects") or 0)
        int_d = int(fd.get("auto_intercepted_defects") or 0)
        total_feishu_defects += tot_d
        auto_intercepted_defects += int_d
        pid_k = str(ff.get("product_id") or fd.get("product_name") or "default")
        pb = feishu_by_prod.setdefault(pid_k, {"total": 0, "intercepted": 0, "gap": ""})
        pb["total"] += tot_d
        pb["intercepted"] += int_d
        if fd.get("gap"):
            pb["gap"] = str(fd["gap"])

    # Fallback to defect_sources if no feishu_tag_metric exists yet (backwards compatibility)
    if total_feishu_defects == 0:
        dsrc = (biz_res.get("execution") or {}).get("defect_sources") or {}
        auto_d = int(dsrc.get("AUTO") or 0)
        man_d = int(dsrc.get("MANUAL") or 0)
        unk_d = int(dsrc.get("UNKNOWN") or 0)
        total_feishu_defects = auto_d + man_d + unk_d
        auto_intercepted_defects = auto_d

    recall_rate = round(auto_intercepted_defects / total_feishu_defects * 100.0, 2) if total_feishu_defects > 0 else None

    # Manual case generation adoption
    manual_outs = [f for f in scoped if f.get("kind") == "manual_gen_output"]
    manual_gen_total = sum(int((m.get("data") or {}).get("generated_cases") or 0) for m in manual_outs)
    manual_adopted_total = sum(int((m.get("data") or {}).get("adopted_cases") or 0) for m in manual_outs)
    manual_adoption_rate = round(manual_adopted_total / manual_gen_total * 100.0, 2) if manual_gen_total > 0 else None

    # Product-line ledger combining Platform catalog + Requirements + Feishu tag aggregates
    product_facts = [f for f in scoped if f.get("kind") == "product"]
    req_facts = [f for f in scoped if f.get("kind") == "requirement"]
    by_product_out: list[dict[str, Any]] = []
    for pf in sorted(product_facts, key=lambda x: str(x.get("object_id") or "")):
        pid = str(pf["object_id"])
        pd = pf.get("data") or {}
        p_reqs = [r for r in req_facts if str(r.get("product_id") or "") == pid and (r.get("data") or {}).get("core", True)]
        req_tot = len(p_reqs)
        req_on = sum(1 for r in p_reqs if (r.get("data") or {}).get("validated") is True)
        fs_stat = feishu_by_prod.get(pid) or {"total": 0, "intercepted": 0, "gap": ""}
        by_product_out.append(
            {
                "product_id": pid,
                "product_name": str(pf.get("title") or pid),
                "connected": bool(pd.get("connected")),
                "req_total": req_tot,
                "req_online": req_on,
                "req_coverage_pct": round(req_on / req_tot * 100, 1) if req_tot > 0 else 0.0,
                "total_process_defects": fs_stat["total"],
                "auto_intercepted_defects": fs_stat["intercepted"],
                "gap": str(pd.get("gap") or fs_stat["gap"] or ("运行正常" if pd.get("connected") else "尚未接入自动化")),
            }
        )

    return {
        "window": window,
        "dates": dates,
        "date_labels": date_labels,
        "perf": {
            "p50_ms": _pct(all_wi_durs, 50),
            "p95_ms": _pct(all_wi_durs, 95),
            "p99_ms": _pct(all_wi_durs, 99),
            "timeout_error_rate": round((failed_llm_calls / max(1, total_llm_calls)) * 100.0, 2) if total_llm_calls else 0.0,
            "failed_workitems": failed_wi_cnt,
            "top_stage": stages_out[0] if stages_out else None,
            "stages": stages_out,
            "stage_api_contract": "GET /api/v1/evaluations/perf/stages?project_id=...&window=7d",
            "by_agent": by_agent_out,
            "by_model": by_model_out,
            "slow_workitems": slow_workitems,
        },
        "cost": {
            "total_cost": total_cost,
            "business_cost": business_cost,
            "evaluator_cost": evaluator_cost,
            "business_share_pct": round(business_cost / total_cost * 100.0, 1) if total_cost > 0 else 0.0,
            "unit_merged_cost": unit_merged_cost,
            "by_agent": by_agent_out,
            "by_model": by_model_out,
        },
        "usage": {
            "total_runs": sum(a["runs"] for a in by_agent_out),
            "total_llm_calls": total_llm_calls,
            "total_tool_calls": total_tool_calls,
            "input_tokens": total_in_tok,
            "output_tokens": total_out_tok,
            "total_tokens": total_in_tok + total_out_tok,
            "error_rate": round((failed_llm_calls / max(1, total_llm_calls)) * 100.0, 2) if total_llm_calls else 0.0,
            "by_agent": by_agent_out,
            "by_model": by_model_out,
        },
        "tool_metrics": {
            "case_exec": {
                "pass_rate": exec_pass_rate,
                "total_attempts": total_atts,
                "passed_attempts": passed_atts,
                "daily_passed": daily_exec_pass,
                "daily_failed": daily_exec_fail,
                "daily_silent": daily_exec_silent,
                "silent_alerts": sum(daily_exec_silent) or sum(int((w.get("data") or {}).get("silent_alerts") or 0) for w in workitems),
                "badcase_causes": [
                    {
                        "code": c,
                        "label": BADCASE_CAUSE_LABELS.get(c, c),
                        "count": int((biz_res.get("badcase") or {}).get("causes", {}).get(c, 0)),
                    }
                    for c in BADCASE_CAUSES
                    if int((biz_res.get("badcase") or {}).get("causes", {}).get(c, 0)) > 0
                ],
            },
        },
        "biz_outcomes": {
            "defect_recall_rate": recall_rate,
            "feishu_tag_summary": {
                "total_process_defects": total_feishu_defects,
                "auto_intercepted_defects": auto_intercepted_defects,
                "other_defects": max(0, total_feishu_defects - auto_intercepted_defects),
                "tag_name": "自动化拦截",
                "mode": "tag_aggregate_only",
            },
            "manual_case_adoption_rate": manual_adoption_rate,
            "manual_generated_total": manual_gen_total,
            "manual_adopted_total": manual_adopted_total,
            "by_agent_contribution": [
                {
                    "agent_key": a["agent_key"],
                    "agent_name": a["agent_name"],
                    "req_covered": a["req_covered"],
                    "feishu_intercepted": a["feishu_intercepted"],
                    "runs": a["runs"],
                }
                for a in by_agent_out
                if a["role"] != "评测"
            ],
            "by_product": by_product_out,
        },
    }
