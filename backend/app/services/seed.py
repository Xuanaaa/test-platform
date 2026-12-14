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
    recompute_project_metrics(db, project.id)
