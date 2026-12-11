import os
import tempfile

# Use an isolated temporary SQLite file for fast self-contained unit tests
# (Production runtime uses MySQL 8.0 via DATABASE_URL in .env)
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["AUTO_CREATE_TABLES"] = "true"
os.environ["AUTO_SEED_DEMO"] = "true"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def test_full_platform_workflow():
    with TestClient(app) as client:
        # 1. Health & seeded projects
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        projects = client.get("/api/v1/projects").json()
        assert any(p["project_key"] == "mall-trade" for p in projects)
        proj_id = projects[0]["id"]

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
        assert len(defs) >= 8
