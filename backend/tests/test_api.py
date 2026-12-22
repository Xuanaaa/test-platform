from fastapi.testclient import TestClient

from app.main import app


def test_full_platform_workflow():
    with TestClient(app) as client:
        # 1. Health & seeded projects
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        projects = client.get("/api/v1/projects").json()
        assert any(p["project_key"] == "mall-trade" for p in projects)
        proj_id = next(p["id"] for p in projects if p["project_key"] == "mall-trade")

        # 2. Seeded mindmap & evidence
        arts = client.get("/api/v1/artifacts", params={"project_id": proj_id}).json()
        mind_art = next(a for a in arts if a["artifact_type"] == "MINDMAP")
        mindmap = client.get(f"/api/v1/artifacts/{mind_art['id']}/mindmap").json()
        assert mindmap["total_points"] >= 2
        assert mindmap["total_cases"] >= 4
        assert mindmap["evidence_coverage_rate"] == 100.0

        # 3. Lightweight review mark
        rev = client.patch(
            f"/api/v1/artifacts/{mind_art['id']}/review",
            json={"review_status": "VIEWED", "review_note": "已审阅通过"},
        )
        assert rev.status_code == 200
        assert rev.json()["review_status"] == "VIEWED"

        # 4. External Ingest: Knowledge Doc auto-slicing
        doc_res = client.post(
            "/api/v1/ingest/knowledge-docs",
            json={
                "project_key": "mall-trade",
                "title": "支付回调幂等规范.md",
                "doc_version": "v1.0",
                "markdown_content": "# 支付回调\n\n## 1. 幂等规则\n相同交易单号重复回调必须返回成功且不重复入账。\n",
            },
        )
        assert doc_res.status_code == 200
        doc = doc_res.json()
        assert doc["block_count"] >= 1
        blk_key = doc["blocks"][0]["block_key"]

        # 5. External Ingest: Mindmap Bundle with evidence
        bundle_res = client.post(
            "/api/v1/ingest/mindmap-bundle",
            json={
                "project_key": "mall-trade",
                "version_name": "v2.4.0",
                "title": "支付回调幂等测试脑图",
                "producer_name": "external-case-agent",
                "model_name": "gemini-2.5-pro",
                "prompt_tokens": 2000,
                "completion_tokens": 800,
                "duration_ms": 5400,
                "test_points": [
                    {
                        "module_name": "支付回调",
                        "name": "重复回调幂等校验",
                        "priority": "P0",
                        "evidences": [
                            {
                                "doc_id": doc["id"],
                                "block_key": blk_key,
                                "quote_text": "相同交易单号重复回调必须返回成功且不重复入账。",
                            }
                        ],
                        "cases": [
                            {
                                "case_code": "TC-201",
                                "name": "同一交易号并发回调两次仅入账一次",
                                "priority": "P0",
                                "steps": [{"step": "并发发送两次支付成功回调", "expected": "均返回 200，账户余额仅增加一次"}],
                                "evidences": [
                                    {
                                        "doc_id": doc["id"],
                                        "block_key": blk_key,
                                        "quote_text": "相同交易单号重复回调必须返回成功且不重复入账。",
                                    }
                                ],
                            }
                        ],
                    }
                ],
            },
        )
        assert bundle_res.status_code == 200
        new_art = bundle_res.json()
        new_mind = client.get(f"/api/v1/artifacts/{new_art['id']}/mindmap").json()
        assert new_mind["total_cases"] == 1
        assert new_mind["modules"][0]["test_points"][0]["evidences"][0]["doc_id"] == doc["id"]

        # 6. External Ingest: Telemetry Event idempotency
        ev_payload = {
            "event_id": "evt-test-unique-001",
            "project_key": "mall-trade",
            "version_name": "v2.4.0",
            "event_name": "agent.test_plan_generated",
            "source": "AGENT",
            "producer_name": "external-plan-agent",
            "metrics": {"cases": 5, "tokens": 3200},
        }
        r1 = client.post("/api/v1/ingest/telemetry/events", json=ev_payload).json()
        r2 = client.post("/api/v1/ingest/telemetry/events", json=ev_payload).json()
        assert r1 == {"inserted": 1, "skipped_duplicate": 0}
        assert r2 == {"inserted": 0, "skipped_duplicate": 1}

        # 7. External Ingest: UI Run + Case records
        ui_res = client.post(
            "/api/v1/ingest/ui-runs",
            json={
                "project_key": "mall-trade",
                "version_name": "v2.4.0",
                "repo_key": "mall-e2e",
                "run_key": "gl-1099",
                "status": "PASSED",
                "duration_ms": 12000,
                "report_url": "/storage/reports/gl-1099/index.html",
                "case_records": [
                    {
                        "case_name": "支付成功回跳校验",
                        "module_name": "支付回调",
                        "engine_type": "PW",
                        "status": "PASSED",
                        "duration_ms": 12000,
                    }
                ],
            },
        )
        assert ui_res.status_code == 200
        assert ui_res.json()["pass_rate"] == 100.0

        # 8. Dashboard & Metric Definitions
        dash = client.get("/api/v1/dashboard/overview", params={"project_id": proj_id}).json()
        assert dash["artifact_total"] >= 4
        assert dash["total_tokens"] > 0

        defs = client.get("/api/v1/metrics/definitions").json()
        assert len(defs) >= 14
        def_codes = {d["metric_code"] for d in defs}
        assert {"sdk_llm_cost_cny", "sdk_case_p95_ms", "sdk_llm_p95_ms", "sdk_llm_call_count", "sdk_llm_success_rate", "sdk_sls_query_count"}.issubset(def_codes)

        # 9. SDK Cost / Performance / Call Volume Telemetry Ingest & Aggregation
        sdk_batch = [
            {
                "event_id": "sdk-test-case-1",
                "project_key": "mall-trade",
                "version_name": "v2.4.0",
                "event_name": "sdk.case_exec",
                "source": "SDK",
                "producer_name": "@company/e2e-sdk",
                "trace_id": "run-metrics-001",
                "dimensions": {
                    "repo_key": "mall-e2e",
                    "run_key": "run-metrics-001",
                    "module": "选商发起",
                    "engine": "playwright",
                    "status": "failed",
                    "case_name": "选商提交 HTTP200 业务异常",
                    "trigger_type": "CI",
                },
                "metrics": {"duration_ms": 2200, "step_count": 4, "retry_count": 0},
            },
            {
                "event_id": "sdk-test-llm-1",
                "project_key": "mall-trade",
                "version_name": "v2.4.0",
                "event_name": "sdk.llm_call",
                "source": "SDK",
                "producer_name": "@company/e2e-sdk",
                "trace_id": "run-metrics-001",
                "dimensions": {
                    "repo_key": "mall-e2e",
                    "run_key": "run-metrics-001",
                    "capability": "react_diagnosis",
                    "model": "doubao-seed-2-1-turbo-260628",
                    "status": "ok",
                    "module": "选商发起",
                    "case_name": "选商提交 HTTP200 业务异常",
                },
                "metrics": {
                    "call_count": 2,
                    "latency_ms": 2400,
                    "prompt_tokens": 3000,
                    "completion_tokens": 800,
                    "total_tokens": 3800,
                    "estimated_cost_cny": 0.004,
                },
            },
            {
                "event_id": "sdk-test-tool-sls-1",
                "project_key": "mall-trade",
                "version_name": "v2.4.0",
                "event_name": "sdk.tool_call",
                "source": "SDK",
                "producer_name": "@company/e2e-sdk",
                "trace_id": "run-metrics-001",
                "dimensions": {
                    "tool_name": "http_sls_query",
                    "capability": "react_diagnosis",
                    "status": "ok",
                    "module": "选商发起",
                    "sls_hit": True,
                },
                "metrics": {"call_count": 1, "duration_ms": 145},
            },
            {
                "event_id": "sdk-test-report-1",
                "project_key": "mall-trade",
                "version_name": "v2.4.0",
                "event_name": "sdk.report_generated",
                "source": "SDK",
                "producer_name": "@company/e2e-sdk",
                "trace_id": "run-metrics-001",
                "dimensions": {"repo_key": "mall-e2e", "run_key": "run-metrics-001", "trigger_type": "CI"},
                "metrics": {"total_ms": 7500, "translate_ms": 900, "diagnose_ms": 5100, "total_cases": 1},
            },
        ]
        ing1 = client.post("/api/v1/ingest/telemetry/events", json=sdk_batch)
        assert ing1.status_code == 200
        assert ing1.json() == {"inserted": 4, "skipped_duplicate": 0}
        # Idempotent replay
        ing2 = client.post("/api/v1/ingest/telemetry/events", json=sdk_batch)
        assert ing2.json() == {"inserted": 0, "skipped_duplicate": 4}

        # Verify dedicated endpoint & process-dashboard operations section
        ops_resp = client.get("/api/v1/dashboard/cost-perf-usage", params={"project_id": proj_id, "days": 7})
        assert ops_resp.status_code == 200
        ops = ops_resp.json()
        assert ops["cost"]["total_tokens"] > 0
        assert ops["cost"]["estimated_cost_cny"] > 0
        assert len(ops["cost"]["by_capability"]) >= 2
        assert len(ops["cost"]["by_model"]) >= 2
        assert ops["performance"]["case_p95_ms"] >= ops["performance"]["case_p50_ms"] > 0
        assert ops["performance"]["llm_p95_ms"] >= ops["performance"]["llm_p50_ms"] > 0
        assert ops["performance"]["report_avg_ms"] > 0
        assert ops["usage"]["llm_call_total"] > 0
        assert 0 < ops["usage"]["llm_success_rate"] <= 100.0
        assert ops["usage"]["sls_query_total"] >= 1
        assert ops["usage"]["sls_hit_rate"] > 0
        assert len(ops["daily_ops_trend"]) == 7

        proc_dash = client.get("/api/v1/process-dashboard", params={"project_id": proj_id, "days": 14}).json()
        assert proc_dash["operations"]["window_days"] == 14
        assert len(proc_dash["operations"]["daily_ops_trend"]) == 14

        # 10. Execution Plan (1 Plan -> Many Runs, latest-run rollup & blocker classification)
        plans_list = client.get("/api/v1/execution-plans", params={"project_id": proj_id}).json()
        assert any(p["plan_key"] == "plan-v24-promo-checkout" for p in plans_list)

        plan_key = "plan-170-workflow-test"
        create_plan_res = client.post(
            "/api/v1/ingest/execution-plans",
            json={
                "project_key": "mall-trade",
                "repo_key": "mall-e2e",
                "plan_key": plan_key,
                "name": "选商与合规自动化验收计划（手工用例转化）",
                "source_type": "MANUAL_CASES",
                "source_ref": "REQ-3001 · 手工用例集 (5条示例)",
                "branch": "release/3.0",
                "env_name": "staging",
                "planned_cases": [
                    {"case_code": "M-001", "name": "选商发起正常提交", "module": "选商", "suite": "cases/sourcing/submit.yaml", "engine": "YAML"},
                    {"case_code": "M-002", "name": "预售商品定金下单", "module": "交易", "suite": "specs/order/presale.spec.ts", "engine": "PW"},
                    {"case_code": "M-003", "name": "满减叠加平台券门槛校验", "module": "促销", "suite": "cases/promo/stack.yaml", "engine": "YAML"},
                    {"case_code": "M-004", "name": "合规组件五项状态筛选", "module": "合规", "suite": "cases/compliance/filter.yaml", "engine": "YAML"},
                    {"case_code": "M-005", "name": "供应商资质附件上传", "module": "合规", "suite": "cases/compliance/upload.yaml", "engine": "YAML"},
                ],
            },
        )
        assert create_plan_res.status_code == 200
        p0 = create_plan_res.json()
        assert p0["total_cases"] == 5
        assert p0["not_run_count"] == 5
        assert p0["run_count"] == 0

        # Run #1: partial batch of 3 cases (1 passed, 1 data_blocked, 1 business_issue)
        run1_res = client.post(
            "/api/v1/ingest/ui-runs",
            json={
                "project_key": "mall-trade",
                "repo_key": "mall-e2e",
                "plan_key": plan_key,
                "run_key": "plan-test-run-01",
                "run_scope": "PARTIAL",
                "branch": "release/3.0",
                "duration_ms": 22000,
                "case_records": [
                    {"case_name": "选商发起正常提交", "module_name": "选商", "suite": "cases/sourcing/submit.yaml", "engine_type": "YAML", "status": "PASSED", "duration_ms": 8000},
                    {
                        "case_name": "预售商品定金下单",
                        "module_name": "交易",
                        "suite": "specs/order/presale.spec.ts",
                        "engine_type": "PW",
                        "status": "BLOCKED",
                        "duration_ms": 4000,
                        "block_category": "DATA_BLOCKED",
                        "diagnosis_phenomenon": "在「预售详情页」提交定金时提示无可用测试库存。",
                    },
                    {
                        "case_name": "满减叠加平台券门槛校验",
                        "module_name": "促销",
                        "suite": "cases/promo/stack.yaml",
                        "engine_type": "YAML",
                        "status": "FAILED",
                        "duration_ms": 10000,
                        "block_category": "BUSINESS_ISSUE",
                        "impact_level": "product_bug",
                        "diagnosis_phenomenon": "在「订单结算页」勾选满减后实付金额错误且未置灰平台券。",
                    },
                ],
            },
        )
        assert run1_res.status_code == 200
        assert run1_res.json()["plan_key"] == plan_key

        d1 = client.get(f"/api/v1/execution-plans/{plan_key}").json()
        assert d1["total_cases"] == 5
        assert d1["executed_cases"] == 3
        assert d1["passed_count"] == 1
        assert d1["data_blocked_count"] == 1
        assert d1["business_issue_count"] == 1
        assert d1["not_run_count"] == 2
        assert d1["run_count"] == 1

        # Run #2: debug run fixing M-002 to PASSED, and running M-004 which fails with SCRIPT_ISSUE
        run2_res = client.post(
            "/api/v1/ingest/ui-runs",
            json={
                "project_key": "mall-trade",
                "repo_key": "mall-e2e",
                "plan_key": plan_key,
                "run_key": "plan-test-run-02-debug",
                "run_scope": "DEBUG",
                "branch": "release/3.0",
                "duration_ms": 18000,
                "case_records": [
                    {"case_name": "预售商品定金下单", "module_name": "交易", "suite": "specs/order/presale.spec.ts", "engine_type": "PW", "status": "PASSED", "duration_ms": 6000},
                    {
                        "case_name": "合规组件五项状态筛选",
                        "module_name": "合规",
                        "suite": "cases/compliance/filter.yaml",
                        "engine_type": "YAML",
                        "status": "FAILED",
                        "duration_ms": 12000,
                        "impact_level": "script_issue",
                        "diagnosis_phenomenon": "在「合规组件列表」加载时自动化脚本等待超时未点击下拉框。",
                    },
                ],
            },
        )
        assert run2_res.status_code == 200

        d2 = client.get(f"/api/v1/execution-plans/{plan_key}").json()
        assert d2["total_cases"] == 5
        assert d2["executed_cases"] == 4
        assert d2["passed_count"] == 2
        assert d2["data_blocked_count"] == 0
        assert d2["business_issue_count"] == 1
        assert d2["script_issue_count"] == 1
        assert d2["not_run_count"] == 1
        assert d2["run_count"] == 2
        assert len(d2["runs"]) == 2
        assert len(d2["plan_cases"]) == 5

        # Verify Agent/PM structured analysis endpoint
        analysis = client.get(f"/api/v1/execution-plans/{plan_key}/analysis").json()
        assert analysis["totals"]["passed_count"] == 2
        assert len(analysis["blockers"]["business_issue"]) == 1
        assert len(analysis["blockers"]["script_issue"]) == 1
        assert len(analysis["blockers"]["not_run"]) == 1
        assert analysis["blockers"]["not_run"][0]["case_code"] == "M-005"

        # Idempotent plan update adding 1 new case must preserve existing latest-run results
        resync = client.post(
            "/api/v1/ingest/execution-plans",
            json={
                "project_key": "mall-trade",
                "plan_key": plan_key,
                "name": "选商与合规自动化验收计划（补充用例）",
                "planned_cases": [
                    {"case_code": "M-001", "name": "选商发起正常提交", "module": "选商", "suite": "cases/sourcing/submit.yaml", "engine": "YAML"},
                    {"case_code": "M-006", "name": "新增异常边界用例", "module": "合规", "suite": "cases/compliance/edge.yaml", "engine": "YAML"},
                ],
            },
        ).json()
        assert resync["total_cases"] == 6
        assert resync["passed_count"] == 2
        assert resync["not_run_count"] == 2
