"""Deterministic evaluation rules for execution business metrics, Badcase attribution, and cost/performance."""

from __future__ import annotations

from collections import defaultdict
import math
import re
from typing import Any

from app.evaluation.types import BADCASE_CAUSES, parse_iso_utc

_CLOSED_STATES = frozenset({"CLOSED", "已关闭", "DONE", "已完成", "CANCELED", "已取消", "WONTFIX"})


def _percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(float(v) for v in values)
    idx = min(len(ordered) - 1, max(0, math.ceil((p / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


def _avg(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _norm_signature(sig: str) -> str:
    text = str(sig or "").strip().lower()
    text = re.sub(r"\b[0-9a-f]{8,}\b", "<hex>", text)
    text = re.sub(r"\d+", "<num>", text)
    text = re.sub(r"\s+", " ", text)
    return text[:160]


def _defect_state_at_cutoff(ddata: dict[str, Any], cutoff_iso: str) -> tuple[str, bool]:
    """Return (state_at_cutoff, is_closed_at_cutoff)."""
    cutoff_dt = parse_iso_utc(cutoff_iso)
    history = ddata.get("history") or []
    if history and cutoff_dt is not None:
        valid_hist = []
        for item in history:
            if not isinstance(item, dict):
                continue
            at_dt = parse_iso_utc(item.get("at"))
            if at_dt is not None and at_dt <= cutoff_dt:
                valid_hist.append((at_dt, str(item.get("state") or "").strip()))
        if valid_hist:
            valid_hist.sort(key=lambda x: x[0])
            st = valid_hist[-1][1]
            return st, st.upper() in _CLOSED_STATES

    closed_dt = parse_iso_utc(ddata.get("closed_at"))
    cur_state = str(ddata.get("state") or "OPEN").strip()
    if closed_dt is not None and cutoff_dt is not None:
        if closed_dt <= cutoff_dt:
            return cur_state or "CLOSED", True
        # Closed strictly AFTER cutoff -> still open at cutoff!
        return "OPEN", False

    return cur_state, cur_state.upper() in _CLOSED_STATES


def _compute_role_usage(
    role_calls: list[dict[str, Any]],
    task_durs_ms: list[float],
    running_task_durs_ms: list[float],
    merged_cases: int,
    include_unit_cost: bool,
) -> dict[str, Any]:
    # Deduplicate model calls by (provider, request_id); tool calls by tool_call_id
    dedup_models: dict[str, dict[str, Any]] = {}
    dedup_tools: dict[str, dict[str, Any]] = {}

    for cf in role_calls:
        cdata = cf.get("data") or {}
        ctype = str(cdata.get("type") or "model").strip().lower()
        if ctype == "tool":
            tcid = str(cdata.get("tool_call_id") or cf.get("object_id") or "")
            if tcid and tcid not in dedup_tools:
                dedup_tools[tcid] = cf
        else:
            provider = str(cdata.get("provider") or "unknown").strip().lower()
            req_id = str(cdata.get("request_id") or "").strip()
            if not req_id:
                # Only count calls with a real request ID or explicit call object_id
                req_id = str(cf.get("object_id") or "")
            mkey = f"{provider}::{req_id}"
            if mkey not in dedup_models:
                dedup_models[mkey] = cf

    model_items = list(dedup_models.values())
    tool_items = list(dedup_tools.values())

    if not model_items and not tool_items and not task_durs_ms:
        return {
            "model_calls": 0,
            "tool_calls": 0,
            "input_tokens": None,
            "output_tokens": None,
            "cost": None,
            "unit_cost": None,
            "unknown_cost": 0,
            "unknown_tokens": 0,
            "retries": 0,
            "success_rate": None,
            "failure_rate": None,
            "avg_ms": None,
            "p50_ms": None,
            "p95_ms": None,
            "tool_avg_ms": None,
            "tool_p50_ms": None,
            "tool_p95_ms": None,
            "task_avg_ms": None,
            "task_p50_ms": None,
            "task_p95_ms": None,
            "running_tasks": len(running_task_durs_ms),
            "by_model": [],
        }

    in_tok_sum = 0
    out_tok_sum = 0
    has_any_in_tok = False
    has_any_out_tok = False
    unknown_tokens = 0

    known_cost_sum = 0.0
    has_any_cost = False
    unknown_cost = 0
    retries = 0

    model_durs: list[float] = []
    tool_durs: list[float] = []

    outcome_counts: dict[str, int] = defaultdict(int)
    by_model_map: dict[str, dict[str, Any]] = {}

    for cf in model_items:
        cdata = cf.get("data") or {}
        in_t = cdata.get("input_tokens")
        out_t = cdata.get("output_tokens")
        if isinstance(in_t, (int, float)) and not isinstance(in_t, bool):
            in_tok_sum += int(in_t)
            has_any_in_tok = True
        if isinstance(out_t, (int, float)) and not isinstance(out_t, bool):
            out_tok_sum += int(out_t)
            has_any_out_tok = True
        if in_t is None and out_t is None:
            unknown_tokens += 1

        raw_cost = cdata.get("cost")
        cost_src = str(cdata.get("cost_source") or "").strip().lower()
        price_ver = str(cdata.get("price_version") or "").strip()
        cost_reliable = (
            isinstance(raw_cost, (int, float))
            and not isinstance(raw_cost, bool)
            and (cost_src == "bill" or (cost_src == "estimate" and bool(price_ver)) or not cost_src)
        )
        if cost_reliable:
            known_cost_sum += float(raw_cost)
            has_any_cost = True
        else:
            unknown_cost += 1

        if cdata.get("retry") is True:
            retries += 1

        outcome = str(cdata.get("outcome") or "UNKNOWN").strip().upper()
        outcome_counts[outcome] += 1

        dur = cf.get("duration_ms")
        if isinstance(dur, (int, float)) and not isinstance(dur, bool) and dur >= 0:
            model_durs.append(float(dur))

        mname = str(cdata.get("model") or "未知模型")
        mb = by_model_map.setdefault(
            mname,
            {
                "model": mname,
                "calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "known_cost": 0.0,
                "unknown_cost": 0,
                "has_cost": False,
            },
        )
        mb["calls"] += 1
        if isinstance(in_t, (int, float)) and not isinstance(in_t, bool):
            mb["input_tokens"] += int(in_t)
        if isinstance(out_t, (int, float)) and not isinstance(out_t, bool):
            mb["output_tokens"] += int(out_t)
        if cost_reliable:
            mb["known_cost"] += float(raw_cost)
            mb["has_cost"] = True
        else:
            mb["unknown_cost"] += 1

    for cf in tool_items:
        cdata = cf.get("data") or {}
        if cdata.get("retry") is True:
            retries += 1
        dur = cf.get("duration_ms")
        if isinstance(dur, (int, float)) and not isinstance(dur, bool) and dur >= 0:
            tool_durs.append(float(dur))

    completed_model_calls = outcome_counts["SUCCESS"] + outcome_counts["FAILED"]
    success_rate = (
        round(outcome_counts["SUCCESS"] / completed_model_calls * 100.0, 2)
        if completed_model_calls > 0
        else None
    )
    failure_rate = (
        round(outcome_counts["FAILED"] / completed_model_calls * 100.0, 2)
        if completed_model_calls > 0
        else None
    )

    # Never coerce unknown cost to 0!
    final_cost = round(known_cost_sum, 4) if has_any_cost else None
    unit_cost: float | None = None
    if include_unit_cost and final_cost is not None and unknown_cost == 0 and merged_cases > 0:
        unit_cost = round(known_cost_sum / merged_cases, 4)

    by_model = [
        {
            "model": m["model"],
            "calls": m["calls"],
            "input_tokens": m["input_tokens"],
            "output_tokens": m["output_tokens"],
            "cost": round(m["known_cost"], 4) if m["has_cost"] else None,
            "unknown_cost": m["unknown_cost"],
        }
        for m in sorted(by_model_map.values(), key=lambda x: -x["calls"])
    ]

    return {
        "model_calls": len(model_items),
        "tool_calls": len(tool_items),
        "input_tokens": in_tok_sum if has_any_in_tok else None,
        "output_tokens": out_tok_sum if has_any_out_tok else None,
        "cost": final_cost,
        "unit_cost": unit_cost,
        "unknown_cost": unknown_cost,
        "unknown_tokens": unknown_tokens,
        "retries": retries,
        "success_rate": success_rate,
        "failure_rate": failure_rate,
        "canceled_calls": outcome_counts["CANCELED"],
        "running_calls": outcome_counts["RUNNING"],
        "avg_ms": _avg(model_durs),
        "p50_ms": _percentile(model_durs, 50),
        "p95_ms": _percentile(model_durs, 95),
        "tool_avg_ms": _avg(tool_durs),
        "tool_p50_ms": _percentile(tool_durs, 50),
        "tool_p95_ms": _percentile(tool_durs, 95),
        "task_avg_ms": _avg(task_durs_ms),
        "task_p50_ms": _percentile(task_durs_ms, 50),
        "task_p95_ms": _percentile(task_durs_ms, 95),
        "running_tasks": len(running_task_durs_ms),
        "by_model": by_model,
    }


def compute_business(
    facts: list[dict[str, Any]],
    reviews: dict[tuple[str, str], dict[str, Any]] | None = None,
    *,
    cutoff: str,
    merged: int,
) -> dict[str, Any]:
    """
    Pure rule engine computing:
      - product_coverage
      - core_requirement_online
      - alert_precision & alert_review_coverage
      - bug_recall & manual_bug_recallable
      - Badcase attribution breakdown (distinct issues / affected cases / failures)
      - Separated business vs evaluator cost & performance accounting
    """
    reviews = reviews or {}

    ledgers: dict[str, bool] = {}
    for lf in facts:
        if lf.get("kind") == "ledger":
            ldata = lf.get("data") or {}
            ent = str(ldata.get("entity") or "").strip().lower()
            if ent:
                ledgers[ent] = bool(ldata.get("complete"))

    product_facts = [f for f in facts if f.get("kind") == "product"]
    req_facts = [f for f in facts if f.get("kind") == "requirement"]
    attempt_facts = [f for f in facts if f.get("kind") == "attempt"]
    alert_facts = [f for f in facts if f.get("kind") == "alert"]
    defect_facts = [f for f in facts if f.get("kind") == "defect"]
    badcase_facts = [f for f in facts if f.get("kind") == "badcase"]
    call_facts = [f for f in facts if f.get("kind") == "call"]
    workitem_facts = [f for f in facts if f.get("kind") == "workitem"]
    dispatch_facts = [f for f in facts if f.get("kind") == "dispatch"]

    attempts_by_id = {str(af["object_id"]): af for af in attempt_facts}
    attempts_by_req: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for af in attempt_facts:
        rid = str(af.get("requirement_id") or "").strip()
        if rid:
            attempts_by_req[rid].append(af)

    metrics: dict[str, dict[str, Any]] = {}

    # 1. product_coverage
    eligible_products: dict[str, dict[str, Any]] = {}
    for pf in product_facts:
        pdata = pf.get("data") or {}
        if pdata.get("eligible", True) is True:
            eligible_products[str(pf["object_id"])] = pf

    prod_complete = ledgers.get("product")
    prod_members = []
    for pid, pf in sorted(eligible_products.items()):
        pdata = pf.get("data") or {}
        connected = bool(pdata.get("connected"))
        prod_members.append(
            {
                "kind": "product",
                "object_id": pid,
                "label": str(pf.get("title") or pid),
                "passed": connected,
                "pending": False,
                "status": "已接入自动化" if connected else "未接入自动化",
                "reason": "已接入自动化回归体系" if connected else "在应接入台账内，尚未接入自动化",
                "group": "已接入产品" if connected else "未接入产品",
            }
        )

    if not prod_members:
        if prod_complete is True:
            metrics["product_coverage"] = {
                "members": [],
                "status": "na",
                "reason": "应接入产品台账为空，无适用样本",
            }
        else:
            metrics["product_coverage"] = {
                "members": [],
                "status": "unverified",
                "reason": "缺少完整应接入产品台账",
            }
    else:
        metrics["product_coverage"] = {
            "members": prod_members,
            "status": "confirmed" if prod_complete is not False else "provisional",
            "reason": (
                "基于完整应接入产品台账计算"
                if prod_complete is not False
                else "产品台账未标记完整，当前为暂估覆盖率"
            ),
        }

    # 2. core_requirement_online
    core_reqs: dict[str, dict[str, Any]] = {}
    for rf in req_facts:
        rdata = rf.get("data") or {}
        if rdata.get("core", True) is True:
            core_reqs[str(rf["object_id"])] = rf

    req_complete = ledgers.get("requirement")
    req_members = []
    for rid, rf in sorted(core_reqs.items()):
        rdata = rf.get("data") or {}
        explicit_valid = rdata.get("validated") is True
        linked_atts: list[dict[str, Any]] = []
        for aid in rdata.get("attempt_ids") or []:
            if str(aid) in attempts_by_id:
                linked_atts.append(attempts_by_id[str(aid)])
        linked_atts.extend(attempts_by_req.get(rid, []))

        att_reached = False
        att_reason = ""
        for af in linked_atts:
            adata = af.get("data") or {}
            res = str(adata.get("result") or "").strip().upper()
            reached = adata.get("reached_checkpoint")
            biz_fail = adata.get("business_failure") is True
            if res == "PASSED" and reached is not False:
                att_reached = True
                att_reason = "自动化执行通过并到达业务验证检查点"
                break
            if res == "FAILED" and (reached is True or biz_fail):
                att_reached = True
                att_reason = "自动化到达业务检查点并触发业务断言失败（有效测新）"
                break

        validated = explicit_valid or att_reached
        if validated:
            r_reason = att_reason or "已完成自动化有效测新验证"
        elif linked_atts:
            r_reason = "存在执行记录但因环境异常、阻塞、取消或跳过，未到达有效业务检查点"
        else:
            r_reason = "暂无关联自动化执行记录"

        req_members.append(
            {
                "kind": "requirement",
                "object_id": rid,
                "label": str(rf.get("title") or rid),
                "passed": validated,
                "pending": False,
                "status": "已有效测新" if validated else "未有效测新",
                "reason": r_reason,
                "group": "已有效测新" if validated else "未有效测新",
            }
        )

    if not req_members:
        if req_complete is True:
            metrics["core_requirement_online"] = {
                "members": [],
                "status": "na",
                "reason": "统计周期内核心需求数为 0，无适用样本",
            }
        else:
            metrics["core_requirement_online"] = {
                "members": [],
                "status": "unverified",
                "reason": "缺少统计周期内核心需求清单",
            }
    else:
        metrics["core_requirement_online"] = {
            "members": req_members,
            "status": "confirmed" if req_complete is not False else "provisional",
            "reason": (
                "以是否实际到达业务验证检查点判定有效测新"
                if req_complete is not False
                else "核心需求清单未标记完整，当前为暂估"
            ),
        }

    # 3. alert_precision & alert_review_coverage
    dedup_alerts: dict[str, dict[str, Any]] = {}
    for af in alert_facts:
        adata = af.get("data") or {}
        explicit_id = str(adata.get("alert_id") or "").strip()
        if explicit_id:
            akey = f"id::{explicit_id}"
        else:
            akey = (
                f"fp::{af.get('batch_id', '')}|{af.get('product_id', '')}|"
                f"{af.get('module', '')}|{adata.get('checkpoint', '')}|"
                f"{_norm_signature(str(adata.get('signature') or ''))}"
            )
        if akey not in dedup_alerts:
            dedup_alerts[akey] = af

    alert_verdicts: dict[str, int] = {"TRUE": 0, "FALSE": 0, "PENDING": 0}
    alert_precision_members = []
    alert_review_members = []
    for af in sorted(dedup_alerts.values(), key=lambda x: str(x.get("object_id") or "")):
        oid = str(af["object_id"])
        adata = af.get("data") or {}
        arev = reviews.get(("alert", oid), {})
        verdict = str(arev.get("verdict") or adata.get("verdict") or "PENDING").strip().upper()
        if verdict not in ("TRUE", "FALSE", "PENDING"):
            verdict = "PENDING"
        alert_verdicts[verdict] += 1

        chan = str(adata.get("channel") or "UI").upper()
        label = str(af.get("title") or adata.get("alert_id") or oid)
        is_true = verdict == "TRUE"
        is_pending = verdict == "PENDING"

        v_label = (
            "真实缺陷" if verdict == "TRUE" else ("误报" if verdict == "FALSE" else "待确认")
        )
        alert_precision_members.append(
            {
                "kind": "alert",
                "object_id": oid,
                "label": label,
                "passed": is_true,
                "pending": is_pending,
                "status": v_label,
                "reason": f"[{chan} 告警] 人工判定：{v_label}",
                "group": v_label,
            }
        )
        alert_review_members.append(
            {
                "kind": "alert",
                "object_id": oid,
                "label": label,
                "passed": not is_pending,
                "pending": is_pending,
                "status": "已判定" if not is_pending else "待判定",
                "reason": f"[{chan} 告警] {v_label}",
                "group": "已判定" if not is_pending else "待判定",
            }
        )

    alert_complete = ledgers.get("alert")
    if not alert_precision_members:
        st = "na" if alert_complete is True else "unverified"
        rs = "统计周期内无自动化告警样本" if st == "na" else "暂无已采集的自动化告警数据"
        metrics["alert_precision"] = {"members": [], "status": st, "reason": rs}
        metrics["alert_review_coverage"] = {"members": [], "status": st, "reason": rs}
    else:
        metrics["alert_precision"] = {
            "members": alert_precision_members,
            "status": "provisional" if alert_verdicts["PENDING"] > 0 else "confirmed",
            "reason": (
                f"真实缺陷 {alert_verdicts['TRUE']} 条，误报 {alert_verdicts['FALSE']} 条，待确认 {alert_verdicts['PENDING']} 条"
            ),
        }
        metrics["alert_review_coverage"] = {
            "members": alert_review_members,
            "status": "confirmed",
            "reason": f"已完成人工判定 {alert_verdicts['TRUE'] + alert_verdicts['FALSE']}/{len(alert_precision_members)} 条",
        }

    # 4. bug_recall & 5. manual_bug_recallable (Feishu process defects; exclude closed at cutoff)
    dedup_defects: dict[str, dict[str, Any]] = {}
    for df in defect_facts:
        ddata = df.get("data") or {}
        if str(ddata.get("type") or "bug").strip().lower() != "bug":
            continue
        did = str(ddata.get("defect_id") or df["object_id"]).strip()
        if did not in dedup_defects:
            dedup_defects[did] = df

    defect_sources: dict[str, int] = {"AUTO": 0, "MANUAL": 0, "UNKNOWN": 0}
    bug_recall_members = []
    manual_recallable_members = []
    closed_excluded_count = 0

    for df in sorted(dedup_defects.values(), key=lambda x: str(x.get("object_id") or "")):
        oid = str(df["object_id"])
        ddata = df.get("data") or {}
        st_at_cutoff, is_closed = _defect_state_at_cutoff(ddata, cutoff)
        if is_closed:
            closed_excluded_count += 1
            continue

        found_by = str(ddata.get("found_by") or "UNKNOWN").strip().upper()
        if found_by not in ("AUTO", "MANUAL", "UNKNOWN"):
            found_by = "UNKNOWN"
        defect_sources[found_by] += 1
        label = str(df.get("title") or ddata.get("defect_id") or oid)

        src_label = (
            "自动化发现" if found_by == "AUTO" else ("人工发现" if found_by == "MANUAL" else "来源未知")
        )
        bug_recall_members.append(
            {
                "kind": "defect",
                "object_id": oid,
                "label": label,
                "passed": found_by == "AUTO",
                "pending": found_by == "UNKNOWN",
                "status": src_label,
                "reason": f"截止时状态：{st_at_cutoff or 'OPEN'}；发现来源：{src_label}",
                "group": src_label,
            }
        )

        # Strictly ONLY MANUAL defects enter manual_bug_recallable (UNKNOWN excluded from MANUAL!)
        if found_by == "MANUAL":
            drev = reviews.get(("defect", oid), {})
            if "recallable" in drev and isinstance(drev["recallable"], bool):
                rec_val: bool | None = drev["recallable"]
            else:
                raw_rec = ddata.get("recallable")
                rec_val = raw_rec if isinstance(raw_rec, bool) else None

            rec_status = (
                "可自动化发现"
                if rec_val is True
                else ("不适合自动化" if rec_val is False else "待评估")
            )
            reason_detail = str(ddata.get("reason") or "").strip()
            manual_recallable_members.append(
                {
                    "kind": "defect",
                    "object_id": oid,
                    "label": label,
                    "passed": rec_val is True,
                    "pending": rec_val is None,
                    "status": rec_status,
                    "reason": reason_detail or f"人工缺陷评估结果：{rec_status}",
                    "group": rec_status,
                }
            )

    defect_complete = ledgers.get("defect")
    feishu_tag_facts = [f for f in facts if f.get("kind") == "feishu_tag_metric"]
    if not bug_recall_members and feishu_tag_facts:
        tot_tag_def = sum(int((f.get("data") or {}).get("total_process_defects") or 0) for f in feishu_tag_facts)
        auto_tag_def = sum(int((f.get("data") or {}).get("auto_intercepted_defects") or 0) for f in feishu_tag_facts)
        defect_sources["AUTO"] = auto_tag_def
        defect_sources["MANUAL"] = max(0, tot_tag_def - auto_tag_def)
        # Emit aggregate-backed metric without pulling raw Feishu defect rows into Process Records
        tag_members = [
            {
                "kind": "feishu_tag_metric",
                "object_id": f"{ff['object_id']}#auto#{i}",
                "label": str(ff.get("title") or ff["object_id"]),
                "passed": True,
                "pending": False,
                "status": "飞书标签聚合·自动化拦截",
                "reason": "飞书项目按标签聚合统计（不回拉缺陷明细）",
                "group": "自动化拦截",
            }
            for ff in feishu_tag_facts
            for i in range(int((ff.get("data") or {}).get("auto_intercepted_defects") or 0))
        ] + [
            {
                "kind": "feishu_tag_metric",
                "object_id": f"{ff['object_id']}#other#{i}",
                "label": str(ff.get("title") or ff["object_id"]),
                "passed": False,
                "pending": False,
                "status": "飞书标签聚合·其他过程缺陷",
                "reason": "飞书项目按标签聚合统计（不回拉缺陷明细）",
                "group": "其他过程缺陷",
            }
            for ff in feishu_tag_facts
            for i in range(
                max(
                    0,
                    int((ff.get("data") or {}).get("total_process_defects") or 0)
                    - int((ff.get("data") or {}).get("auto_intercepted_defects") or 0),
                )
            )
        ]
        metrics["bug_recall"] = {
            "members": tag_members,
            "status": "confirmed" if tot_tag_def > 0 else "na",
            "reason": f"飞书按标签聚合统计：自动化拦截 {auto_tag_def} / 版本过程缺陷总数 {tot_tag_def}",
        }
    elif not bug_recall_members:
        if defect_complete is True:
            metrics["bug_recall"] = {
                "members": [],
                "status": "na",
                "reason": f"统计周期内无未关闭过程缺陷（已排除截止时已关闭 {closed_excluded_count} 条）",
            }
        else:
            metrics["bug_recall"] = {
                "members": [],
                "status": "unverified",
                "reason": "飞书项目过程缺陷暂未接入（已预留接入入口，后续配置后自动统计）",
            }
    else:
        metrics["bug_recall"] = {
            "members": bug_recall_members,
            "status": "provisional" if defect_sources["UNKNOWN"] > 0 else "confirmed",
            "reason": (
                f"自动化发现 {defect_sources['AUTO']} 个，人工发现 {defect_sources['MANUAL']} 个，"
                f"来源未知 {defect_sources['UNKNOWN']} 个（已排除截止时已关闭 {closed_excluded_count} 个）"
            ),
        }

    if not manual_recallable_members:
        if defect_complete is True:
            metrics["manual_bug_recallable"] = {
                "members": [],
                "status": "na",
                "reason": "无未关闭的人工发现过程缺陷样本",
            }
        else:
            metrics["manual_bug_recallable"] = {
                "members": [],
                "status": "unverified",
                "reason": "飞书项目人工缺陷暂未接入（已预留接入入口）",
            }
    else:
        pending_manual = sum(1 for m in manual_recallable_members if m["pending"])
        metrics["manual_bug_recallable"] = {
            "members": manual_recallable_members,
            "status": "provisional" if pending_manual > 0 else "confirmed",
            "reason": f"人工缺陷共 {len(manual_recallable_members)} 个，其中待评估 {pending_manual} 个",
        }

    # 6. Unified Badcase attribution (single primary per case+round, distinct counts)
    # Enforce single primary cause per (case_id, round) using latest active badcase fact
    primary_by_case_round: dict[tuple[str, int], dict[str, Any]] = {}
    standalone_badcases: list[dict[str, Any]] = []
    for bf in badcase_facts:
        bdata = bf.get("data") or {}
        cid = str(bdata.get("case_id") or "").strip()
        rnd = int(bdata.get("round") or 1)
        if cid:
            primary_by_case_round[(cid, rnd)] = bf
        else:
            standalone_badcases.append(bf)

    cause_cases: dict[str, set[str]] = {c: set() for c in BADCASE_CAUSES}
    cause_issues: dict[str, set[str]] = {c: set() for c in BADCASE_CAUSES}
    distinct_issues: set[str] = set()
    distinct_affected_cases: set[str] = set()
    open_issues: set[str] = set()
    repeated_issues: set[str] = set()
    fp_ids: set[str] = set()
    missing_diag_ids: set[str] = set()

    for bf in list(primary_by_case_round.values()) + standalone_badcases:
        oid = str(bf["object_id"])
        bdata = bf.get("data") or {}
        brev = reviews.get(("badcase", oid), {})
        cause = str(brev.get("cause") or bdata.get("cause") or "UNKNOWN").strip().upper()
        if cause not in BADCASE_CAUSES:
            cause = "UNKNOWN"

        distinct_issues.add(oid)
        cause_issues[cause].add(oid)

        cid = str(bdata.get("case_id") or "").strip()
        if cid:
            distinct_affected_cases.add(cid)
            cause_cases[cause].add(cid)
        else:
            cause_cases[cause].add(oid)

        if str(bdata.get("state") or "OPEN").strip().upper() != "RESOLVED":
            open_issues.add(oid)
        if bdata.get("repeated") is True:
            repeated_issues.add(oid)
        if bdata.get("false_positive") is True:
            fp_ids.add(oid)
        if bdata.get("missing_diagnosis") is True:
            missing_diag_ids.add(str(bdata.get("attempt_id") or oid))

    # Also include attempt-level human false_positive reviews
    for af in attempt_facts:
        aid = str(af["object_id"])
        if reviews.get(("attempt", aid), {}).get("false_positive") is True:
            fp_ids.add(aid)

    # Actual execution failure attempts (orthogonal to missing_diagnosis!)
    failed_attempts = sum(
        1
        for af in attempt_facts
        if str((af.get("data") or {}).get("result") or "").strip().upper() in ("FAILED", "BROKEN")
    )

    badcase_summary = {
        "causes": {c: len(cause_cases[c]) for c in BADCASE_CAUSES if len(cause_cases[c]) > 0},
        "cause_issues": {c: len(cause_issues[c]) for c in BADCASE_CAUSES if len(cause_issues[c]) > 0},
        "issues": len(distinct_issues),
        "affected": len(distinct_affected_cases),
        "open": len(open_issues),
        "repeated": len(repeated_issues),
        "false_positive": len(fp_ids),
        "missing_diagnosis": len(missing_diag_ids),
        "failures": failed_attempts,
    }

    # 7. Cost & performance accounting (business vs evaluator separated!)
    biz_calls = [
        cf for cf in call_facts
        if str((cf.get("data") or {}).get("role") or "business").strip().lower() != "evaluator"
    ]
    eval_calls = [
        cf for cf in call_facts
        if str((cf.get("data") or {}).get("role") or "business").strip().lower() == "evaluator"
    ]

    # End-to-end task latency from workitem / dispatch (end - start, never summing parallel tasks)
    biz_task_durs: list[float] = []
    biz_running_durs: list[float] = []
    eval_task_durs: list[float] = []
    eval_running_durs: list[float] = []
    cutoff_dt = parse_iso_utc(cutoff)

    timing_sources = workitem_facts if workitem_facts else dispatch_facts
    for tf in timing_sources:
        tdata = tf.get("data") or {}
        role = str(tdata.get("role") or "business").strip().lower()
        st_dt = parse_iso_utc(tdata.get("started_at") or tf.get("occurred_at"))
        fn_dt = parse_iso_utc(tdata.get("finished_at"))
        dur_ms: float | None = None
        if st_dt and fn_dt and fn_dt >= st_dt:
            dur_ms = (fn_dt - st_dt).total_seconds() * 1000.0
        elif isinstance(tf.get("duration_ms"), (int, float)) and tf["duration_ms"] >= 0:
            dur_ms = float(tf["duration_ms"])

        if dur_ms is not None:
            if role == "evaluator":
                eval_task_durs.append(dur_ms)
            else:
                biz_task_durs.append(dur_ms)
        elif st_dt and cutoff_dt and cutoff_dt >= st_dt:
            elapsed = (cutoff_dt - st_dt).total_seconds() * 1000.0
            if role == "evaluator":
                eval_running_durs.append(elapsed)
            else:
                biz_running_durs.append(elapsed)

    usage = {
        "business": _compute_role_usage(
            biz_calls,
            biz_task_durs,
            biz_running_durs,
            merged_cases=merged,
            include_unit_cost=True,
        ),
        "evaluator": _compute_role_usage(
            eval_calls,
            eval_task_durs,
            eval_running_durs,
            merged_cases=0,
            include_unit_cost=False,
        ),
    }

    return {
        "metrics": metrics,
        "execution": {
            "alert_verdicts": alert_verdicts,
            "defect_sources": defect_sources,
            "closed_defects_excluded": closed_excluded_count,
        },
        "badcase": badcase_summary,
        "usage": usage,
    }
