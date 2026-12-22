from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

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
from app.services.markdown_slicer import sha256_text, slice_markdown
from app.services.metric_engine import ensure_preset_metrics, recompute_project_metrics

def _seed_evaluation_observability_demo(db: Session, project: Project) -> None:
    """Idempotently seed realistic AgentOps workitems, stage timings, 3 models, Feishu tag metrics, and initial snapshot."""
    from app.evaluation.models import EvalSnapshot
    from app.evaluation.storage import ingest_facts, publish_snapshot
    from app.evaluation.types import FactIn, format_iso_utc, utcnow_naive

    existing_snap = db.scalar(
        select(EvalSnapshot.id).where(EvalSnapshot.project_id == project.id).limit(1)
    )
    if existing_snap:
        return

    now = utcnow_naive()
    days = [format_iso_utc(now - timedelta(days=6 - i)) or "" for i in range(7)]
    d0, d1, d2, d3, d4, d5, d6 = days

    facts: list[FactIn] = []

    # 1. Product catalog & Core Requirements (Platform + Feishu tag aggregates - NO raw Feishu defects!)
    products = [
        ("prod-mall", "商城交易中心", True, 16, 6, "大促活动页待补造数"),
        ("prod-crm", "CRM 客户增长", True, 11, 4, "审批多角色权限待配"),
        ("prod-order", "订单履约中心", True, 9, 3, "三方物流回调待 Mock"),
        ("prod-fin", "财务清结算", True, 6, 2, "月结对账规划中"),
        ("prod-open", "开放平台网关", False, 0, 0, "尚未接入自动化"),
    ]
    for pid, pname, connected, tot_bug, auto_bug, gap in products:
        facts.append(
            FactIn(
                kind="product",
                object_id=pid,
                version=1,
                occurred_at=d0,
                source="qualityhub_platform",
                title=pname,
                product_id=pid,
                data={"eligible": True, "connected": connected, "gap": gap},
            )
        )
        if tot_bug > 0:
            facts.append(
                FactIn(
                    kind="feishu_tag_metric",
                    object_id=f"fs-tag-{pid}-v24",
                    version=1,
                    occurred_at=d6,
                    source="feishu_project",
                    title=f"{pname} · 飞书标签缺陷聚合 (v2.4.0)",
                    product_id=pid,
                    iteration="v2.4.0",
                    data={
                        "product_name": pname,
                        "version_name": "v2.4.0",
                        "tag_name": "自动化拦截",
                        "total_process_defects": tot_bug,
                        "auto_intercepted_defects": auto_bug,
                        "gap": gap,
                    },
                )
            )
    facts.append(
        FactIn(
            kind="ledger",
            object_id="seed-ledger-products",
            version=1,
            occurred_at=d0,
            source="qualityhub_platform",
            title="应接入产品台账",
            data={"entity": "product", "complete": True},
        )
    )

    reqs = [
        ("REQ-2401", "优惠券叠加结算升级", "prod-mall", True),
        ("REQ-2402", "订单拆单部分退款", "prod-mall", True),
        ("REQ-2403", "大促秒杀库存扣减", "prod-mall", False),
        ("REQ-2408", "多级折扣商机审批", "prod-crm", True),
        ("REQ-2409", "客户公海自动回收", "prod-crm", True),
        ("REQ-2410", "跨区销售线索转移", "prod-crm", False),
        ("REQ-2412", "仓储批量拆单出库", "prod-order", True),
        ("REQ-2413", "三方物流异常回调", "prod-order", False),
        ("REQ-2415", "财务月结对账校验", "prod-fin", True),
    ]
    for rid, rtitle, pid, validated in reqs:
        facts.append(
            FactIn(
                kind="requirement",
                object_id=rid,
                version=1,
                occurred_at=d2,
                source="qualityhub_platform",
                title=rtitle,
                product_id=pid,
                requirement_id=rid,
                data={"core": True, "validated": validated},
            )
        )
    facts.append(
        FactIn(
            kind="ledger",
            object_id="seed-ledger-reqs",
            version=1,
            occurred_at=d0,
            source="qualityhub_platform",
            title="核心需求台账",
            data={"entity": "requirement", "complete": True},
        )
    )

    # 2. Flattened AgentOps / AutoWonder Workitems (case_gen / case_exec / manual_gen)
    workitems_seed = [
        {
            "id": "AW-20261222-041",
            "task_type": "case_gen",
            "title": "REQ-2401 优惠券叠加结算 · 自动化用例生成",
            "product_id": "prod-mall",
            "req_id": "REQ-2401",
            "agent": "autocase-agent",
            "model": "deepseek-v3",
            "status": "delivered",
            "status_label": "已交付",
            "cause": "DATA",
            "dur_ms": 34200,
            "day": d6,
            "feishu_tags": ["REQ-2401"],
            "stages": [
                ("prepare_match", "前置准备 & 历史匹配", 0, 11200),
                ("action_visual", "页面操作 & 视觉定位", 11200, 13800),
                ("heal_diagnose", "自愈重试 & 根因排查", 25000, 7400),
                ("report_sync", "报告产出 & 平台上报", 32400, 1800),
            ],
        },
        {
            "id": "AW-20261222-039",
            "task_type": "case_exec",
            "title": "商城核心交易域 · Staging 定时回归执行",
            "product_id": "prod-mall",
            "req_id": "REQ-2401",
            "agent": "ui-exec-agent",
            "model": "qwen-vl-max",
            "status": "defect_found",
            "status_label": "发现缺陷",
            "cause": "PRODUCT",
            "dur_ms": 28400,
            "day": d6,
            "feishu_bugs": 2,
            "feishu_tags": ["标签: 自动化拦截 (已创建 2 单)"],
            "stages": [
                ("prepare_match", "前置准备 & 历史匹配", 0, 2400),
                ("action_visual", "页面操作 & 视觉定位", 2400, 12200),
                ("heal_diagnose", "自愈重试 & 根因排查", 14600, 11600),
                ("report_sync", "报告产出 & 平台上报", 26200, 2200),
            ],
        },
        {
            "id": "AW-20261222-035",
            "task_type": "case_gen",
            "title": "REQ-2408 多级折扣商机审批 · 自动化用例生成",
            "product_id": "prod-crm",
            "req_id": "REQ-2408",
            "agent": "autocase-agent",
            "model": "deepseek-v3",
            "status": "waiting",
            "status_label": "待补充",
            "cause": "KNOWLEDGE",
            "dur_ms": 26100,
            "day": d5,
            "feishu_tags": ["REQ-2408"],
            "stages": [
                ("prepare_match", "前置准备 & 历史匹配", 0, 5400),
                ("action_visual", "页面操作 & 视觉定位", 5400, 12800),
                ("heal_diagnose", "自愈重试 & 根因排查", 18200, 6100),
                ("report_sync", "报告产出 & 平台上报", 24300, 1800),
            ],
        },
        {
            "id": "AW-20261221-029",
            "task_type": "case_exec",
            "title": "仓储履约域 · 批量出库拆单回归执行",
            "product_id": "prod-order",
            "req_id": "REQ-2412",
            "agent": "ui-exec-agent",
            "model": "doubao-seed-1.6",
            "status": "warning",
            "status_label": "执行告警",
            "cause": "ENV",
            "dur_ms": 14900,
            "day": d4,
            "silent_alerts": 1,
            "feishu_tags": [],
            "stages": [
                ("prepare_match", "前置准备 & 历史匹配", 0, 2200),
                ("action_visual", "页面操作 & 视觉定位", 2200, 8600),
                ("heal_diagnose", "自愈重试 & 根因排查", 10800, 2800),
                ("report_sync", "报告产出 & 平台上报", 13600, 1300),
            ],
        },
        {
            "id": "AW-20261221-024",
            "task_type": "manual_gen",
            "title": "REQ-2415 大促阶梯满减 · 手工测试用例生成",
            "product_id": "prod-mall",
            "req_id": "REQ-2415",
            "agent": "manual-case-gen-agent",
            "model": "deepseek-v3",
            "status": "delivered",
            "status_label": "已交付",
            "cause": "NONE",
            "dur_ms": 16200,
            "day": d3,
            "manual_gen": (64, 57, 64),
            "feishu_tags": ["REQ-2415"],
            "stages": [
                ("prepare_match", "前置准备 & 历史匹配", 0, 9800),
                ("report_sync", "报告产出 & 平台上报", 9800, 6400),
            ],
        },
        {
            "id": "AW-20261221-019",
            "task_type": "case_gen",
            "title": "REQ-2412 仓储批量拆单 · 自动化用例生成",
            "product_id": "prod-order",
            "req_id": "REQ-2412",
            "agent": "autocase-agent",
            "model": "deepseek-v3",
            "status": "gate_blocked",
            "status_label": "闸门拦截",
            "cause": "SCRIPT",
            "dur_ms": 31800,
            "day": d2,
            "feishu_tags": ["REQ-2412"],
            "stages": [
                ("prepare_match", "前置准备 & 历史匹配", 0, 6200),
                ("action_visual", "页面操作 & 视觉定位", 6200, 11800),
                ("heal_diagnose", "自愈重试 & 根因排查", 18000, 12100),
                ("report_sync", "报告产出 & 平台上报", 30100, 1700),
            ],
        },
        {
            "id": "AW-20261220-014",
            "task_type": "case_exec",
            "title": "CRM 商机流转 · 发版前冒烟与排查",
            "product_id": "prod-crm",
            "req_id": "REQ-2408",
            "agent": "failure-diag-agent",
            "model": "doubao-seed-1.6",
            "status": "delivered",
            "status_label": "已交付",
            "cause": "PRODUCT",
            "dur_ms": 9600,
            "day": d1,
            "feishu_bugs": 1,
            "feishu_tags": ["标签: 自动化拦截 (已创建 1 单)"],
            "stages": [
                ("prepare_match", "前置准备 & 历史匹配", 0, 1400),
                ("heal_diagnose", "自愈重试 & 根因排查", 1400, 6900),
                ("report_sync", "报告产出 & 平台上报", 8300, 1300),
            ],
        },
        {
            "id": "AW-20261220-011",
            "task_type": "manual_gen",
            "title": "REQ-2409 客户公海回收规则 · 手工用例生成",
            "product_id": "prod-crm",
            "req_id": "REQ-2409",
            "agent": "manual-case-gen-agent",
            "model": "deepseek-v3",
            "status": "delivered",
            "status_label": "已交付",
            "cause": "NONE",
            "dur_ms": 13800,
            "day": d0,
            "manual_gen": (48, 44, 48),
            "feishu_tags": ["REQ-2409"],
            "stages": [
                ("prepare_match", "前置准备 & 历史匹配", 0, 8400),
                ("report_sync", "报告产出 & 平台上报", 8400, 5400),
            ],
        },
    ]

    for w in workitems_seed:
        wid = w["id"]
        facts.append(
            FactIn(
                kind="workitem",
                object_id=wid,
                version=1,
                occurred_at=w["day"],
                source="autowonder",
                title=w["title"],
                workitem_id=wid,
                batch_id=f"batch-{wid}",
                product_id=w["product_id"],
                requirement_id=w["req_id"],
                agent=w["agent"],
                status=w["status"],
                duration_ms=w["dur_ms"],
                data={
                    "task_type": w["task_type"],
                    "state": w["status"],
                    "status_label": w["status_label"],
                    "model": w["model"],
                    "env": "staging",
                    "cause": w["cause"],
                    "feishu_bugs_created": w.get("feishu_bugs", 0),
                    "silent_alerts": w.get("silent_alerts", 0),
                    "feishu_created_tags": w.get("feishu_tags", []),
                },
            )
        )
        facts.append(
            FactIn(
                kind="dispatch",
                object_id=f"disp-{wid}-1",
                version=1,
                occurred_at=w["day"],
                source="autowonder",
                title=f"AgentOps 派发执行 {w['title']}",
                workitem_id=wid,
                dispatch_id=f"disp-{wid}-1",
                product_id=w["product_id"],
                agent=w["agent"],
                status="SUCCEEDED",
                duration_ms=w["dur_ms"],
                data={"state": "SUCCEEDED", "role": "business"},
            )
        )
        for sidx, (skey, slabel, start_ms, sdur) in enumerate(w["stages"]):
            facts.append(
                FactIn(
                    kind="stage_span",
                    object_id=f"stage:{wid}:{skey}:{sidx}",
                    version=1,
                    occurred_at=w["day"],
                    source="autowonder",
                    title=slabel,
                    workitem_id=wid,
                    product_id=w["product_id"],
                    agent=w["agent"],
                    stage=skey,
                    duration_ms=sdur,
                    data={"stage_key": skey, "stage_label": slabel, "start_ms": start_ms, "duration_ms": sdur},
                )
            )
        if w.get("manual_gen"):
            g_cnt, a_cnt, t_cnt = w["manual_gen"]
            facts.append(
                FactIn(
                    kind="manual_gen_output",
                    object_id=f"manual-gen-{wid}",
                    version=1,
                    occurred_at=w["day"],
                    source="autowonder",
                    title=f"手工用例评估产出：{g_cnt} 条（采纳 {a_cnt} 条）",
                    workitem_id=wid,
                    product_id=w["product_id"],
                    requirement_id=w["req_id"],
                    agent=w["agent"],
                    data={"generated_cases": g_cnt, "adopted_cases": a_cnt, "traced_cases": t_cnt},
                )
            )
        if w["cause"] != "NONE":
            facts.append(
                FactIn(
                    kind="badcase",
                    object_id=f"bc-{wid}",
                    version=1,
                    occurred_at=w["day"],
                    source="autowonder",
                    title=f"{w['title']} · {w['cause']} 归因分析",
                    workitem_id=wid,
                    product_id=w["product_id"],
                    agent=w["agent"],
                    data={
                        "cause": w["cause"],
                        "symptom": f"自动排查归因：{w['cause']}（工单 {wid}）",
                        "state": "OPEN" if w["status"] != "delivered" else "RESOLVED",
                    },
                )
            )

    # 3. Case Generation Cases + R1/R2 + Dialogue Change for AW-20261222-041 / 035 / 019
    case_ids_41 = [f"tc-41-{i:02d}" for i in range(1, 13)]
    facts.append(
        FactIn(
            kind="scope",
            object_id="scope-aw-041",
            version=1,
            occurred_at=d5,
            source="autowonder",
            title="REQ-2401 原始待自动化清单",
            workitem_id="AW-20261222-041",
            batch_id="batch-AW-20261222-041",
            product_id="prod-mall",
            requirement_id="REQ-2401",
            agent="autocase-agent",
            data={"complete": True, "case_ids": case_ids_41},
        )
    )
    for idx, cid in enumerate(case_ids_41, start=1):
        is_excl = idx == 12
        r1_pass = idx <= 7
        r2_pass = idx in (8, 9, 10)
        is_merged = idx <= 9
        facts.append(
            FactIn(
                kind="case",
                object_id=cid,
                version=1,
                occurred_at=d5,
                source="autowonder",
                title=f"优惠券叠加结算场景 #{idx}",
                workitem_id="AW-20261222-041",
                batch_id="batch-AW-20261222-041",
                product_id="prod-mall",
                requirement_id="REQ-2401",
                agent="autocase-agent",
                data={
                    "source_id": cid,
                    "source_version": "v1",
                    "scope": "OUT_OF_SCOPE" if is_excl else "IN_SCOPE",
                    "required_tests": [] if is_excl else [{"test_id": f"auto-{cid}", "checkpoints": ["cp1"]}],
                    "merged": is_merged,
                    "branch": "master" if is_merged else "feat/r1",
                    "delivery_confirmed": is_merged,
                    "exemption_approved": idx == 10,
                    "input_version": "v1",
                },
            )
        )
        if not is_excl:
            facts.append(
                FactIn(
                    kind="attempt",
                    object_id=f"att-r1-{cid}",
                    version=1,
                    occurred_at=d5,
                    source="autowonder",
                    title=f"R1 执行 {cid}",
                    workitem_id="AW-20261222-041",
                    batch_id="batch-AW-20261222-041",
                    product_id="prod-mall",
                    agent="autocase-agent",
                    status="PASSED" if r1_pass else "FAILED",
                    data={
                        "test_id": f"auto-{cid}",
                        "attempt_no": 1,
                        "result": "PASSED" if r1_pass else "FAILED",
                        "healed": idx in (6, 7),
                        "links": [{"case_id": cid, "passed_checks": ["cp1"] if r1_pass else [], "input_version": "v1"}],
                    },
                )
            )
            if not r1_pass:
                facts.append(
                    FactIn(
                        kind="problem",
                        object_id=f"prob-{cid}",
                        version=1,
                        occurred_at=d5,
                        source="autowonder",
                        title=f"缺少优惠券造数配置 ({cid})",
                        workitem_id="AW-20261222-041",
                        product_id="prod-mall",
                        agent="autocase-agent",
                        data={"case_ids": [cid], "round": 1, "required": True, "validated": True, "validation_reason": "测试同学已回复造数接口"},
                    )
                )
                facts.append(
                    FactIn(
                        kind="release",
                        object_id=f"rel-{cid}",
                        version=1,
                        occurred_at=d6,
                        source="autowonder",
                        title=f"人工答复放行 {cid}",
                        workitem_id="AW-20261222-041",
                        product_id="prod-mall",
                        agent="autocase-agent",
                        data={"case_id": cid, "problem_ids": [f"prob-{cid}"], "confirmed": True, "input_version": "v2", "release_id": f"rel-{cid}"},
                    )
                )
                facts.append(
                    FactIn(
                        kind="attempt",
                        object_id=f"att-r2-{cid}",
                        version=1,
                        occurred_at=d6,
                        source="autowonder",
                        title=f"R2 执行 {cid}",
                        workitem_id="AW-20261222-041",
                        batch_id="batch-AW-20261222-041",
                        product_id="prod-mall",
                        agent="autocase-agent",
                        status="PASSED" if r2_pass else "FAILED",
                        data={
                            "test_id": f"auto-{cid}",
                            "attempt_no": 2,
                            "result": "PASSED" if r2_pass else "FAILED",
                            "links": [{"case_id": cid, "passed_checks": ["cp1"] if r2_pass else [], "input_version": "v2"}],
                        },
                    )
                )
        if is_merged:
            facts.append(
                FactIn(
                    kind="delivery",
                    object_id=f"dlv-{cid}",
                    version=1,
                    occurred_at=d6,
                    source="autowonder",
                    title=f"交付脚本 auto-{cid}",
                    workitem_id="AW-20261222-041",
                    product_id="prod-mall",
                    agent="autocase-agent",
                    data={
                        "test_id": f"auto-{cid}",
                        "case_ids": [cid],
                        "branch": "master",
                        "merged": True,
                        "delivery_confirmed": True,
                        "correct": True if idx <= 8 else None,
                    },
                )
            )

    facts.append(
        FactIn(
            kind="dialogue_change",
            object_id="dlg-AW-20261222-041-1",
            version=1,
            occurred_at=d6,
            source="autowonder",
            title="测试同学补充优惠券造数接口并放行 3 条用例进入 R2",
            workitem_id="AW-20261222-041",
            product_id="prod-mall",
            agent="autocase-agent",
            data={
                "summary": "测试同学在工单对话中补充优惠券造数参数，修改 tc-41-08/09/10 的测试数据并确认放行二轮",
                "operator": "qa-lead",
                "modified_cases": [
                    {"case_id": "tc-41-08", "data_changes": ["coupon_threshold: 280 -> 300"]},
                    {"case_id": "tc-41-09", "data_changes": ["account_seed: staging_vip_02"]},
                    {"case_id": "tc-41-10", "data_changes": ["标记不可自动化豁免"]},
                ],
                "data_changes": ["补充造数接口 /api/test/coupon/grant"],
            },
        )
    )

    # 4. Execution attempts & alerts for case_exec workitems
    for day_i, day_iso in enumerate(days):
        for j in range(10):
            passed = j < 9
            wid_ref = "AW-20261222-039" if day_i >= 5 else ("AW-20261221-029" if day_i >= 3 else "AW-20261220-014")
            facts.append(
                FactIn(
                    kind="attempt",
                    object_id=f"att-exec-d{day_i}-{j}",
                    version=1,
                    occurred_at=day_iso,
                    source="autowonder",
                    title=f"核心交易回归用例 #{day_i}-{j}",
                    workitem_id=wid_ref,
                    product_id="prod-mall" if day_i % 2 == 0 else "prod-order",
                    agent="ui-exec-agent",
                    status="PASSED" if passed else "FAILED",
                    data={
                        "test_id": f"exec-suite-{j}",
                        "attempt_no": 1,
                        "result": "PASSED" if passed else "FAILED",
                        "silent_alert": (j == 8 and day_i in (2, 4, 6)),
                    },
                )
            )

    for al_idx, (verdict, wid_ref, title_al) in enumerate(
        [
            ("TRUE", "AW-20261222-039", "满减叠加实付金额少扣 ¥30 断言失败"),
            ("TRUE", "AW-20261222-039", "平台券门槛置灰状态未刷新"),
            ("TRUE", "AW-20261220-014", "商机流转审批接口返回 E4031"),
            ("FALSE", "AW-20261221-029", "仓储后台 503 环境抖动误报"),
        ],
        start=1,
    ):
        facts.append(
            FactIn(
                kind="alert",
                object_id=f"alert-seed-{al_idx}",
                version=1,
                occurred_at=d6,
                source="autowonder",
                title=title_al,
                workitem_id=wid_ref,
                product_id="prod-mall",
                agent="failure-diag-agent",
                data={"alert_id": f"alert-seed-{al_idx}", "verdict": verdict, "channel": "UI"},
            )
        )

    # 5. Daily Agent + 3 Real Models Calls (doubao-seed-1.6, deepseek-v3, qwen-vl-max; Business vs Evaluator separated!)
    agent_call_profiles = [
        ("ui-exec-agent", "business", "doubao-seed-1.6", 760, 320, 9.5, 2100000, 410000, 1060, "AW-20261222-039"),
        ("autocase-agent", "business", "deepseek-v3", 1120, 510, 8.2, 1520000, 640000, 670, "AW-20261222-041"),
        ("failure-diag-agent", "business", "qwen-vl-max", 1420, 640, 3.5, 910000, 220000, 350, "AW-20261220-014"),
        ("manual-case-gen-agent", "business", "deepseek-v3", 980, 460, 2.1, 440000, 210000, 140, "AW-20261221-024"),
        ("evaluator-judge-agent", "evaluator", "doubao-seed-1.6", 620, 280, 1.7, 420000, 140000, 235, "AW-20261222-041"),
    ]
    for day_i, day_iso in enumerate(days):
        mult = 0.85 + 0.05 * ((day_i * 3) % 5)
        for ag_k, role, model, dur_ms, ttft, cost_v, in_t, out_t, c_cnt, wi_ref in agent_call_profiles:
            facts.append(
                FactIn(
                    kind="call",
                    object_id=f"call-{ag_k}-d{day_i}",
                    version=1,
                    occurred_at=day_iso,
                    source="autowonder",
                    title=f"{ag_k} · {model}",
                    workitem_id=wi_ref,
                    product_id="prod-mall",
                    agent=ag_k,
                    duration_ms=int(dur_ms * mult),
                    data={
                        "role": role,
                        "type": "model",
                        "provider": "volcengine" if "doubao" in model else ("deepseek" if "deepseek" in model else "dashscope"),
                        "request_id": f"req-{ag_k}-d{day_i}",
                        "model": model,
                        "call_count": int(c_cnt * mult),
                        "input_tokens": int(in_t * mult),
                        "output_tokens": int(out_t * mult),
                        "cost": round(cost_v * mult, 4),
                        "cost_source": "bill" if model != "qwen-vl-max" else "estimate",
                        "price_version": "2026-q4",
                        "ttft_ms": ttft,
                        "outcome": "SUCCESS",
                    },
                )
            )
            facts.append(
                FactIn(
                    kind="call",
                    object_id=f"tool-{ag_k}-d{day_i}",
                    version=1,
                    occurred_at=day_iso,
                    source="autowonder",
                    title=f"{ag_k} 工具调用",
                    workitem_id=wi_ref,
                    product_id="prod-mall",
                    agent=ag_k,
                    duration_ms=180,
                    data={
                        "role": role,
                        "type": "tool",
                        "tool_call_id": f"tc-{ag_k}-d{day_i}",
                        "tool": "playwright_act" if ag_k == "ui-exec-agent" else "sls_log_query",
                        "outcome": "SUCCESS",
                    },
                )
            )

    ingest_facts(db, project.id, facts)
    publish_snapshot(db, project.id)

SAMPLE_PRD_MD = """# 促销中心满减与优惠券叠加 PRD (v1.3)

## 1. 背景与目标
为支持大促期间多层级促销玩法，订单结算页需要支持「店铺满减」与「平台优惠券」叠加计算，并保证退款分摊金额精确到分。

## 2. 促销活动优先级
单品直降 > 店铺满减 > 平台优惠券 > 红包抵扣。所有优惠按此固定顺序依次折算，不允许逆向重算。

## 3. 优惠叠加计算规则

### 3.1 跨级门槛计算顺序
当订单同时命中店铺满减与平台优惠券时，必须先计算店铺满减后的实际应付金额，再以此金额校验平台优惠券的使用门槛；若满减后金额低于平台券门槛，平台券须自动置灰且不可勾选。

### 3.2 边界与精度约束
门槛比较包含等于（>=），所有金额与分摊比例计算精度保留至分（两位小数），采用四舍五入（HALF_UP）策略。

## 4. 逆向退款规则

### 4.1 拆单部分退款
主订单拆分为多个子单后，仅部分子单发起退款的，已核销的平台优惠券按实付金额比例分摊且不予退回；仅当全部子单均全额退款时才退回有效期内的平台券。

### 4.2 过期优惠券处理
全额退款触发平台券退回时，若原优惠券已超过有效期，则不再退回至用户卡包，系统记录退款日志即可。
"""

SAMPLE_TEST_PLAN_MD = """# v2.4.0 促销中心测试方案与风险矩阵

## 1. 测试目标
验证大促期间「店铺满减 + 平台优惠券」叠加计算、边界精度与拆单退款逻辑的准确性。

## 2. 核心测试范围
- 订单结算页优惠叠加计算与置灰交互
- 满减后实付恰好等于券门槛（>=）边界校验
- 拆单部分退款与全额退款的券分摊及回滚

## 3. 风险矩阵
| 风险等级 | 风险描述 | 缓解措施 |
| :--- | :--- | :--- |
| 高 | 满减后未重算券门槛导致超额抵扣 | 增加 P0 边界自动化回归用例 |
| 中 | 拆单退款分摊尾差 0.01 元 | 补齐 3 子单/5 子单分摊精度断言 |
"""


def _seed_sdk_telemetry_demo(db: Session, project: Project, version: Version | None) -> None:
    """Idempotently seed 7-day realistic SDK cost/perf/usage telemetry for demo project."""
    if db.scalar(
        select(TelemetryEvent.id).where(TelemetryEvent.event_id == "seed-sdk-llm-day-0-0")
    ):
        return
    now = datetime.utcnow()
    vid = version.id if version else None

    daily_profiles = [
        {"cases": 8, "yaml": 3, "diag": 1, "sls": 1, "sls_hit": True, "mod": "满减与优惠券叠加"},
        {"cases": 11, "yaml": 4, "diag": 2, "sls": 1, "sls_hit": True, "mod": "选商发起"},
        {"cases": 9, "yaml": 3, "diag": 1, "sls": 0, "sls_hit": False, "mod": "逆向退款与券回滚"},
        {"cases": 14, "yaml": 5, "diag": 2, "sls": 2, "sls_hit": True, "mod": "选商发起"},
        {"cases": 12, "yaml": 4, "diag": 1, "sls": 1, "sls_hit": False, "mod": "交易主流程"},
        {"cases": 16, "yaml": 6, "diag": 2, "sls": 2, "sls_hit": True, "mod": "满减与优惠券叠加"},
        {"cases": 15, "yaml": 5, "diag": 2, "sls": 2, "sls_hit": True, "mod": "选商发起"},
    ]

    for day_idx, prof in enumerate(daily_profiles):
        dt = now - timedelta(days=6 - day_idx)
        run_key = f"gl-demo-day-{day_idx + 1}"
        # 1. Case exec events (Playwright fast + Midscene YAML slower)
        for ci in range(prof["cases"]):
            is_yaml = ci < prof["yaml"]
            dur = (9200 + ci * 1850 + day_idx * 400) if is_yaml else (1400 + ci * 320)
            db.add(
                TelemetryEvent(
                    event_id=f"seed-sdk-case-d{day_idx}-c{ci}",
                    project_id=project.id,
                    version_id=vid,
                    event_name="sdk.case_exec",
                    source="SDK",
                    producer_name="@company/e2e-sdk",
                    trace_id=run_key,
                    dimensions={
                        "repo_key": "mall-e2e",
                        "run_key": run_key,
                        "module": prof["mod"],
                        "engine": "midscene-yaml" if is_yaml else "playwright",
                        "status": "failed" if ci < prof["diag"] else "passed",
                        "case_name": f"{prof['mod']} - 核心场景 #{ci + 1}",
                        "trigger_type": "CI" if day_idx % 2 == 0 else "MANUAL",
                        "env_name": "staging",
                    },
                    metrics={
                        "duration_ms": dur,
                        "step_count": 6 if is_yaml else 4,
                        "ai_call_count": 4 if is_yaml else 0,
                        "retry_count": 1 if (ci == 0 and day_idx in (1, 4)) else 0,
                    },
                    occurred_at=dt,
                )
            )
            if is_yaml:
                p_tok = 4600 + ci * 650
                c_tok = 950 + ci * 140
                db.add(
                    TelemetryEvent(
                        event_id=f"seed-sdk-llm-day-{day_idx}-{ci}",
                        project_id=project.id,
                        version_id=vid,
                        event_name="sdk.llm_call",
                        source="SDK",
                        producer_name="@company/e2e-sdk",
                        trace_id=run_key,
                        dimensions={
                            "repo_key": "mall-e2e",
                            "run_key": run_key,
                            "capability": "midscene_vision",
                            "model": "qwen2.5-vl-72b",
                            "status": "ok",
                            "module": prof["mod"],
                            "case_name": f"{prof['mod']} - 核心场景 #{ci + 1}",
                        },
                        metrics={
                            "call_count": 4,
                            "latency_ms": 2300 + ci * 280,
                            "prompt_tokens": p_tok,
                            "completion_tokens": c_tok,
                            "total_tokens": p_tok + c_tok,
                        },
                        occurred_at=dt,
                    )
                )

        # 2. ReAct diagnosis LLM + tool calls + SLS queries
        for di in range(prof["diag"]):
            p_tok = 2900 + di * 520
            c_tok = 680 + di * 130
            is_timeout = day_idx == 2 and di == 0
            db.add(
                TelemetryEvent(
                    event_id=f"seed-sdk-diag-d{day_idx}-{di}",
                    project_id=project.id,
                    version_id=vid,
                    event_name="sdk.llm_call",
                    source="SDK",
                    producer_name="@company/e2e-sdk",
                    trace_id=run_key,
                    dimensions={
                        "repo_key": "mall-e2e",
                        "run_key": run_key,
                        "capability": "react_diagnosis",
                        "model": "doubao-seed-2-1-turbo-260628",
                        "status": "timeout" if is_timeout else "ok",
                        "module": prof["mod"],
                        "case_name": f"{prof['mod']} - 核心场景 #{di + 1}",
                    },
                    metrics={
                        "call_count": 2,
                        "latency_ms": 4800 if is_timeout else (2150 + di * 410),
                        "prompt_tokens": p_tok,
                        "completion_tokens": c_tok,
                        "total_tokens": p_tok + c_tok,
                    },
                    occurred_at=dt,
                )
            )
            for ti, tname in enumerate(["search_network_timeline", "read_case_source"]):
                db.add(
                    TelemetryEvent(
                        event_id=f"seed-sdk-tool-d{day_idx}-{di}-{ti}",
                        project_id=project.id,
                        version_id=vid,
                        event_name="sdk.tool_call",
                        source="SDK",
                        producer_name="@company/e2e-sdk",
                        trace_id=run_key,
                        dimensions={
                            "tool_name": tname,
                            "capability": "react_diagnosis",
                            "status": "ok",
                            "module": prof["mod"],
                        },
                        metrics={"call_count": 1, "duration_ms": 4 + ti * 2},
                        occurred_at=dt,
                    )
                )

        for si in range(prof["sls"]):
            db.add(
                TelemetryEvent(
                    event_id=f"seed-sdk-sls-d{day_idx}-{si}",
                    project_id=project.id,
                    version_id=vid,
                    event_name="sdk.tool_call",
                    source="SDK",
                    producer_name="@company/e2e-sdk",
                    trace_id=run_key,
                    dimensions={
                        "tool_name": "http_sls_query",
                        "capability": "react_diagnosis",
                        "status": "ok",
                        "module": prof["mod"],
                        "sls_hit": prof["sls_hit"],
                    },
                    metrics={"call_count": 1, "duration_ms": 180 + si * 65},
                    occurred_at=dt,
                )
            )

        # 3. AI translate & report generated events
        db.add(
            TelemetryEvent(
                event_id=f"seed-sdk-trans-d{day_idx}",
                project_id=project.id,
                version_id=vid,
                event_name="sdk.llm_call",
                source="SDK",
                producer_name="@company/e2e-sdk",
                trace_id=run_key,
                dimensions={
                    "repo_key": "mall-e2e",
                    "run_key": run_key,
                    "capability": "ai_translate",
                    "model": "doubao-seed-2-1-turbo-260628",
                    "status": "ok",
                    "module": prof["mod"],
                },
                metrics={
                    "call_count": 1,
                    "latency_ms": 1150 + day_idx * 90,
                    "prompt_tokens": 920,
                    "completion_tokens": 410,
                    "total_tokens": 1330,
                },
                occurred_at=dt,
            )
        )
        db.add(
            TelemetryEvent(
                event_id=f"seed-sdk-report-d{day_idx}",
                project_id=project.id,
                version_id=vid,
                event_name="sdk.report_generated",
                source="SDK",
                producer_name="@company/e2e-sdk",
                trace_id=run_key,
                dimensions={
                    "repo_key": "mall-e2e",
                    "run_key": run_key,
                    "trigger_type": "CI" if day_idx % 2 == 0 else "MANUAL",
                    "env_name": "staging",
                    "sls_enabled": True,
                },
                metrics={
                    "total_ms": 9600 + prof["diag"] * 3800,
                    "translate_ms": 1280,
                    "diagnose_ms": prof["diag"] * 3600,
                    "total_cases": prof["cases"],
                    "failed_cases": prof["diag"],
                },
                occurred_at=dt,
            )
        )
    db.commit()


def seed_demo_data(db: Session) -> None:
    ensure_preset_metrics(db)

    existing_proj = db.scalar(select(Project).where(Project.project_key == "mall-trade"))
    if existing_proj:
        existing_ver = db.scalar(select(Version).where(Version.project_id == existing_proj.id))
        _seed_sdk_telemetry_demo(db, existing_proj, existing_ver)
        _seed_evaluation_observability_demo(db, existing_proj)
        return

    now = datetime.utcnow()

    project = Project(
        project_key="mall-trade",
        name="电商交易中心",
        description="交易下单、促销满减、支付与逆向退款核心域",
    )
    db.add(project)
    db.flush()

    version = Version(project_id=project.id, name="v2.4.0", enabled=True)
    db.add(version)
    db.flush()

    mod_promo = Module(project_id=project.id, name="满减与优惠券叠加", pos=1)
    mod_refund = Module(project_id=project.id, name="逆向退款与券回滚", pos=2)
    db.add_all([mod_promo, mod_refund])
    db.flush()

    req = Requirement(
        project_id=project.id,
        version_id=version.id,
        external_id="REQ-2041",
        title="促销中心满减与优惠券叠加升级",
        source_url="https://docs.example.com/req/2041",
        status="ACTIVE",
    )
    db.add(req)
    db.flush()

    doc = KnowledgeDoc(
        project_id=project.id,
        requirement_id=req.id,
        title="促销中心满减与优惠券叠加 PRD.md",
        doc_version="v1.3",
        markdown_content=SAMPLE_PRD_MD,
        content_hash=sha256_text(SAMPLE_PRD_MD),
        source_url="https://docs.example.com/prd/2041",
    )
    db.add(doc)
    db.flush()

    sliced = slice_markdown(SAMPLE_PRD_MD)
    block_map: dict[str, KnowledgeBlock] = {}
    for b in sliced:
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
        db.flush()
        block_map[b.heading_path] = kb

    def find_block(keyword: str) -> KnowledgeBlock:
        for path, kb in block_map.items():
            if keyword in path or keyword in kb.content:
                return kb
        return next(iter(block_map.values()))

    blk_order = find_block("3.1 跨级门槛计算顺序")
    blk_bound = find_block("3.2 边界与精度约束")
    blk_refund = find_block("4.1 拆单部分退款")
    blk_expire = find_block("4.2 过期优惠券处理")

    batch_mind = DeliveryBatch(
        project_id=project.id,
        version_id=version.id,
        requirement_id=req.id,
        source_system="case-design-agent",
        batch_type="MINDMAP",
        external_task_id="ext-task-2041-01",
        model_name="gemini-2.5-pro",
        status="SUCCESS",
        prompt_tokens=28400,
        completion_tokens=14400,
        duration_ms=24600,
        trace_id="trace-2041-mind-01",
    )
    db.add(batch_mind)
    db.flush()

    tp1 = TestPoint(
        project_id=project.id,
        batch_id=batch_mind.id,
        module_id=mod_promo.id,
        name="满减后门槛重算校验",
        category="核心规则",
        priority="P0",
        verification="验证店铺满减折算后的应付金额低于/等于/高于平台券门槛时的可选状态。",
    )
    tp2 = TestPoint(
        project_id=project.id,
        batch_id=batch_mind.id,
        module_id=mod_refund.id,
        name="拆单部分退款与过期券回滚",
        category="逆向流程",
        priority="P0",
        verification="校验拆单部分退款不退券、全额退款退回有效券、过期券不退回。",
    )
    db.add_all([tp1, tp2])
    db.flush()

    tc1 = FunctionalCase(
        project_id=project.id,
        module_id=mod_promo.id,
        version_id=version.id,
        batch_id=batch_mind.id,
        test_point_id=tp1.id,
        case_code="TC-101",
        name="满 300 减 50 后实付 250，不可叠加满 280 平台券",
        priority="P0",
        precondition="账号拥有满 280 减 30 平台券；购物车商品总价 300.00 元参与满 300 减 50",
        steps=[
            {"step": "进入确认订单页并勾选店铺满 300 减 50", "expected": "实付金额更新为 250.00 元"},
            {"step": "展开平台优惠券列表", "expected": "满 280 减 30 平台券自动置灰且不可勾选"},
        ],
        tags=["促销", "P0", "叠加"],
    )
    tc2 = FunctionalCase(
        project_id=project.id,
        module_id=mod_promo.id,
        version_id=version.id,
        batch_id=batch_mind.id,
        test_point_id=tp1.id,
        case_code="TC-102",
        name="满减后实付恰好等于 280.00 元门槛边界可叠加",
        priority="P1",
        precondition="购物车商品总价 330.00 元，满 300 减 50 后实付 280.00 元",
        steps=[
            {"step": "进入确认订单页勾选满 300 减 50", "expected": "折后金额为 280.00 元"},
            {"step": "勾选满 280 减 30 平台券", "expected": "勾选成功，最终实付 250.00 元"},
        ],
        tags=["边界值", "精度"],
    )
    tc3 = FunctionalCase(
        project_id=project.id,
        module_id=mod_refund.id,
        version_id=version.id,
        batch_id=batch_mind.id,
        test_point_id=tp2.id,
        case_code="TC-103",
        name="拆单部分退款时平台券按比例分摊且不退回",
        priority="P0",
        precondition="主单拆分为 2 个子单，已核销满 280 减 30 平台券",
        steps=[
            {"step": "仅对子单 A 发起全额退款", "expected": "退款金额扣除分摊优惠，精确到分"},
            {"step": "检查用户卡包中该平台券状态", "expected": "仍为「已使用」，不退回"},
        ],
        tags=["退款", "拆单"],
    )
    tc4 = FunctionalCase(
        project_id=project.id,
        module_id=mod_refund.id,
        version_id=version.id,
        batch_id=batch_mind.id,
        test_point_id=tp2.id,
        case_code="TC-104",
        name="全部子单退款时已过期平台券不退回卡包",
        priority="P2",
        precondition="主单核销的平台券已超过有效期",
        steps=[
            {"step": "全部子单均发起全额退款并审核通过", "expected": "退款成功，卡包不恢复已过期券，系统记录日志"},
        ],
        tags=["退款", "过期券"],
    )
    db.add_all([tc1, tc2, tc3, tc4])
    db.flush()

    evidences = [
        EvidenceRef(
            target_type="TEST_POINT",
            target_id=tp1.id,
            doc_id=doc.id,
            block_id=blk_order.id,
            quote_text=blk_order.content,
            quote_hash=blk_order.content_hash,
        ),
        EvidenceRef(
            target_type="FUNCTIONAL_CASE",
            target_id=tc1.id,
            doc_id=doc.id,
            block_id=blk_order.id,
            quote_text="若满减后金额低于平台券门槛，平台券须自动置灰且不可勾选。",
            quote_hash=sha256_text("若满减后金额低于平台券门槛，平台券须自动置灰且不可勾选。"),
        ),
        EvidenceRef(
            target_type="FUNCTIONAL_CASE",
            target_id=tc2.id,
            doc_id=doc.id,
            block_id=blk_bound.id,
            quote_text=blk_bound.content,
            quote_hash=blk_bound.content_hash,
        ),
        EvidenceRef(
            target_type="TEST_POINT",
            target_id=tp2.id,
            doc_id=doc.id,
            block_id=blk_refund.id,
            quote_text=blk_refund.content,
            quote_hash=blk_refund.content_hash,
        ),
        EvidenceRef(
            target_type="FUNCTIONAL_CASE",
            target_id=tc3.id,
            doc_id=doc.id,
            block_id=blk_refund.id,
            quote_text="仅部分子单发起退款的，已核销的平台优惠券按实付金额比例分摊且不予退回",
            quote_hash=sha256_text("仅部分子单发起退款的，已核销的平台优惠券按实付金额比例分摊且不予退回"),
        ),
        EvidenceRef(
            target_type="FUNCTIONAL_CASE",
            target_id=tc4.id,
            doc_id=doc.id,
            block_id=blk_expire.id,
            quote_text=blk_expire.content,
            quote_hash=blk_expire.content_hash,
        ),
    ]
    db.add_all(evidences)

    # Delivery artifacts
    art_mind = DeliveryArtifact(
        project_id=project.id,
        version_id=version.id,
        requirement_id=req.id,
        batch_id=batch_mind.id,
        artifact_type="MINDMAP",
        render_mode="MINDMAP",
        title="订单满减与优惠券叠加测试点脑图",
        producer_name="case-design-agent",
        summary_json={"test_points": 2, "cases": 4, "evidence_coverage": 100.0},
        review_status="PENDING",
    )
    art_plan = DeliveryArtifact(
        project_id=project.id,
        version_id=version.id,
        requirement_id=req.id,
        artifact_type="TEST_PLAN",
        render_mode="MARKDOWN",
        title="v2.4.0 促销中心测试方案与风险矩阵",
        producer_name="test-plan-agent",
        content_text=SAMPLE_TEST_PLAN_MD,
        summary_json={"sections": 3, "high_risks": 1},
        review_status="PENDING",
    )
    db.add_all([art_mind, art_plan])

    # UI automation repo + run + case records
    repo = UiAutoRepo(
        project_id=project.id,
        repo_key="mall-e2e",
        git_url="https://gitlab.example.com/qa-automation/mall-e2e.git",
        default_branch="main",
        gitlab_project_id="1024",
        sdk_version="1.2.0",
        lint_status="PASS",
    )
    db.add(repo)
    db.flush()

    ui_run = UiExecutionRun(
        project_id=project.id,
        version_id=version.id,
        repo_id=repo.id,
        run_key="gl-1042",
        pipeline_id="1042",
        branch="main",
        plan_key="post-deploy-smoke",
        trigger_type="CI",
        env_name="staging",
        runner_node="ubuntu-4c8g-e2e-runner",
        status="FAILED",
        total_count=3,
        passed_count=2,
        failed_count=1,
        pass_rate=Decimal("66.67"),
        duration_ms=42800,
        report_url="/storage/reports/gl-1042/index.html",
        summary_json={"statistic": {"total": 3, "passed": 2, "failed": 1, "broken": 0}},
        started_at=now - timedelta(minutes=15),
        finished_at=now - timedelta(minutes=14),
    )
    db.add(ui_run)
    db.flush()

    rec_fail = UiCaseExecRecord(
        run_id=ui_run.id,
        case_name="下单页叠加满减与平台优惠券校验",
        module_name="满减与优惠券叠加",
        engine_type="YAML",
        status="FAILED",
        retry_count=1,
        duration_ms=18400,
        error_category="业务断言失败",
        error_message="AssertionError: 期望实付金额 ¥250.00（满 280 券不可勾选），实际页面展示 ¥220.00",
        step_snapshots=[
            {
                "index": 1,
                "title": "打开商品详情页并加购 300 元测试商品",
                "action": "node: cart.addItem",
                "status": "PASSED",
                "duration_ms": 2100,
                "time_offset": "00:02.1",
                "changed": False,
            },
            {
                "index": 2,
                "title": "点击「去结算」进入确认订单页",
                "action": "aiAct: 点击去结算按钮",
                "status": "PASSED",
                "duration_ms": 4700,
                "time_offset": "00:06.8",
                "changed": True,
                "expected_value": "立即结算",
                "actual_value": "去结算(1)",
            },
            {
                "index": 3,
                "title": "勾选店铺满 300 减 50 活动",
                "action": "aiAct: 选择满 300 减 50",
                "status": "PASSED",
                "duration_ms": 3700,
                "time_offset": "00:10.5",
                "changed": False,
            },
            {
                "index": 4,
                "title": "断言满 280 减 30 平台券置灰不可用",
                "action": "aiAssert: 校验满 280 券不可勾选",
                "status": "FAILED",
                "duration_ms": 7900,
                "time_offset": "00:14.2",
                "changed": False,
                "error": "实际金额 ¥220.00，平台券仍处于可选状态",
            },
        ],
        ai_token_usage={"prompt_tokens": 5200, "completion_tokens": 1100},
        replay_rel_path="data/replay/checkout-coupon.json",
    )
    rec_pass1 = UiCaseExecRecord(
        run_id=ui_run.id,
        case_name="标准商品加购并提交普通订单",
        module_name="交易主流程",
        engine_type="PW",
        status="PASSED",
        retry_count=0,
        duration_ms=9200,
        step_snapshots=[
            {"index": 1, "title": "登录测试账号", "action": "node: auth.login", "status": "PASSED", "duration_ms": 2400, "time_offset": "00:02.4", "changed": False},
            {"index": 2, "title": "加购并提交订单", "action": "test.step: submitOrder", "status": "PASSED", "duration_ms": 6800, "time_offset": "00:09.2", "changed": False},
        ],
        replay_rel_path="data/replay/order-create.json",
    )
    rec_pass2 = UiCaseExecRecord(
        run_id=ui_run.id,
        case_name="拆单部分退款金额精度校验",
        module_name="逆向退款与券回滚",
        engine_type="PW",
        status="PASSED",
        retry_count=0,
        duration_ms=15200,
        step_snapshots=[
            {"index": 1, "title": "创建拆单订单", "action": "node: order.createSplit", "status": "PASSED", "duration_ms": 7100, "time_offset": "00:07.1", "changed": False},
            {"index": 2, "title": "子单部分退款并校验金额", "action": "test.step: assertRefund", "status": "PASSED", "duration_ms": 8100, "time_offset": "00:15.2", "changed": False},
        ],
        replay_rel_path="data/replay/split-refund.json",
    )
    db.add_all([rec_fail, rec_pass1, rec_pass2])

    art_ui = DeliveryArtifact(
        project_id=project.id,
        version_id=version.id,
        requirement_id=req.id,
        ui_run_id=ui_run.id,
        artifact_type="UI_REPORT",
        render_mode="ALLURE_IFRAME",
        title="mall-e2e #1042 回归测试报告",
        producer_name="gitlab-e2e-runner",
        entry_url=ui_run.report_url,
        summary_json={"total": 3, "passed": 2, "failed": 1, "pass_rate": 66.67},
        review_status="VIEWED",
    )
    db.add(art_ui)

    # 7-day sample telemetry events
    sample_counts = [12, 18, 15, 24, 21, 30, 26]
    for idx, cnt in enumerate(sample_counts):
        dt = now - timedelta(days=6 - idx)
        db.add(
            TelemetryEvent(
                event_id=f"seed-evt-day-{idx}",
                project_id=project.id,
                version_id=version.id,
                event_name="agent.mindmap_delivered",
                source="AGENT",
                producer_name="case-design-agent",
                trace_id=f"trace-seed-{idx}",
                dimensions={"module": "促销中心", "model": "gemini-2.5-pro"},
                metrics={"cases": cnt, "tokens": cnt * 1400, "duration_ms": 18000 + idx * 900},
                occurred_at=dt,
            )
        )
    db.add(
        TelemetryEvent(
            event_id="seed-evt-ui-1042",
            project_id=project.id,
            version_id=version.id,
            event_name="ui.run_completed",
            source="CI",
            producer_name="gitlab-e2e-runner",
            trace_id="gl-1042",
            dimensions={"repo": "mall-e2e", "engine": "YAML+PW", "env": "staging"},
            metrics={"total": 3, "passed": 2, "failed": 1, "duration_ms": 42800},
            occurred_at=now - timedelta(minutes=14),
        )
    )
    db.commit()
    _seed_sdk_telemetry_demo(db, project, version)
    _seed_evaluation_observability_demo(db, project)
    recompute_project_metrics(db, project.id)
