"""Deterministic evaluation rules for Case2AutoCase (automated case generation & delivery)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.evaluation.types import parse_iso_utc


def _sort_key_iso(val: str | None) -> str:
    dt = parse_iso_utc(val)
    return dt.isoformat() if dt else ""


def _bool_or_none(val: Any) -> bool | None:
    return val if isinstance(val, bool) else None


def _is_master_branch(branch: Any) -> bool:
    return str(branch or "").strip() == "master"


def compute_generation(
    facts: list[dict[str, Any]],
    reviews: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Pure rule engine computing per-case independent rounds and generation/delivery metrics:
      - first_pass
      - second_pass
      - conversion
      - merged_rate
      - case_accuracy
      - review_coverage
    """
    reviews = reviews or {}

    scope_facts = [f for f in facts if f.get("kind") == "scope"]
    case_facts = [f for f in facts if f.get("kind") == "case"]
    problem_facts = [f for f in facts if f.get("kind") == "problem"]
    release_facts = [f for f in facts if f.get("kind") == "release"]
    attempt_facts = [f for f in facts if f.get("kind") == "attempt"]
    delivery_facts = [f for f in facts if f.get("kind") == "delivery"]

    # 1. Cross-batch deduplication for identical (requirement_id, source_id, source_version)
    canonical_case_map: dict[str, str] = {}
    seen_source_key: dict[tuple[str, str, str], str] = {}
    cases_by_id: dict[str, dict[str, Any]] = {}

    for cf in sorted(
        case_facts,
        key=lambda x: (_sort_key_iso(x.get("occurred_at")), str(x.get("object_id", ""))),
    ):
        oid = str(cf["object_id"])
        data = cf.get("data") or {}
        req_id = str(cf.get("requirement_id") or "").strip()
        src_id = str(data.get("source_id") or "").strip()
        src_ver = str(data.get("source_version") or "").strip()
        if req_id and src_id and src_ver:
            dedup_key = (req_id, src_id, src_ver)
            if dedup_key in seen_source_key:
                canon_id = seen_source_key[dedup_key]
                canonical_case_map[oid] = canon_id
                # Merge newer delivery/merge attributes if canonical lacks them
                existing = cases_by_id[canon_id]
                ex_data = dict(existing.get("data") or {})
                for k in ("merged", "branch", "sha", "mr_url", "delivery_confirmed", "script_ref"):
                    if data.get(k) and not ex_data.get(k):
                        ex_data[k] = data[k]
                if data.get("required_tests") and not ex_data.get("required_tests"):
                    ex_data["required_tests"] = data["required_tests"]
                existing = {**existing, "data": ex_data}
                cases_by_id[canon_id] = existing
                continue
            seen_source_key[dedup_key] = oid
        canonical_case_map[oid] = oid
        cases_by_id[oid] = cf

    def canon(cid: str) -> str:
        return canonical_case_map.get(cid, cid)

    # 2. Scope determination from pre-dispatch scope snapshots + case facts
    scope_complete = True
    has_scope_fact = len(scope_facts) > 0
    scope_case_ids: list[str] = []
    seen_scope_ids: set[str] = set()
    for sf in scope_facts:
        sdata = sf.get("data") or {}
        if sdata.get("complete") is False:
            scope_complete = False
        for raw_cid in sdata.get("case_ids") or []:
            cid = canon(str(raw_cid))
            if cid not in seen_scope_ids:
                seen_scope_ids.add(cid)
                scope_case_ids.append(cid)
            if cid not in cases_by_id:
                # Case listed in original roster but not yet dispatched/created as a case fact
                cases_by_id[cid] = {
                    "kind": "case",
                    "object_id": cid,
                    "version": 1,
                    "title": cid,
                    "occurred_at": sf.get("occurred_at"),
                    "batch_id": sf.get("batch_id", ""),
                    "workitem_id": sf.get("workitem_id", ""),
                    "product_id": sf.get("product_id", ""),
                    "module": sf.get("module", ""),
                    "agent": sf.get("agent", ""),
                    "data": {
                        "source_id": cid,
                        "scope": "IN_SCOPE",
                        "admitted": False,
                        "generated": False,
                    },
                }

    for cid in cases_by_id:
        if cid not in seen_scope_ids:
            seen_scope_ids.add(cid)
            scope_case_ids.append(cid)

    in_scope_ids: list[str] = []
    excluded_ids: list[str] = []
    unknown_scope_ids: list[str] = []

    for cid in scope_case_ids:
        cf = cases_by_id[cid]
        cdata = cf.get("data") or {}
        sc = str(cdata.get("scope") or "IN_SCOPE").strip().upper()
        if sc == "OUT_OF_SCOPE":
            excluded_ids.append(cid)
        elif sc == "UNKNOWN":
            unknown_scope_ids.append(cid)
        else:
            in_scope_ids.append(cid)

    original_count = len(scope_case_ids)
    excluded_count = len(excluded_ids)
    unknown_count = len(unknown_scope_ids)
    n_in_scope = len(in_scope_ids)

    scope_unconfirmed = (
        (not scope_complete)
        or (unknown_count > 0)
        or (original_count == 0 and not has_scope_fact)
    )

    # 3. Index problems by (case_id, round) and by problem_id
    problems_by_id: dict[str, dict[str, Any]] = {}
    problems_by_case_round: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for pf in problem_facts:
        pid = str(pf["object_id"])
        pdata = pf.get("data") or {}
        problems_by_id[pid] = pf
        p_round = int(pdata.get("round") or 1)
        for raw_cid in pdata.get("case_ids") or []:
            problems_by_case_round[(canon(str(raw_cid)), p_round)].append(pf)

    # 4. Index releases per case (deduplicated by release_id)
    releases_by_case: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen_release_keys: set[tuple[str, str]] = set()
    for rf in sorted(
        release_facts,
        key=lambda x: (_sort_key_iso(x.get("occurred_at")), str(x.get("object_id", ""))),
    ):
        rdata = rf.get("data") or {}
        raw_cid = str(rdata.get("case_id") or "").strip()
        if not raw_cid:
            continue
        cid = canon(raw_cid)
        rel_id = str(rdata.get("release_id") or rf.get("object_id") or "").strip()
        dedup_r = (cid, rel_id)
        if dedup_r in seen_release_keys:
            continue
        seen_release_keys.add(dedup_r)
        releases_by_case[cid].append(rf)

    # 5. Index attempts per case
    attempts_by_case: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    for af in attempt_facts:
        adata = af.get("data") or {}
        links = adata.get("links") or []
        if links:
            for lnk in links:
                if not isinstance(lnk, dict):
                    continue
                raw_cid = str(lnk.get("case_id") or "").strip()
                if not raw_cid:
                    continue
                attempts_by_case[canon(raw_cid)].append((af, lnk))
        elif adata.get("case_id"):
            cid = canon(str(adata["case_id"]))
            attempts_by_case[cid].append((af, {"case_id": cid}))

    # 6. Index master-merged deliveries per case
    deliveries_by_case: dict[str, list[dict[str, Any]]] = defaultdict(list)
    master_deliveries: dict[str, dict[str, Any]] = {}
    for df in delivery_facts:
        did = str(df["object_id"])
        ddata = df.get("data") or {}
        if bool(ddata.get("merged")) and _is_master_branch(ddata.get("branch")):
            master_deliveries[did] = df
            if bool(ddata.get("delivery_confirmed")):
                for raw_cid in ddata.get("case_ids") or []:
                    deliveries_by_case[canon(str(raw_cid))].append(df)

    # Helper to evaluate a single case's rounds & valid pass
    case_summaries: dict[str, dict[str, Any]] = {}
    state_counts: dict[str, int] = {
        "待补信息": 0,
        "可重跑": 0,
        "运行中": 0,
        "已通过": 0,
        "未通过": 0,
        "待核验": 0,
    }

    first_pass_members: list[dict[str, Any]] = []
    second_pass_members: list[dict[str, Any]] = []
    conversion_members: list[dict[str, Any]] = []
    merged_rate_members: list[dict[str, Any]] = []

    direct_pass_count = 0
    healed_pass_count = 0
    any_entered_r2 = False
    merged_cases_count = 0
    exempt_cases_count = 0
    overlap_cases_count = 0

    for cid in in_scope_ids:
        cf = cases_by_id[cid]
        cdata = cf.get("data") or {}
        label = str(cf.get("title") or cdata.get("source_id") or cid)
        case_review = reviews.get(("case", cid), {})
        case_fp = case_review.get("false_positive") is True

        # Reconstruct independent rounds for this case
        r1_start = str(cdata.get("assigned_at") or cf.get("occurred_at") or "")
        round_defs: list[dict[str, Any]] = [
            {
                "round": 1,
                "release_id": "",
                "input_version": str(cdata.get("input_version") or "v1"),
                "started_at": r1_start,
                "unverified_release": False,
            }
        ]

        case_releases = releases_by_case.get(cid, [])
        unverified_release_reason = ""
        for rf in case_releases:
            rdata = rf.get("data") or {}
            if rdata.get("confirmed") is not True:
                continue
            cur_r = round_defs[-1]["round"]
            cur_req_problems = [
                p for p in problems_by_case_round.get((cid, cur_r), [])
                if (p.get("data") or {}).get("required", True) is not False
            ]
            ref_pids = [str(x) for x in (rdata.get("problem_ids") or [])]

            # Check whether all required dependencies for cur_r are validated
            all_validated = True
            missing_validation_ids: list[str] = []
            checked_pids: set[str] = set()
            for pf in cur_req_problems:
                pid = str(pf["object_id"])
                checked_pids.add(pid)
                if (pf.get("data") or {}).get("validated") is not True:
                    all_validated = False
                    missing_validation_ids.append(pid)
            for pid in ref_pids:
                if pid in checked_pids:
                    continue
                pf = problems_by_id.get(pid)
                if pf is None or (pf.get("data") or {}).get("validated") is not True:
                    all_validated = False
                    missing_validation_ids.append(pid)

            if not all_validated:
                unverified_release_reason = (
                    f"放行事件缺少有效依赖校验（未校验问题：{', '.join(missing_validation_ids)}）"
                )
                round_defs[-1]["unverified_release"] = True
                continue

            next_round = cur_r + 1
            round_defs.append(
                {
                    "round": next_round,
                    "release_id": str(rdata.get("release_id") or rf.get("object_id") or ""),
                    "input_version": str(rdata.get("input_version") or f"v{next_round}"),
                    "started_at": str(rf.get("occurred_at") or ""),
                    "unverified_release": False,
                }
            )

        current_round = round_defs[-1]["round"]
        if current_round >= 2:
            any_entered_r2 = True

        # Assign attempts to rounds for this case
        round_attempts: dict[int, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
        release_to_round = {
            rd["release_id"]: rd["round"] for rd in round_defs if rd["release_id"]
        }
        input_ver_to_round = {
            rd["input_version"]: rd["round"] for rd in round_defs if rd["input_version"]
        }

        for af, lnk in attempts_by_case.get(cid, []):
            adata = af.get("data") or {}
            rel_ref = str(lnk.get("release_id") or "").strip()
            iv_ref = str(lnk.get("input_version") or "").strip()
            assigned_round = 1
            if rel_ref and rel_ref in release_to_round:
                assigned_round = release_to_round[rel_ref]
            elif iv_ref and iv_ref in input_ver_to_round:
                assigned_round = input_ver_to_round[iv_ref]
            elif len(round_defs) > 1:
                att_ts = _sort_key_iso(adata.get("started_at") or af.get("occurred_at"))
                assigned_round = 1
                for rd in round_defs[1:]:
                    rd_ts = _sort_key_iso(rd["started_at"])
                    if rd_ts and att_ts >= rd_ts:
                        assigned_round = rd["round"]
            round_attempts[assigned_round].append((af, lnk))

        required_tests = cdata.get("required_tests") or []
        req_test_map: dict[str, list[str]] = {}
        for rt in required_tests:
            if isinstance(rt, dict) and rt.get("test_id"):
                req_test_map[str(rt["test_id"])] = [str(c) for c in (rt.get("checkpoints") or [])]

        # Evaluate each round independently
        rounds_eval: list[dict[str, Any]] = []
        round_by_no: dict[int, dict[str, Any]] = {}

        for rd in round_defs:
            rno = rd["round"]
            r_atts = round_attempts.get(rno, [])
            r_req_problems = [
                p for p in problems_by_case_round.get((cid, rno), [])
                if (p.get("data") or {}).get("required", True) is not False
            ]
            unvalidated_probs = [
                p for p in r_req_problems
                if (p.get("data") or {}).get("validated") is not True
            ]
            all_probs_validated = len(r_req_problems) > 0 and len(unvalidated_probs) == 0

            # Group attempts by test_id, pick final attempt per test_id
            by_test: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
            for af, lnk in r_atts:
                adata = af.get("data") or {}
                tid = str(adata.get("test_id") or af.get("object_id"))
                by_test[tid].append((af, lnk))

            final_per_test: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
            for tid, pairs in by_test.items():
                pairs_sorted = sorted(
                    pairs,
                    key=lambda p: (
                        _sort_key_iso((p[0].get("data") or {}).get("started_at") or p[0].get("occurred_at")),
                        int((p[0].get("data") or {}).get("attempt_no") or 0),
                        str(p[0].get("object_id") or ""),
                    ),
                )
                final_per_test[tid] = pairs_sorted[-1]

            target_test_ids = list(req_test_map.keys()) if req_test_map else list(final_per_test.keys())

            valid_pass = False
            any_healed = False
            any_running = False
            any_unverified = False
            any_fp = case_fp
            fail_reasons: list[str] = []

            if rd.get("unverified_release"):
                any_unverified = True
                fail_reasons.append(unverified_release_reason)

            if not target_test_ids:
                if unvalidated_probs:
                    fail_reasons.append("等待人工补充必要信息")
                elif all_probs_validated and rno == current_round:
                    fail_reasons.append("补充信息已校验，待业务侧放行重跑")
                else:
                    fail_reasons.append("本轮暂无自动化执行记录")
            else:
                all_tests_passed = True
                for tid in target_test_ids:
                    if tid not in final_per_test:
                        all_tests_passed = False
                        fail_reasons.append(f"必跑测试 {tid} 未执行")
                        continue
                    af, lnk = final_per_test[tid]
                    aid = str(af["object_id"])
                    adata = af.get("data") or {}
                    res = str(adata.get("result") or "").strip().upper()
                    att_review = reviews.get(("attempt", aid), {})
                    att_fp = att_review.get("false_positive") is True

                    if res == "RUNNING":
                        all_tests_passed = False
                        any_running = True
                        fail_reasons.append(f"测试 {tid} 执行中")
                        continue
                    if res != "PASSED":
                        all_tests_passed = False
                        fail_reasons.append(f"测试 {tid} 结果为 {res or '未知'}")
                        continue

                    # Attempt reported PASSED: verify evidence & anti-cheating rules
                    if att_fp or case_fp:
                        all_tests_passed = False
                        any_fp = True
                        fail_reasons.append(f"测试 {tid} 被人工标记为误通过")
                        continue
                    if adata.get("weakened") is True or lnk.get("weakened") is True:
                        all_tests_passed = False
                        any_unverified = True
                        fail_reasons.append(f"测试 {tid} 自愈时弱化或删除了业务断言")
                        continue
                    if adata.get("skipped_required") is True or lnk.get("skipped_required") is True:
                        all_tests_passed = False
                        any_unverified = True
                        fail_reasons.append(f"测试 {tid} 跳过了必跑步骤")
                        continue

                    req_cps = req_test_map.get(tid, [])
                    if req_cps:
                        passed_cps = {str(x) for x in (lnk.get("passed_checks") or [])}
                        missing_cps = [c for c in req_cps if c not in passed_cps]
                        if missing_cps:
                            all_tests_passed = False
                            any_unverified = True
                            fail_reasons.append(
                                f"测试 {tid} 缺少业务检查点证据：{', '.join(missing_cps)}"
                            )
                            continue

                    if adata.get("healed") is True:
                        any_healed = True

                valid_pass = all_tests_passed and (len(target_test_ids) > 0) and (not rd.get("unverified_release"))

            if valid_pass:
                r_state = "已通过"
                r_conclusion = "本轮自愈通过" if any_healed else "首次直接通过"
                r_reason = "所有必跑测试与业务检查点均有效通过" + ("（含 AI 自愈）" if any_healed else "")
            elif any_running:
                r_state = "运行中"
                r_conclusion = "运行中"
                r_reason = "；".join(fail_reasons) or "自动化执行中"
            elif unvalidated_probs:
                r_state = "待补信息"
                r_conclusion = "待补信息"
                r_reason = f"等待补充 {len(unvalidated_probs)} 项依赖信息"
            elif all_probs_validated and rno == current_round:
                r_state = "可重跑"
                r_conclusion = "可重跑"
                r_reason = "依赖信息已补齐并校验通过，待数字人放行下一轮"
            elif any_fp:
                r_state = "未通过"
                r_conclusion = "误通过（已撤销）"
                r_reason = "；".join(fail_reasons)
            elif any_unverified:
                r_state = "待核验"
                r_conclusion = "待核验"
                r_reason = "；".join(fail_reasons)
            else:
                r_state = "未通过"
                r_conclusion = "未通过"
                r_reason = "；".join(fail_reasons) or "本轮未有效通过"

            r_summary = {
                "round": rno,
                "release_id": rd["release_id"],
                "input_version": rd["input_version"],
                "started_at": rd["started_at"],
                "valid_pass": valid_pass,
                "healed": any_healed,
                "state": r_state,
                "conclusion": r_conclusion,
                "reason": r_reason,
                "attempt_count": len(r_atts),
                "problem_count": len(r_req_problems),
                "unvalidated_problem_count": len(unvalidated_probs),
            }
            rounds_eval.append(r_summary)
            round_by_no[rno] = r_summary

        # Current overall case state
        latest_r = rounds_eval[-1]
        cur_state = latest_r["state"]
        state_counts[cur_state] = state_counts.get(cur_state, 0) + 1

        # --- Metric 1: first_pass (R1 only) ---
        r1 = round_by_no[1]
        if r1["valid_pass"]:
            if r1["healed"]:
                healed_pass_count += 1
                fp_group = "首轮自愈通过"
            else:
                direct_pass_count += 1
                fp_group = "首轮直接通过"
            fp_passed = True
            fp_pending = False
        else:
            fp_passed = False
            fp_pending = r1["state"] in ("运行中", "待核验") and current_round == 1
            fp_group = r1["state"]

        first_pass_members.append(
            {
                "kind": "case",
                "object_id": cid,
                "label": label,
                "passed": fp_passed,
                "pending": fp_pending,
                "status": r1["conclusion"],
                "reason": r1["reason"],
                "group": fp_group,
                "round": 1,
            }
        )

        # --- Metric 2: second_pass (up to R2; R3+ never backfills) ---
        if current_round == 1:
            if r1["valid_pass"]:
                sp_passed = True
                sp_pending = False
                sp_status = "沿用首轮通过"
                sp_group = "沿用首轮有效通过"
                sp_reason = f"未进入二轮，沿用首轮有效通过证据（{r1['conclusion']}）"
            else:
                sp_passed = False
                sp_pending = r1["state"] in ("待补信息", "可重跑", "运行中", "待核验")
                sp_status = r1["state"]
                sp_group = "尚未进入二轮"
                sp_reason = r1["reason"]
            sp_round = 1
        else:
            r2 = round_by_no[2]
            sp_round = 2
            if r2["valid_pass"]:
                sp_passed = True
                sp_pending = False
                sp_status = "二轮有效通过"
                sp_group = "二轮有效通过"
                sp_reason = r2["reason"]
            elif r2["state"] == "运行中" or (r2["attempt_count"] == 0 and current_round == 2):
                sp_passed = False
                sp_pending = True
                sp_status = "二轮运行中" if r2["state"] == "运行中" else "二轮待执行"
                sp_group = "二轮进行中"
                sp_reason = "已进入二轮但尚未完成有效执行，不可沿用首轮通过结果"
            else:
                sp_passed = False
                sp_pending = r2["state"] == "待核验"
                sp_status = "二轮未通过"
                sp_group = "二轮未通过"
                sp_reason = r2["reason"] + (
                    "（后续轮次通过不回填二轮）" if current_round >= 3 else ""
                )

        second_pass_members.append(
            {
                "kind": "case",
                "object_id": cid,
                "label": label,
                "passed": sp_passed,
                "pending": sp_pending,
                "status": sp_status,
                "reason": sp_reason,
                "group": sp_group,
                "round": sp_round,
            }
        )

        # --- Metric 3: conversion & merged_rate ---
        linked_deliveries = deliveries_by_case.get(cid, [])
        case_merged_self = (
            bool(cdata.get("merged"))
            and _is_master_branch(cdata.get("branch"))
            and bool(cdata.get("delivery_confirmed"))
        )
        is_merged = len(linked_deliveries) > 0 or case_merged_self

        # Human exemption: explicit human review overrides data.exemption_approved
        if "exempt" in case_review and isinstance(case_review["exempt"], bool):
            is_exempt = case_review["exempt"]
        else:
            is_exempt = bool(cdata.get("exemption_approved"))

        if is_merged:
            merged_cases_count += 1
        if is_exempt:
            exempt_cases_count += 1
        if is_merged and is_exempt:
            overlap_cases_count += 1

        is_converted = is_merged or is_exempt
        if is_merged and is_exempt:
            conv_group = "已合入且获豁免（合并计一次）"
            conv_status = "已合入确认"
            conv_reason = "已合入 master 并确认交付，同时存在人工豁免审批（转化率去重计一次）"
        elif is_merged:
            conv_group = "已合入 master 并确认交付"
            conv_status = "已合入确认"
            conv_reason = "已合入 master 分支并完成交付确认"
        elif is_exempt:
            conv_group = "人工批准不可自动化"
            conv_status = "人工豁免"
            conv_reason = "经人工审核批准不可自动化豁免（不扣减待转分母）"
        else:
            conv_group = "未完成转化"
            conv_status = "未合入"
            if bool(cdata.get("merged")) and not _is_master_branch(cdata.get("branch")):
                conv_reason = f"当前仅合入分支 {cdata.get('branch') or '未知'}，未合入 master 分支"
            elif bool(cdata.get("merged")) and not bool(cdata.get("delivery_confirmed")):
                conv_reason = "已合入 master 但尚未完成交付确认"
            else:
                conv_reason = "尚未合入 master 或获得人工豁免"

        conversion_members.append(
            {
                "kind": "case",
                "object_id": cid,
                "label": label,
                "passed": is_converted,
                "pending": False,
                "status": conv_status,
                "reason": conv_reason,
                "group": conv_group,
                "round": current_round,
            }
        )
        merged_rate_members.append(
            {
                "kind": "case",
                "object_id": cid,
                "label": label,
                "passed": is_merged,
                "pending": False,
                "status": "已合入确认" if is_merged else "未合入确认",
                "reason": "已合入 master 并确认交付" if is_merged else conv_reason,
                "group": "已合入确认" if is_merged else "未合入确认",
                "round": current_round,
            }
        )

        case_summaries[cid] = {
            "object_id": cid,
            "label": label,
            "scope": "IN_SCOPE",
            "state": cur_state,
            "round": current_round,
            "rounds": rounds_eval,
            "first_pass": fp_passed,
            "second_pass": sp_passed if any_entered_r2 else None,
            "merged": is_merged,
            "exempt": is_exempt,
            "converted": is_converted,
            "false_positive": case_fp,
        }

    # Add summaries for excluded / unknown cases so detail view still works
    for cid in excluded_ids:
        cf = cases_by_id[cid]
        cdata = cf.get("data") or {}
        case_summaries[cid] = {
            "object_id": cid,
            "label": str(cf.get("title") or cdata.get("source_id") or cid),
            "scope": "OUT_OF_SCOPE",
            "excluded_reason": str(cdata.get("excluded_reason") or "明确不要求自动化"),
            "state": "范围外排除",
            "round": 0,
            "rounds": [],
        }
    for cid in unknown_scope_ids:
        cf = cases_by_id[cid]
        cdata = cf.get("data") or {}
        case_summaries[cid] = {
            "object_id": cid,
            "label": str(cf.get("title") or cdata.get("source_id") or cid),
            "scope": "UNKNOWN",
            "state": "范围未定",
            "round": 0,
            "rounds": [],
        }

    # --- Metric 4: case_accuracy & review_coverage (master-merged final deliveries) ---
    review_coverage_members: list[dict[str, Any]] = []
    accuracy_reviewed_members: list[dict[str, Any]] = []
    accuracy_all_members: list[dict[str, Any]] = []

    for did, df in sorted(master_deliveries.items()):
        ddata = df.get("data") or {}
        d_label = str(df.get("title") or ddata.get("test_id") or did)
        d_rev = reviews.get(("delivery", did), {})
        if "correct" in d_rev and isinstance(d_rev["correct"], bool):
            correct_val: bool | None = d_rev["correct"]
        else:
            correct_val = _bool_or_none(ddata.get("correct"))

        is_reviewed = correct_val is not None
        review_coverage_members.append(
            {
                "kind": "delivery",
                "object_id": did,
                "label": d_label,
                "passed": is_reviewed,
                "pending": not is_reviewed,
                "status": "已人工复核" if is_reviewed else "待人工复核",
                "reason": (
                    ("人工确认业务正确" if correct_val else "人工判定存在业务错误")
                    if is_reviewed
                    else "尚未经过人工确认，不可默认视为正确"
                ),
                "group": "已复核" if is_reviewed else "待复核",
            }
        )
        m_item = {
            "kind": "delivery",
            "object_id": did,
            "label": d_label,
            "passed": correct_val is True,
            "pending": not is_reviewed,
            "status": (
                "业务正确" if correct_val is True else ("存在错误" if correct_val is False else "待人工复核")
            ),
            "reason": (
                "人工确认业务流程、数据、断言与预期均正确"
                if correct_val is True
                else ("人工确认存在断言或业务错误" if correct_val is False else "尚未人工复核")
            ),
            "group": "人工确认正确" if correct_val is True else ("人工确认有误" if correct_val is False else "未复核"),
        }
        accuracy_all_members.append(m_item)
        if is_reviewed:
            accuracy_reviewed_members.append(m_item)

    # Assemble metric specs with explicit data quality status overrides
    metrics: dict[str, dict[str, Any]] = {}

    if n_in_scope == 0:
        empty_status = "na" if (has_scope_fact and scope_complete and unknown_count == 0) else "unverified"
        empty_reason = (
            "待自动化用例数为 0，无适用样本"
            if empty_status == "na"
            else "缺少完整待自动化范围清单"
        )
        for code in ("first_pass", "second_pass", "conversion", "merged_rate"):
            metrics[code] = {"members": [], "status": empty_status, "reason": empty_reason}
    else:
        fp_spec: dict[str, Any] = {"members": first_pass_members}
        if scope_unconfirmed:
            fp_spec["status"] = "unverified"
            fp_spec["reason"] = f"存在 {unknown_count} 条范围未定用例或清单未锁定，暂不发布正式比率"
        elif any(m["pending"] for m in first_pass_members):
            fp_spec["status"] = "provisional"
            fp_spec["reason"] = "部分用例首轮仍在执行或待核验"
        else:
            fp_spec["status"] = "confirmed"
            fp_spec["reason"] = f"首轮直接通过 {direct_pass_count} 条，本轮 AI 自愈通过 {healed_pass_count} 条"
        metrics["first_pass"] = fp_spec

        if not any_entered_r2:
            metrics["second_pass"] = {
                "members": second_pass_members,
                "status": "not_entered",
                "reason": "暂无源用例进入第二轮",
            }
        else:
            sp_spec: dict[str, Any] = {"members": second_pass_members}
            if scope_unconfirmed:
                sp_spec["status"] = "unverified"
                sp_spec["reason"] = "待自动化范围清单未完全确认"
            elif any(m["pending"] for m in second_pass_members):
                sp_spec["status"] = "provisional"
                sp_spec["reason"] = "部分用例尚待人工补充或二轮执行中，当前为暂估通过率"
            else:
                sp_spec["status"] = "confirmed"
                sp_spec["reason"] = "截至各用例第二轮累计有效通过率"
            metrics["second_pass"] = sp_spec

        conv_spec: dict[str, Any] = {"members": conversion_members}
        mr_spec: dict[str, Any] = {"members": merged_rate_members}
        if scope_unconfirmed:
            conv_spec["status"] = "unverified"
            conv_spec["reason"] = "待自动化范围清单未完全确认"
            mr_spec["status"] = "unverified"
            mr_spec["reason"] = "待自动化范围清单未完全确认"
        else:
            conv_spec["status"] = "confirmed"
            conv_spec["reason"] = (
                f"实际合入确认 {merged_cases_count} 条，人工豁免 {exempt_cases_count} 条"
                + (f"（重叠 {overlap_cases_count} 条去重计一次）" if overlap_cases_count else "")
            )
            mr_spec["status"] = "confirmed"
            mr_spec["reason"] = f"已合入 master 并确认交付 {merged_cases_count}/{n_in_scope} 条"
        metrics["conversion"] = conv_spec
        metrics["merged_rate"] = mr_spec

    # case_accuracy & review_coverage
    total_master_deliv = len(master_deliveries)
    reviewed_deliv = len(accuracy_reviewed_members)
    if total_master_deliv == 0:
        metrics["case_accuracy"] = {
            "members": [],
            "status": "na",
            "reason": "暂无已合入 master 的最终自动化用例",
        }
        metrics["review_coverage"] = {
            "members": [],
            "status": "na",
            "reason": "暂无已合入 master 的最终自动化用例",
        }
    elif reviewed_deliv == 0:
        metrics["case_accuracy"] = {
            "members": accuracy_all_members,
            "status": "unverified",
            "reason": f"共 {total_master_deliv} 条最终交付用例，尚未完成人工复核（未审用例不可默认视为正确）",
        }
        metrics["review_coverage"] = {
            "members": review_coverage_members,
            "status": "confirmed",
            "reason": f"已人工复核 0/{total_master_deliv} 条",
        }
    elif reviewed_deliv < total_master_deliv:
        cov_pct = round(reviewed_deliv / total_master_deliv * 100.0, 2)
        metrics["case_accuracy"] = {
            "members": accuracy_reviewed_members,
            "status": "provisional",
            "reason": f"人工抽检准确率（已抽检 {reviewed_deliv}/{total_master_deliv} 条，抽检覆盖率 {cov_pct:.2f}%）",
            "sampled": True,
        }
        metrics["review_coverage"] = {
            "members": review_coverage_members,
            "status": "confirmed",
            "reason": f"已人工抽检 {reviewed_deliv}/{total_master_deliv} 条",
        }
    else:
        metrics["case_accuracy"] = {
            "members": accuracy_all_members,
            "status": "confirmed",
            "reason": f"全部 {total_master_deliv} 条最终交付用例均已完成人工复核",
            "sampled": False,
        }
        metrics["review_coverage"] = {
            "members": review_coverage_members,
            "status": "confirmed",
            "reason": f"已全量人工复核 {reviewed_deliv}/{total_master_deliv} 条",
        }

    return {
        "metrics": metrics,
        "generation": {
            "original": original_count,
            "excluded": excluded_count,
            "unknown": unknown_count,
            "in_scope": n_in_scope,
            "merged": merged_cases_count,
            "exempt": exempt_cases_count,
            "overlap": overlap_cases_count,
            "states": state_counts,
            "direct": direct_pass_count,
            "healed": healed_pass_count,
            "final_deliveries": total_master_deliv,
            "reviewed_deliveries": reviewed_deliv,
        },
        "cases": case_summaries,
    }
