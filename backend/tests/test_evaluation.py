"""Comprehensive acceptance tests for QualityHub Automated Agent Business Effect Evaluation."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from app.database import SessionLocal
from app.evaluation.connectors import AutoWonderConnector, FeishuProjectConnector, extract_facts_from_autowonder_workitem
from app.evaluation.worker import create_eval_job, execute_job
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _create_isolated_project(client: TestClient, key: str, name: str) -> str:
    resp = client.post(
        "/api/v1/projects",
        json={"project_key": key, "name": name, "description": "isolated eval test"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def test_scenario_1_and_2_120_cases_first_pass_and_progressive_second_pass(client: TestClient):
    """
    Mandatory Scenario 1 & 2:
    - 120 manual cases, 10 OUT_OF_SCOPE -> N = 110.
    - R1: 50 direct pass + 10 self-healed pass = 60/110 = 54.55%.
    - Before any case enters R2 -> second_pass status == 'not_entered', value == None (NOT 0%).
    - User supplements 20 cases -> 15 pass R2 -> second_pass provisional 75/110 = 68.18%.
    - User supplements remaining 30 cases -> 15 pass R2 -> second_pass confirmed 90/110 = 81.82%.
    - Drilling into second_pass numerator returns 90 (60 R1-carried + 30 R2-passed), denominator 110, complement 20.
    """
    pid = _create_isolated_project(client, "eval-110-demo", "110用例验收项目")
    t0 = "2026-12-01T08:00:00Z"

    all_case_ids = [f"tc-{i:03d}" for i in range(1, 121)]
    facts = [
        {
            "kind": "scope",
            "object_id": "scope-b1",
            "version": 1,
            "occurred_at": t0,
            "batch_id": "b1",
            "workitem_id": "wi-110",
            "product_id": "prod-trade",
            "module": "结算",
            "data": {"complete": True, "case_ids": all_case_ids},
        }
    ]
    for idx, cid in enumerate(all_case_ids, start=1):
        is_excluded = idx > 110
        facts.append(
            {
                "kind": "case",
                "object_id": cid,
                "version": 1,
                "occurred_at": t0,
                "title": f"手工用例 {cid}",
                "batch_id": "b1",
                "workitem_id": "wi-110",
                "product_id": "prod-trade",
                "module": "结算",
                "agent": "e2e-bot",
                "data": {
                    "source_id": cid,
                    "source_version": "v1",
                    "scope": "OUT_OF_SCOPE" if is_excluded else "IN_SCOPE",
                    "excluded_reason": "历史兼容验证" if is_excluded else "",
                    "required_tests": [] if is_excluded else [{"test_id": f"auto-{cid}", "checkpoints": ["cp1"]}],
                    "input_version": "v1",
                },
            }
        )
        if not is_excluded:
            if idx <= 50:
                res, healed = "PASSED", False
            elif idx <= 60:
                res, healed = "PASSED", True
            else:
                res, healed = "FAILED", False
            facts.append(
                {
                    "kind": "attempt",
                    "object_id": f"att-r1-{cid}",
                    "version": 1,
                    "occurred_at": "2026-12-01T08:30:00Z",
                    "batch_id": "b1",
                    "workitem_id": "wi-110",
                    "product_id": "prod-trade",
                    "module": "结算",
                    "agent": "e2e-bot",
                    "data": {
                        "test_id": f"auto-{cid}",
                        "attempt_no": 1,
                        "result": res,
                        "healed": healed,
                        "links": [
                            {
                                "case_id": cid,
                                "passed_checks": ["cp1"] if res == "PASSED" else [],
                                "input_version": "v1",
                            }
                        ],
                    },
                }
            )
            if idx > 60:
                facts.append(
                    {
                        "kind": "problem",
                        "object_id": f"prob-{cid}",
                        "version": 1,
                        "occurred_at": "2026-12-01T08:40:00Z",
                        "batch_id": "b1",
                        "workitem_id": "wi-110",
                        "product_id": "prod-trade",
                        "module": "结算",
                        "data": {
                            "case_ids": [cid],
                            "round": 1,
                            "required": True,
                            "validated": False,
                        },
                    }
                )

    r1_ing = client.post("/api/v1/ingest/evaluations", json={"project_id": pid, "facts": facts})
    assert r1_ing.status_code == 200, r1_ing.text
    snap1 = r1_ing.json()["snapshot_id"]

    dash1 = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid, "snapshot_id": snap1}).json()
    assert dash1["generation"]["original"] == 120
    assert dash1["generation"]["excluded"] == 10
    assert dash1["generation"]["in_scope"] == 110
    assert dash1["generation"]["direct"] == 50
    assert dash1["generation"]["healed"] == 10

    m1 = {m["code"]: m for m in dash1["metrics"]}
    assert m1["first_pass"]["numerator"] == 60
    assert m1["first_pass"]["denominator"] == 110
    assert m1["first_pass"]["value"] == 54.55
    assert m1["first_pass"]["status"] == "confirmed"
    # No case entered R2 yet -> must be not_entered with value None (never 0%!)
    assert m1["second_pass"]["status"] == "not_entered"
    assert m1["second_pass"]["value"] is None
    assert m1["second_pass"]["numerator"] is None

    # Phase 2A: User supplements 20 cases (tc-061..tc-080), 15 pass (tc-061..tc-075), 5 fail (tc-076..tc-080)
    r2a_facts = []
    for idx in range(61, 81):
        cid = f"tc-{idx:03d}"
        r2a_facts.append(
            {
                "kind": "problem",
                "object_id": f"prob-{cid}",
                "version": 2,
                "occurred_at": "2026-12-01T09:00:00Z",
                "batch_id": "b1",
                "workitem_id": "wi-110",
                "product_id": "prod-trade",
                "module": "结算",
                "data": {
                    "case_ids": [cid],
                    "round": 1,
                    "required": True,
                    "answer_ref": f"cmt-{cid}",
                    "validated": True,
                    "validated_at": "2026-12-01T09:05:00Z",
                },
            }
        )
        r2a_facts.append(
            {
                "kind": "release",
                "object_id": f"rel-r2-{cid}",
                "version": 1,
                "occurred_at": "2026-12-01T09:10:00Z",
                "batch_id": "b1",
                "workitem_id": "wi-110",
                "product_id": "prod-trade",
                "module": "结算",
                "data": {
                    "case_id": cid,
                    "problem_ids": [f"prob-{cid}"],
                    "confirmed": True,
                    "input_version": "v2",
                    "release_id": f"rel-r2-{cid}",
                },
            }
        )
        passed = idx <= 75
        r2a_facts.append(
            {
                "kind": "attempt",
                "object_id": f"att-r2-{cid}",
                "version": 1,
                "occurred_at": "2026-12-01T09:20:00Z",
                "batch_id": "b1",
                "workitem_id": "wi-110",
                "product_id": "prod-trade",
                "module": "结算",
                "agent": "e2e-bot",
                "data": {
                    "test_id": f"auto-{cid}",
                    "attempt_no": 1,
                    "result": "PASSED" if passed else "FAILED",
                    "links": [
                        {
                            "case_id": cid,
                            "passed_checks": ["cp1"] if passed else [],
                            "release_id": f"rel-r2-{cid}",
                            "input_version": "v2",
                        }
                    ],
                },
            }
        )

    r2a_ing = client.post("/api/v1/ingest/evaluations", json={"project_id": pid, "facts": r2a_facts})
    assert r2a_ing.status_code == 200
    snap2a = r2a_ing.json()["snapshot_id"]
    dash2a = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid, "snapshot_id": snap2a}).json()
    m2a = {m["code"]: m for m in dash2a["metrics"]}
    # First pass must NEVER be backfilled by R2!
    assert m2a["first_pass"]["numerator"] == 60
    assert m2a["first_pass"]["value"] == 54.55
    # Second pass provisional 75/110 = 68.18% with 30 pending!
    assert m2a["second_pass"]["numerator"] == 75
    assert m2a["second_pass"]["denominator"] == 110
    assert m2a["second_pass"]["value"] == 68.18
    assert m2a["second_pass"]["status"] == "provisional"
    assert m2a["second_pass"]["pending"] == 30

    # Phase 2B: Remaining 30 cases (tc-081..tc-110) supplemented, 15 pass (tc-081..tc-095), 15 fail
    r2b_facts = []
    for idx in range(81, 111):
        cid = f"tc-{idx:03d}"
        r2b_facts.extend(
            [
                {
                    "kind": "problem",
                    "object_id": f"prob-{cid}",
                    "version": 2,
                    "occurred_at": "2026-12-01T10:00:00Z",
                    "batch_id": "b1",
                    "workitem_id": "wi-110",
                    "product_id": "prod-trade",
                    "module": "结算",
                    "data": {
                        "case_ids": [cid],
                        "round": 1,
                        "required": True,
                        "validated": True,
                    },
                },
                {
                    "kind": "release",
                    "object_id": f"rel-r2-{cid}",
                    "version": 1,
                    "occurred_at": "2026-12-01T10:10:00Z",
                    "batch_id": "b1",
                    "workitem_id": "wi-110",
                    "product_id": "prod-trade",
                    "module": "结算",
                    "data": {
                        "case_id": cid,
                        "problem_ids": [f"prob-{cid}"],
                        "confirmed": True,
                        "input_version": "v2",
                        "release_id": f"rel-r2-{cid}",
                    },
                },
                {
                    "kind": "attempt",
                    "object_id": f"att-r2-{cid}",
                    "version": 1,
                    "occurred_at": "2026-12-01T10:20:00Z",
                    "batch_id": "b1",
                    "workitem_id": "wi-110",
                    "product_id": "prod-trade",
                    "module": "结算",
                    "agent": "e2e-bot",
                    "data": {
                        "test_id": f"auto-{cid}",
                        "attempt_no": 1,
                        "result": "PASSED" if idx <= 95 else "FAILED",
                        "links": [
                            {
                                "case_id": cid,
                                "passed_checks": ["cp1"] if idx <= 95 else [],
                                "release_id": f"rel-r2-{cid}",
                                "input_version": "v2",
                            }
                        ],
                    },
                },
            ]
        )

    r2b_ing = client.post("/api/v1/ingest/evaluations", json={"project_id": pid, "facts": r2b_facts})
    assert r2b_ing.status_code == 200
    snap2b = r2b_ing.json()["snapshot_id"]

    dash2b = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid, "snapshot_id": snap2b}).json()
    m2b = {m["code"]: m for m in dash2b["metrics"]}
    assert m2b["second_pass"]["numerator"] == 90
    assert m2b["second_pass"]["denominator"] == 110
    assert m2b["second_pass"]["value"] == 81.82
    assert m2b["second_pass"]["status"] == "confirmed"

    # Drill down numerator (90: 60 R1 carried + 30 R2 passed) and complement (20)
    num_res = client.get(
        "/api/v1/evaluations/metrics/second_pass/members",
        params={"project_id": pid, "snapshot_id": snap2b, "filter_id": "all", "bucket": "numerator", "page_size": 200},
    ).json()
    assert num_res["total"] == 90
    r1_carried = [i for i in num_res["items"] if i["group"] == "沿用首轮有效通过"]
    r2_passed = [i for i in num_res["items"] if i["group"] == "二轮有效通过"]
    assert len(r1_carried) == 60
    assert len(r2_passed) == 30

    comp_res = client.get(
        "/api/v1/evaluations/metrics/second_pass/members",
        params={"project_id": pid, "snapshot_id": snap2b, "filter_id": "all", "bucket": "complement", "page_size": 200},
    ).json()
    assert comp_res["total"] == 20

    # Earlier snapshot snap1 MUST remain completely immutable!
    dash1_recheck = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid, "snapshot_id": snap1}).json()
    m1_recheck = {m["code"]: m for m in dash1_recheck["metrics"]}
    assert m1_recheck["second_pass"]["status"] == "not_entered"
    assert m1_recheck["first_pass"]["numerator"] == 60


def test_scenarios_3_4_5_rounds_shared_problems_and_valid_pass_rules(client: TestClient):
    """
    Mandatory Scenarios 3, 4, 5:
    - Case C1: passes R1, enters R2 and FAILS R2, then passes R3 -> R1=pass, R2=FAIL (no R1 carry, no R3 backfill!).
    - Case A & B: share data problem P_data; B also needs P_know. User answers P_data -> A released to R2 & passes,
      B stays in R1 waiting for P_know even if duplicate release click happens!
    - Case M1: 1-to-many tests (needs t1+t2); only t1 passes -> NOT valid pass.
    - Case S1 & S2: share 1 test (shared-t); S1 cp passes, S2 cp missing -> S1 passes, S2 fails!
    - Case W1: self-heal PASSED but weakened=True (deleted assertion) -> NOT valid pass (待核验)!
    """
    pid = _create_isolated_project(client, "eval-rules-edge", "轮次与有效通过规则项目")
    facts = [
        {
            "kind": "scope",
            "object_id": "sc-edge",
            "version": 1,
            "occurred_at": "2026-12-02T01:00:00Z",
            "batch_id": "b-edge",
            "data": {"complete": True, "case_ids": ["C1", "A", "B", "M1", "S1", "S2", "W1"]},
        },
        # C1: R1 pass -> R2 fail -> R3 pass
        {
            "kind": "case",
            "object_id": "C1",
            "version": 1,
            "occurred_at": "2026-12-02T01:00:00Z",
            "batch_id": "b-edge",
            "data": {"scope": "IN_SCOPE", "required_tests": [{"test_id": "t-c1", "checkpoints": ["cp"]}], "input_version": "v1"},
        },
        {
            "kind": "attempt",
            "object_id": "att-c1-r1",
            "version": 1,
            "occurred_at": "2026-12-02T01:10:00Z",
            "batch_id": "b-edge",
            "data": {"test_id": "t-c1", "result": "PASSED", "links": [{"case_id": "C1", "passed_checks": ["cp"], "input_version": "v1"}]},
        },
        {
            "kind": "release",
            "object_id": "rel-c1-r2",
            "version": 1,
            "occurred_at": "2026-12-02T02:00:00Z",
            "batch_id": "b-edge",
            "data": {"case_id": "C1", "confirmed": True, "input_version": "v2", "release_id": "rel-c1-r2"},
        },
        {
            "kind": "attempt",
            "object_id": "att-c1-r2",
            "version": 1,
            "occurred_at": "2026-12-02T02:10:00Z",
            "batch_id": "b-edge",
            "data": {"test_id": "t-c1", "result": "FAILED", "links": [{"case_id": "C1", "passed_checks": [], "release_id": "rel-c1-r2"}]},
        },
        {
            "kind": "release",
            "object_id": "rel-c1-r3",
            "version": 1,
            "occurred_at": "2026-12-02T03:00:00Z",
            "batch_id": "b-edge",
            "data": {"case_id": "C1", "confirmed": True, "input_version": "v3", "release_id": "rel-c1-r3"},
        },
        {
            "kind": "attempt",
            "object_id": "att-c1-r3",
            "version": 1,
            "occurred_at": "2026-12-02T03:10:00Z",
            "batch_id": "b-edge",
            "data": {"test_id": "t-c1", "result": "PASSED", "links": [{"case_id": "C1", "passed_checks": ["cp"], "release_id": "rel-c1-r3"}]},
        },
        # A & B shared data problem, B also missing knowledge
        {
            "kind": "case",
            "object_id": "A",
            "version": 1,
            "occurred_at": "2026-12-02T01:00:00Z",
            "batch_id": "b-edge",
            "data": {"scope": "IN_SCOPE", "required_tests": [{"test_id": "t-a", "checkpoints": ["cp"]}], "input_version": "v1"},
        },
        {
            "kind": "case",
            "object_id": "B",
            "version": 1,
            "occurred_at": "2026-12-02T01:00:00Z",
            "batch_id": "b-edge",
            "data": {"scope": "IN_SCOPE", "required_tests": [{"test_id": "t-b", "checkpoints": ["cp"]}], "input_version": "v1"},
        },
        {
            "kind": "problem",
            "object_id": "P_data",
            "version": 1,
            "occurred_at": "2026-12-02T01:20:00Z",
            "batch_id": "b-edge",
            "data": {"case_ids": ["A", "B"], "round": 1, "required": True, "validated": True},
        },
        {
            "kind": "problem",
            "object_id": "P_know",
            "version": 1,
            "occurred_at": "2026-12-02T01:25:00Z",
            "batch_id": "b-edge",
            "data": {"case_ids": ["B"], "round": 1, "required": True, "validated": False},
        },
        # Duplicate release for A (same release_id) -> must only advance once (to R2, not R3!)
        {
            "kind": "release",
            "object_id": "rel-a-1",
            "version": 1,
            "occurred_at": "2026-12-02T02:00:00Z",
            "batch_id": "b-edge",
            "data": {"case_id": "A", "problem_ids": ["P_data"], "confirmed": True, "input_version": "v2", "release_id": "dup-rel-a"},
        },
        {
            "kind": "release",
            "object_id": "rel-a-2",
            "version": 1,
            "occurred_at": "2026-12-02T02:01:00Z",
            "batch_id": "b-edge",
            "data": {"case_id": "A", "problem_ids": ["P_data"], "confirmed": True, "input_version": "v2", "release_id": "dup-rel-a"},
        },
        # Unvalidated release attempt for B -> must NOT advance B to R2!
        {
            "kind": "release",
            "object_id": "rel-b-invalid",
            "version": 1,
            "occurred_at": "2026-12-02T02:05:00Z",
            "batch_id": "b-edge",
            "data": {"case_id": "B", "problem_ids": ["P_data"], "confirmed": True, "input_version": "v2", "release_id": "rel-b-invalid"},
        },
        {
            "kind": "attempt",
            "object_id": "att-a-r2",
            "version": 1,
            "occurred_at": "2026-12-02T02:15:00Z",
            "batch_id": "b-edge",
            "data": {"test_id": "t-a", "result": "PASSED", "links": [{"case_id": "A", "passed_checks": ["cp"], "release_id": "dup-rel-a"}]},
        },
        # M1: 1-to-many tests (t1 passes, t2 missing)
        {
            "kind": "case",
            "object_id": "M1",
            "version": 1,
            "occurred_at": "2026-12-02T01:00:00Z",
            "batch_id": "b-edge",
            "data": {
                "scope": "IN_SCOPE",
                "required_tests": [
                    {"test_id": "t-m1-a", "checkpoints": ["cp1"]},
                    {"test_id": "t-m1-b", "checkpoints": ["cp2"]},
                ],
            },
        },
        {
            "kind": "attempt",
            "object_id": "att-m1-a",
            "version": 1,
            "occurred_at": "2026-12-02T01:10:00Z",
            "batch_id": "b-edge",
            "data": {"test_id": "t-m1-a", "result": "PASSED", "links": [{"case_id": "M1", "passed_checks": ["cp1"]}]},
        },
        # S1 & S2: shared test with per-case assertions
        {
            "kind": "case",
            "object_id": "S1",
            "version": 1,
            "occurred_at": "2026-12-02T01:00:00Z",
            "batch_id": "b-edge",
            "data": {"scope": "IN_SCOPE", "required_tests": [{"test_id": "t-shared", "checkpoints": ["cp-s1"]}]},
        },
        {
            "kind": "case",
            "object_id": "S2",
            "version": 1,
            "occurred_at": "2026-12-02T01:00:00Z",
            "batch_id": "b-edge",
            "data": {"scope": "IN_SCOPE", "required_tests": [{"test_id": "t-shared", "checkpoints": ["cp-s2"]}]},
        },
        {
            "kind": "attempt",
            "object_id": "att-shared",
            "version": 1,
            "occurred_at": "2026-12-02T01:15:00Z",
            "batch_id": "b-edge",
            "data": {
                "test_id": "t-shared",
                "result": "PASSED",
                "links": [
                    {"case_id": "S1", "passed_checks": ["cp-s1"]},
                    {"case_id": "S2", "passed_checks": []},
                ],
            },
        },
        # W1: self-heal weakened assertion -> must NOT pass!
        {
            "kind": "case",
            "object_id": "W1",
            "version": 1,
            "occurred_at": "2026-12-02T01:00:00Z",
            "batch_id": "b-edge",
            "data": {"scope": "IN_SCOPE", "required_tests": [{"test_id": "t-w1", "checkpoints": ["cp"]}]},
        },
        {
            "kind": "attempt",
            "object_id": "att-w1",
            "version": 1,
            "occurred_at": "2026-12-02T01:15:00Z",
            "batch_id": "b-edge",
            "data": {
                "test_id": "t-w1",
                "result": "PASSED",
                "healed": True,
                "weakened": True,
                "links": [{"case_id": "W1", "passed_checks": ["cp"]}],
            },
        },
    ]

    ing = client.post("/api/v1/ingest/evaluations", json={"project_id": pid, "facts": facts})
    assert ing.status_code == 200, ing.text
    snap = ing.json()["snapshot_id"]

    # Check individual case summaries
    c1_det = client.get(f"/api/v1/evaluations/objects/case/C1", params={"project_id": pid, "snapshot_id": snap}).json()
    assert c1_det["case_summary"]["round"] == 3
    assert c1_det["case_summary"]["first_pass"] is True
    assert c1_det["case_summary"]["second_pass"] is False  # R2 failed; R3 does NOT backfill!

    a_det = client.get(f"/api/v1/evaluations/objects/case/A", params={"project_id": pid, "snapshot_id": snap}).json()
    assert a_det["case_summary"]["round"] == 2  # Deduped duplicate release_id
    assert a_det["case_summary"]["second_pass"] is True

    b_det = client.get(f"/api/v1/evaluations/objects/case/B", params={"project_id": pid, "snapshot_id": snap}).json()
    assert b_det["case_summary"]["round"] == 1  # Did NOT advance because P_know unvalidated!

    dash = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid, "snapshot_id": snap}).json()
    m = {x["code"]: x for x in dash["metrics"]}
    # First pass: C1 + S1 = 2/7
    assert m["first_pass"]["numerator"] == 2
    assert m["first_pass"]["denominator"] == 7
    # Second pass: A (R2 pass) + S1 (R1 carried) = 2/7 (C1 dropped because R2 failed; M1, S2, W1, B all failed/pending)
    assert m["second_pass"]["numerator"] == 2
    assert m["second_pass"]["denominator"] == 7


def test_scenarios_6_7_8_9_conversion_accuracy_badcase_cost_defects_and_annotations(client: TestClient):
    """
    Mandatory Scenarios 6, 7, 8, 9:
    - Conversion union (merged master + exempt overlap counted once; non-master branch excluded).
    - Sampled case accuracy & coverage; unreviewed never treated as correct.
    - Badcase: 9 failed attempts (3 ENV + 6 DATA) + 7 missing diagnosis -> failures=9, missing_diagnosis=7 (NOT 16!).
    - Cost: shared model request counted once, missing cost is None/unknown (not 0), evaluator separated from business.
    - Defect closed AFTER cutoff included in earlier snapshot, excluded in later snapshot.
    - Human annotation: false_positive revokes pass in new snapshot, old snapshot immutable, 409 on stale revision,
      and subsequent re-evaluation NEVER overwrites human annotation!
    """
    pid = _create_isolated_project(client, "eval-biz-full", "全量业务指标验收项目")

    facts = [
        # Scope + 3 cases
        {"kind": "scope", "object_id": "sc-1", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "batch_id": "b1", "data": {"complete": True, "case_ids": ["K1", "K2", "K3"]}},
        {"kind": "case", "object_id": "K1", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "batch_id": "b1", "data": {"scope": "IN_SCOPE", "exemption_approved": True, "required_tests": [{"test_id": "D1", "checkpoints": ["c1"]}]}},
        {"kind": "case", "object_id": "K2", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "batch_id": "b1", "data": {"scope": "IN_SCOPE", "merged": True, "branch": "main", "delivery_confirmed": True}},  # main != master!
        {"kind": "case", "object_id": "K3", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "batch_id": "b1", "data": {"scope": "IN_SCOPE"}},
        # K1 passes R1 via att-k1 (will later be marked false_positive by human!)
        {"kind": "attempt", "object_id": "att-k1", "version": 1, "occurred_at": "2026-12-03T01:10:00Z", "batch_id": "b1", "data": {"test_id": "D1", "result": "PASSED", "links": [{"case_id": "K1", "passed_checks": ["c1"]}]}},
        # 2 master deliveries: D1 (reviewed correct), D2 (unreviewed) -> sampled 1/1 = 100%, coverage 1/2 = 50%
        {"kind": "delivery", "object_id": "D1", "version": 1, "occurred_at": "2026-12-03T02:00:00Z", "batch_id": "b1", "data": {"test_id": "D1", "case_ids": ["K1"], "branch": "master", "merged": True, "delivery_confirmed": True, "correct": True}},
        {"kind": "delivery", "object_id": "D2", "version": 1, "occurred_at": "2026-12-03T02:00:00Z", "batch_id": "b1", "data": {"test_id": "D2", "case_ids": [], "branch": "master", "merged": True, "delivery_confirmed": True}},
        # Product ledger & Core requirement
        {"kind": "ledger", "object_id": "ldg-prod", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "data": {"entity": "product", "complete": True}},
        {"kind": "product", "object_id": "P1", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "title": "交易中心", "data": {"eligible": True, "connected": True}},
        {"kind": "product", "object_id": "P2", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "title": "履约中心", "data": {"eligible": True, "connected": False}},
        {"kind": "ledger", "object_id": "ldg-req", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "data": {"entity": "requirement", "complete": True}},
        {"kind": "requirement", "object_id": "REQ-1", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "title": "核心需求1", "data": {"core": True, "attempt_ids": ["att-req-bizfail"]}},
        {"kind": "requirement", "object_id": "REQ-2", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "title": "核心需求2", "data": {"core": True, "attempt_ids": ["att-req-blocked"]}},
        {"kind": "attempt", "object_id": "att-req-bizfail", "version": 1, "occurred_at": "2026-12-03T01:20:00Z", "data": {"test_id": "tr1", "result": "FAILED", "reached_checkpoint": True, "business_failure": True}},
        {"kind": "attempt", "object_id": "att-req-blocked", "version": 1, "occurred_at": "2026-12-03T01:20:00Z", "data": {"test_id": "tr2", "result": "BLOCKED", "reached_checkpoint": False}},
        # Alerts (2 duplicates with same alert_id -> 1 deduped TRUE, plus 1 PENDING -> 1/2 = 50%)
        {"kind": "alert", "object_id": "al-1a", "version": 1, "occurred_at": "2026-12-03T02:00:00Z", "data": {"alert_id": "AL-DUP", "channel": "UI", "verdict": "TRUE"}},
        {"kind": "alert", "object_id": "al-1b", "version": 1, "occurred_at": "2026-12-03T02:05:00Z", "data": {"alert_id": "AL-DUP", "channel": "UI", "verdict": "TRUE"}},
        {"kind": "alert", "object_id": "al-2", "version": 1, "occurred_at": "2026-12-03T02:10:00Z", "data": {"alert_id": "AL-2", "channel": "API", "verdict": "PENDING"}},
        # Defects: BUG-1 AUTO open, BUG-2 MANUAL recallable=True closed on 2026-12-05 (OPEN on Dec 03, CLOSED on Dec 06!)
        {"kind": "ledger", "object_id": "ldg-def", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "data": {"entity": "defect", "complete": True}},
        {"kind": "defect", "object_id": "BUG-1", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "data": {"defect_id": "BUG-1", "type": "bug", "state": "OPEN", "found_by": "AUTO"}},
        {"kind": "defect", "object_id": "BUG-2", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "data": {"defect_id": "BUG-2", "type": "bug", "state": "CLOSED", "closed_at": "2026-12-05T10:00:00Z", "found_by": "MANUAL", "recallable": True}},
        {"kind": "defect", "object_id": "BUG-3", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "data": {"defect_id": "BUG-3", "type": "bug", "state": "OPEN", "found_by": "UNKNOWN"}},
        # Calls: shared provider+request_id reported twice -> counted once; 1 call missing cost -> unknown_cost=1; 1 evaluator call separated
        {"kind": "call", "object_id": "call-1a", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "duration_ms": 1200, "data": {"role": "business", "type": "model", "provider": "openai", "request_id": "req-shared-1", "model": "gpt-4o", "input_tokens": 1000, "output_tokens": 500, "cost": 2.5, "cost_source": "bill", "outcome": "SUCCESS"}},
        {"kind": "call", "object_id": "call-1b", "version": 1, "occurred_at": "2026-12-03T01:00:00Z", "duration_ms": 1200, "data": {"role": "business", "type": "model", "provider": "openai", "request_id": "req-shared-1", "model": "gpt-4o", "input_tokens": 1000, "output_tokens": 500, "cost": 2.5, "cost_source": "bill", "outcome": "SUCCESS"}},
        {"kind": "call", "object_id": "call-eval-1", "version": 1, "occurred_at": "2026-12-03T01:30:00Z", "duration_ms": 800, "data": {"role": "evaluator", "type": "model", "provider": "openai", "request_id": "req-eval-1", "model": "gpt-4o-mini", "input_tokens": 300, "output_tokens": 100, "cost": None, "outcome": "SUCCESS"}},
    ]

    # Add 8 more failed attempts (total 9 FAILED attempts including att-req-bizfail): 3 ENV + 6 DATA, 7 missing_diagnosis
    for i in range(1, 9):
        facts.append(
            {
                "kind": "attempt",
                "object_id": f"att-fail-{i}",
                "version": 1,
                "occurred_at": "2026-12-03T01:30:00Z",
                "data": {"test_id": f"tf-{i}", "result": "FAILED"},
            }
        )
    for i in range(1, 10):
        facts.append(
            {
                "kind": "badcase",
                "object_id": f"bc-{i}",
                "version": 1,
                "occurred_at": "2026-12-03T01:35:00Z",
                "data": {
                    "case_id": f"bc-case-{i}",
                    "round": 1,
                    "cause": "ENV" if i <= 3 else "DATA",
                    "missing_diagnosis": i <= 7,
                    "attempt_id": "att-req-bizfail" if i == 9 else f"att-fail-{i}",
                    "state": "OPEN",
                },
            }
        )

    # Snapshot at cutoff Dec 04 (BUG-2 is STILL OPEN!)
    ing1 = client.post(
        "/api/v1/ingest/evaluations",
        json={"project_id": pid, "facts": facts, "cutoff": "2026-12-04T00:00:00Z"},
    )
    assert ing1.status_code == 200, ing1.text
    snap_dec04 = ing1.json()["snapshot_id"]

    # Idempotent re-ingest must skip all duplicates!
    ing_dup = client.post(
        "/api/v1/ingest/evaluations",
        json={"project_id": pid, "facts": facts, "recompute": False},
    )
    assert ing_dup.status_code == 200
    assert ing_dup.json()["skipped_duplicate"] == len(facts)
    assert ing_dup.json()["inserted"] == 0

    dash = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid, "snapshot_id": snap_dec04}).json()
    m = {x["code"]: x for x in dash["metrics"]}

    # Conversion: K1 is BOTH master-merged AND exempt -> counted ONCE = 1/3 (K2 on 'main' excluded!)
    assert m["conversion"]["numerator"] == 1
    assert m["conversion"]["denominator"] == 3
    assert dash["generation"]["merged"] == 1
    assert dash["generation"]["exempt"] == 1
    assert dash["generation"]["overlap"] == 1

    # Sampled case accuracy: 1/1 = 100% (provisional), coverage 1/2 = 50%
    assert m["case_accuracy"]["numerator"] == 1
    assert m["case_accuracy"]["denominator"] == 1
    assert m["case_accuracy"]["status"] == "provisional"
    assert m["review_coverage"]["numerator"] == 1
    assert m["review_coverage"]["denominator"] == 2
    assert m["review_coverage"]["value"] == 50.0

    # Product coverage 1/2, Core requirement online 1/2 (business_failure counts, BLOCKED does not!)
    assert m["product_coverage"]["value"] == 50.0
    assert m["core_requirement_online"]["value"] == 50.0

    # Alert precision: deduped to 2 alerts -> 1 TRUE, 1 PENDING -> 50% provisional
    assert m["alert_precision"]["numerator"] == 1
    assert m["alert_precision"]["denominator"] == 2
    assert m["alert_precision"]["pending"] == 1

    # Defects at Dec 04 cutoff: BUG-1 (AUTO) + BUG-2 (MANUAL open on Dec 04) + BUG-3 (UNKNOWN) = 3
    assert m["bug_recall"]["numerator"] == 1
    assert m["bug_recall"]["denominator"] == 3
    # Manual recallable: strictly ONLY BUG-2 (UNKNOWN excluded!) = 1/1 = 100%
    assert m["manual_bug_recallable"]["numerator"] == 1
    assert m["manual_bug_recallable"]["denominator"] == 1

    # Badcase: 9 execution failures (NOT 16!), 7 missing_diagnosis, 3 ENV + 6 DATA
    assert dash["badcase"]["failures"] == 9
    assert dash["badcase"]["missing_diagnosis"] == 7
    assert dash["badcase"]["causes"]["ENV"] == 3
    assert dash["badcase"]["causes"]["DATA"] == 6

    # Usage: business deduped to 1 call ($2.50, unit_cost = 2.50 / 1 merged = 2.50); evaluator cost is None (not 0!)
    assert dash["usage"]["business"]["model_calls"] == 1
    assert dash["usage"]["business"]["cost"] == 2.5
    assert dash["usage"]["business"]["unit_cost"] == 2.5
    assert dash["usage"]["evaluator"]["model_calls"] == 1
    assert dash["usage"]["evaluator"]["cost"] is None
    assert dash["usage"]["evaluator"]["unknown_cost"] == 1

    # Snapshot at cutoff Dec 06 -> BUG-2 is now CLOSED -> bug_recall denominator drops to 2 (BUG-1 + BUG-3)!
    ing2 = client.post(
        "/api/v1/ingest/evaluations",
        json={"project_id": pid, "facts": [], "recompute": True, "cutoff": "2026-12-06T00:00:00Z"},
    )
    snap_dec06 = ing2.json()["snapshot_id"]
    dash_dec06 = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid, "snapshot_id": snap_dec06}).json()
    m_dec06 = {x["code"]: x for x in dash_dec06["metrics"]}
    assert m_dec06["bug_recall"]["denominator"] == 2
    assert m_dec06["bug_recall"]["numerator"] == 1

    # Human annotation: mark att-k1 as false_positive -> revokes K1 first_pass in NEW snapshot, keeps old snapshot intact!
    ann_resp = client.post(
        "/api/v1/evaluations/annotations",
        params={"project_id": pid},
        json={
            "kind": "attempt",
            "object_id": "att-k1",
            "version": 1,
            "field": "false_positive",
            "value": True,
            "operator": "qa-lead",
            "reason": "断言只检查了页面标题，未校验金额",
            "expected_revision": 0,
        },
    )
    assert ann_resp.status_code == 200, ann_resp.text
    new_snap_id = ann_resp.json()["job"]["snapshot_id"]
    assert new_snap_id and new_snap_id != snap_dec06

    # Stale expected_revision=0 must return 409 Conflict!
    conflict_resp = client.post(
        "/api/v1/evaluations/annotations",
        params={"project_id": pid},
        json={
            "kind": "attempt",
            "object_id": "att-k1",
            "version": 1,
            "field": "false_positive",
            "value": False,
            "operator": "qa-other",
            "reason": "stale",
            "expected_revision": 0,
        },
    )
    assert conflict_resp.status_code == 409

    # New snapshot reflects revoked pass (first_pass: 0/3); old snapshot snap_dec04 STILL has 1/3!
    dash_after = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid, "snapshot_id": new_snap_id}).json()
    assert {x["code"]: x for x in dash_after["metrics"]}["first_pass"]["numerator"] == 0
    dash_old = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid, "snapshot_id": snap_dec04}).json()
    assert {x["code"]: x for x in dash_old["metrics"]}["first_pass"]["numerator"] == 1

    # Re-evaluating (recompute job) MUST preserve human false_positive override!
    recomp = client.post("/api/v1/evaluations/jobs", params={"project_id": pid}, json={"mode": "recompute"})
    assert recomp.status_code == 200
    snap_re = recomp.json()["snapshot_id"]
    dash_re = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid, "snapshot_id": snap_re}).json()
    assert {x["code"]: x for x in dash_re["metrics"]}["first_pass"]["numerator"] == 0


def test_scenario_10_autowonder_readonly_connector_and_feishu_hook(client: TestClient):
    """
    Mandatory Scenario 10 + AutoWonder verification + Feishu hook:
    - Uses a realistic AutoWonder read-only client implementing all 9 tools.
    - Collects BOTH succeeded AND failed/canceled/waiting workitems (never filters to succeeded only).
    - Collector outage fails ONLY the evaluation job and preserves last published snapshot.
    - Feishu connector gracefully reports unconfigured without breaking evaluation.
    """
    pid = _create_isolated_project(client, "eval-aw-conn", "AutoWonder采集验证项目")

    class FakeAutoWonderClient:
        def __init__(self, fail_workitem: str | None = None):
            self.fail_workitem = fail_workitem
            self.calls: list[str] = []

        def list_workitems(self, **kwargs):
            self.calls.append("list_workitems")
            return {
                "items": [
                    {"workitem_id": "aw-wi-ok", "state": "COMPLETED"},
                    {"workitem_id": "aw-wi-canceled", "state": "CANCELED"},
                ],
                "next_cursor": "",
            }

        def get_workitem(self, workitem_id: str):
            self.calls.append(f"get_workitem:{workitem_id}")
            if self.fail_workitem == workitem_id:
                raise RuntimeError("AutoWonder 服务超时 503")
            return {
                "workitem_id": workitem_id,
                "workspace_id": "ws-e2e",
                "batch_id": f"batch-{workitem_id}",
                "product_id": "prod-mall",
                "module": "交易",
                "scene": "case2autocase",
                "state": "CANCELED" if "canceled" in workitem_id else "COMPLETED",
                "url": f"https://autowonder.internal/workitems/{workitem_id}",
                "started_at": "2026-12-10T08:00:00Z",
                "finished_at": "2026-12-10T08:15:00Z",
            }

        def get_delivery_recovery(self, workitem_id: str):
            self.calls.append(f"get_delivery_recovery:{workitem_id}")
            return {"dispatches": [{"dispatch_id": f"disp-{workitem_id}", "state": "DONE", "started_at": "2026-12-10T08:01:00Z", "finished_at": "2026-12-10T08:14:00Z"}]}

        def list_workitem_documents(self, workitem_id: str):
            self.calls.append(f"list_workitem_documents:{workitem_id}")
            if "canceled" in workitem_id:
                return [
                    {
                        "id": "doc-sc-can",
                        "type": "scope_snapshot",
                        "content": {"complete": True, "cases": [{"id": "CAN-1", "title": "已取消工单用例", "scope": "IN_SCOPE"}]},
                    }
                ]
            return [
                {
                    "id": "doc-sc-ok",
                    "type": "scope_snapshot",
                    "content": {
                        "complete": True,
                        "cases": [
                            {
                                "id": "OK-1",
                                "title": "正常下单自动化用例",
                                "scope": "IN_SCOPE",
                                "required_tests": [{"test_id": "auto-ok-1", "checkpoints": ["order_created"]}],
                            }
                        ],
                    },
                },
                {
                    "id": "doc-att-ok",
                    "type": "execution_report",
                    "content": {
                        "attempts": [
                            {
                                "id": "att-ok-1",
                                "test_id": "auto-ok-1",
                                "result": "PASSED",
                                "links": [{"case_id": "OK-1", "passed_checks": ["order_created"]}],
                            }
                        ]
                    },
                },
            ]

        def list_workitem_comments(self, workitem_id: str):
            self.calls.append(f"list_workitem_comments:{workitem_id}")
            return []

        def get_dispatch_activities(self, dispatch_id: str):
            self.calls.append(f"get_dispatch_activities:{dispatch_id}")
            return []

        def get_dispatch_runtime_trace(self, dispatch_id: str):
            self.calls.append(f"get_dispatch_runtime_trace:{dispatch_id}")
            return {"turns": [{"turn_id": "t1"}]}

        def get_dispatch_turn(self, dispatch_id: str, turn_id: str):
            self.calls.append(f"get_dispatch_turn:{dispatch_id}:{turn_id}")
            return {
                "request_id": f"req-{dispatch_id}-t1",
                "provider": "volcengine",
                "model": "doubao-seed-2-1-turbo",
                "input_tokens": 2000,
                "output_tokens": 600,
                "cost": 0.05,
                "cost_source": "bill",
                "duration_ms": 1800,
                "outcome": "SUCCESS",
                "observation_ids": ["obs-1"],
            }

        def get_dispatch_observation(self, dispatch_id: str, observation_id: str):
            self.calls.append(f"get_dispatch_observation:{dispatch_id}:{observation_id}")
            return {"tool_call_id": f"tc-{dispatch_id}-1", "tool": "playwright_run", "duration_ms": 950, "outcome": "SUCCESS"}

    fake_aw = FakeAutoWonderClient()
    unconfigured_fs = FeishuProjectConnector(base_url="", space_key="")
    assert not unconfigured_fs.configured

    with SessionLocal() as db:
        scan_job = create_eval_job(db, project_id=pid, mode="scan", workspace_id="ws-e2e")
        done_job = execute_job(db, scan_job.id, autowonder_client=fake_aw, feishu_connector=unconfigured_fs)
        assert done_job.status == "succeeded"
        assert done_job.output_json["discovered_workitems"] == 2
        snap_ok = done_job.snapshot_id

        # Now simulate AutoWonder outage on a collect job -> job fails, previous snapshot stays intact!
        outage_job = create_eval_job(db, project_id=pid, mode="collect", workitem_id="aw-wi-ok")
        failed_job = execute_job(
            db,
            outage_job.id,
            autowonder_client=FakeAutoWonderClient(fail_workitem="aw-wi-ok"),
            feishu_connector=unconfigured_fs,
        )
        assert failed_job.status == "failed"
        assert "503" in failed_job.error

    # Verify BOTH succeeded AND canceled workitem cases are in scope (1/2 = 50% first_pass)
    dash = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid}).json()
    assert dash["snapshot_id"] == snap_ok
    assert dash["generation"]["in_scope"] == 2
    m = {x["code"]: x for x in dash["metrics"]}
    assert m["first_pass"]["numerator"] == 1
    assert m["first_pass"]["denominator"] == 2
    assert m["first_pass"]["value"] == 50.0
    # Feishu unconfigured -> bug_recall gracefully unverified with reserved-hook hint
    assert m["bug_recall"]["status"] == "unverified"
    assert "飞书" in m["bug_recall"]["reason"]
    # Dashboard warns about recent failed job while preserving last good snapshot
    assert any("503" in w for w in dash["warnings"])


def test_security_sanitization_and_definitions_config(client: TestClient):
    """Reject signed URL secrets, raw conversation dumps, and unknown metric codes."""
    pid = _create_isolated_project(client, "eval-sec", "安全与配置校验项目")

    # Reject secret query param in evidence URL
    bad_ev = client.post(
        "/api/v1/ingest/evaluations",
        json={
            "project_id": pid,
            "facts": [
                {
                    "kind": "case",
                    "object_id": "c-bad",
                    "version": 1,
                    "occurred_at": "2026-12-01T00:00:00Z",
                    "evidence": ["https://example.com/report?token=secret123"],
                    "data": {"scope": "IN_SCOPE"},
                }
            ],
        },
    )
    assert bad_ev.status_code == 422

    # Reject raw_conversation dump in data
    bad_raw = client.post(
        "/api/v1/ingest/evaluations",
        json={
            "project_id": pid,
            "facts": [
                {
                    "kind": "case",
                    "object_id": "c-bad2",
                    "version": 1,
                    "occurred_at": "2026-12-01T00:00:00Z",
                    "data": {"raw_conversation": "secret chat"},
                }
            ],
        },
    )
    assert bad_raw.status_code == 422

    # Definitions GET & PUT (code read-only)
    defs = client.get("/api/v1/evaluations/definitions", params={"project_id": pid}).json()["items"]
    assert len(defs) == 12
    defs[0]["name"] = "首轮一次通过率"
    upd = client.put("/api/v1/evaluations/definitions", params={"project_id": pid}, json={"items": [defs[0]]})
    assert upd.status_code == 200
    assert upd.json()["items"][0]["name"] == "首轮一次通过率"

    bad_code = client.put(
        "/api/v1/evaluations/definitions",
        params={"project_id": pid},
        json={"items": [{**defs[0], "code": "custom_exec_formula"}]},
    )
    assert bad_code.status_code == 400


def test_unified_signals_ingest_supplement_review_and_agent_mode(client: TestClient):
    """
    End-to-end verification of the unified quality table & signal ingestion pipeline:
    1. Missing/supplementary metrics (Feishu tag-aggregate recall, manual adoption, custom execution stages)
       all go through POST /api/v1/evaluations/signals/ingest and update dashboard immediately.
    2. Workitem dialogue changes automatically derive case facts & update generation metrics.
    3. Platform UI review/tagging writes through the EXACT SAME endpoint into tp_eval_quality_signal,
       overrides workitem eval_state + linked badcase attribution, and triggers recomputation.
    4. eval_mode='agent' queues signals as dispatched_to_agent for Agent evaluator polling & execution.
    5. Idempotency & forbidden secret key rejections work as expected.
    """
    pid = _create_isolated_project(client, "eval-unified-signals", "统一质量信号与自动评估项目")

    # Seed one base workitem + badcase + case
    base_ingest = client.post(
        "/api/v1/ingest/evaluations",
        json={
            "project_id": pid,
            "facts": [
                {
                    "kind": "workitem",
                    "object_id": "AW-SIG-001",
                    "version": 1,
                    "occurred_at": "2026-12-20T10:00:00Z",
                    "workitem_id": "AW-SIG-001",
                    "product_id": "prod-mall",
                    "agent": "autocase-agent",
                    "title": "REQ-3001 订单促销叠加 · 自动化用例生成",
                    "status": "waiting",
                    "duration_ms": 22000,
                    "data": {"task_type": "case_gen", "state": "waiting", "cause": "DATA"},
                },
                {
                    "kind": "scope",
                    "object_id": "scope-sig-001",
                    "version": 1,
                    "occurred_at": "2026-12-20T10:00:00Z",
                    "workitem_id": "AW-SIG-001",
                    "batch_id": "b-sig-1",
                    "data": {"complete": True, "case_ids": ["tc-s1", "tc-s2"]},
                },
                {
                    "kind": "case",
                    "object_id": "tc-s1",
                    "version": 1,
                    "occurred_at": "2026-12-20T10:00:00Z",
                    "workitem_id": "AW-SIG-001",
                    "batch_id": "b-sig-1",
                    "data": {"source_id": "tc-s1", "scope": "IN_SCOPE", "merged": True, "branch": "master", "delivery_confirmed": True},
                },
                {
                    "kind": "case",
                    "object_id": "tc-s2",
                    "version": 1,
                    "occurred_at": "2026-12-20T10:00:00Z",
                    "workitem_id": "AW-SIG-001",
                    "batch_id": "b-sig-1",
                    "data": {"source_id": "tc-s2", "scope": "IN_SCOPE", "merged": False},
                },
                {
                    "kind": "badcase",
                    "object_id": "bc-sig-001",
                    "version": 1,
                    "occurred_at": "2026-12-20T10:15:00Z",
                    "workitem_id": "AW-SIG-001",
                    "data": {"case_id": "tc-s2", "cause": "DATA", "symptom": "缺少测试券数据"},
                },
            ],
        },
    )
    assert base_ingest.status_code == 200

    # 1. Unified ingest: Feishu tag-aggregate recall + manual adoption + custom stage + workitem dialogue
    sig_res = client.post(
        "/api/v1/evaluations/signals/ingest",
        json={
            "project_id": pid,
            "eval_mode": "code",
            "auto_evaluate": True,
            "signals": [
                {
                    "signal_uid": "sig-fs-tag-1",
                    "signal_type": "metric_supplement",
                    "source": "feishu_tag_sync",
                    "operator": "qa-lead",
                    "payload": {
                        "metric_type": "feishu_tag_recall",
                        "product_id": "prod-mall",
                        "product_name": "商城交易中心",
                        "version_name": "v2.5.0",
                        "total_process_defects": 20,
                        "auto_intercepted_defects": 8,
                    },
                },
                {
                    "signal_uid": "sig-manual-1",
                    "signal_type": "metric_supplement",
                    "source": "manual_supplement",
                    "workitem_id": "AW-MANUAL-002",
                    "operator": "qa-lead",
                    "payload": {
                        "metric_type": "manual_gen_adoption",
                        "product_id": "prod-mall",
                        "generated_cases": 50,
                        "adopted_cases": 45,
                        "traced_cases": 50,
                    },
                },
                {
                    "signal_uid": "sig-stage-1",
                    "signal_type": "stage_timing",
                    "source": "company_runner",
                    "workitem_id": "AW-SIG-001",
                    "payload": {
                        "agent": "autocase-agent",
                        "stages": [
                            {"stage_key": "corp_env_prepare", "stage_label": "公司集群环境准备", "start_ms": 0, "duration_ms": 8400},
                            {"stage_key": "corp_visual_exec", "stage_label": "视觉脚本执行", "start_ms": 8400, "duration_ms": 13600},
                        ],
                    },
                },
                {
                    "signal_uid": "sig-dlg-1",
                    "signal_type": "workitem_dialogue",
                    "source": "agentops_dialogue",
                    "workitem_id": "AW-SIG-001",
                    "operator": "qa-tester",
                    "payload": {
                        "summary": "用户在工单回复中修改 tc-s2 满减门槛参数并确认合入 master",
                        "modified_cases": [
                            {"case_id": "tc-s2", "merged": True, "data_changes": ["threshold: 200 -> 280"]}
                        ],
                    },
                },
            ],
        },
    )
    assert sig_res.status_code == 200, sig_res.text
    sbody = sig_res.json()
    assert sbody["accepted"] == 4
    assert sbody["evaluated"] == 4
    assert sbody["snapshot_id"]

    # Idempotency check on duplicate signal_uid
    dup_res = client.post(
        "/api/v1/evaluations/signals/ingest",
        json={
            "project_id": pid,
            "signals": [
                {
                    "signal_uid": "sig-fs-tag-1",
                    "signal_type": "metric_supplement",
                    "payload": {"metric_type": "feishu_tag_recall", "total_process_defects": 20, "auto_intercepted_defects": 8},
                }
            ],
        },
    )
    assert dup_res.status_code == 200
    assert dup_res.json()["skipped_duplicate"] == 1

    # Verify dashboard reflects all 4 signals automatically
    dash = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid}).json()
    obs = dash["observability"]
    assert obs["biz_outcomes"]["defect_recall_rate"] == 40.0
    assert obs["biz_outcomes"]["feishu_tag_summary"]["auto_intercepted_defects"] == 8
    assert obs["biz_outcomes"]["feishu_tag_summary"]["total_process_defects"] == 20
    assert obs["biz_outcomes"]["manual_case_adoption_rate"] == 90.0
    # Dialogue updated tc-s2 merged=True -> conversion & merged_rate now 2/2 = 100%!
    assert dash["generation"]["merged"] == 2

    # Verify dynamic pluggable stage endpoint returns company custom stage_keys
    stages_res = client.get("/api/v1/evaluations/perf/stages", params={"project_id": pid}).json()
    stage_keys = [s["stage_key"] for s in stages_res["stages"]]
    assert "corp_env_prepare" in stage_keys
    assert "corp_visual_exec" in stage_keys

    # Verify Process Records returns ONLY flattened AgentOps workitems (NO Feishu defect rows!)
    wi_list = client.get("/api/v1/evaluations/workitems", params={"project_id": pid}).json()
    wi_ids = [w["workitem_id"] for w in wi_list["items"]]
    assert "AW-SIG-001" in wi_ids
    assert "AW-MANUAL-002" in wi_ids
    assert wi_list["counts"]["case_gen"] >= 1
    assert wi_list["counts"]["manual_gen"] >= 1

    # 2. Platform UI review/tagging via the EXACT SAME unified endpoint
    rev_res = client.post(
        "/api/v1/evaluations/signals/ingest",
        json={
            "project_id": pid,
            "eval_mode": "code",
            "auto_evaluate": True,
            "signals": [
                {
                    "signal_type": "platform_review",
                    "source": "platform_ui",
                    "workitem_id": "AW-SIG-001",
                    "target_kind": "workitem",
                    "target_id": "AW-SIG-001",
                    "operator": "qa-reviewer",
                    "reason": "复核后确认为产品缺陷而非测试数据问题",
                    "payload": {"eval_state": "已修正归因", "cause": "PRODUCT"},
                }
            ],
        },
    )
    assert rev_res.status_code == 200, rev_res.text
    assert rev_res.json()["evaluated"] == 1

    # Verify workitem detail drawer reflects updated eval_state, cause override, dialogue changes, and waterfall spans
    wi_detail = client.get("/api/v1/evaluations/workitems/AW-SIG-001", params={"project_id": pid}).json()
    assert wi_detail["workitem"]["eval_state"] == "已修正归因"
    assert wi_detail["workitem"]["cause"] == "PRODUCT"
    assert len(wi_detail["dialogue_changes"]) == 1
    assert len(wi_detail["spans"]) == 2
    assert len(wi_detail["quality_signals"]) >= 2

    # Dashboard Badcase breakdown should also reflect PRODUCT override immediately!
    dash2 = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid}).json()
    assert dash2["badcase"]["causes"].get("PRODUCT", 0) >= 1
    assert dash2["badcase"]["causes"].get("DATA", 0) == 0

    # 3. Agent evaluation mode queues in quality table and can be polled & evaluated
    agent_sig = client.post(
        "/api/v1/evaluations/signals/ingest",
        json={
            "project_id": pid,
            "eval_mode": "agent",
            "auto_evaluate": True,
            "signals": [
                {
                    "signal_type": "platform_review",
                    "source": "platform_ui",
                    "workitem_id": "AW-SIG-001",
                    "target_kind": "workitem",
                    "target_id": "AW-SIG-001",
                    "operator": "qa-lead",
                    "payload": {"eval_state": "已人工确认"},
                }
            ],
        },
    )
    assert agent_sig.status_code == 200
    assert agent_sig.json()["signals"][0]["status"] == "dispatched_to_agent"

    pending_list = client.get(
        "/api/v1/evaluations/signals",
        params={"project_id": pid, "status": "dispatched_to_agent"},
    ).json()
    assert pending_list["total"] == 1

    eval_trigger = client.post(
        "/api/v1/evaluations/signals/evaluate",
        params={"project_id": pid},
        json={"eval_mode": "agent"},
    )
    assert eval_trigger.status_code == 200
    assert eval_trigger.json()["evaluated"] == 1

    wi_detail2 = client.get("/api/v1/evaluations/workitems/AW-SIG-001", params={"project_id": pid}).json()
    assert wi_detail2["workitem"]["eval_state"] == "已人工确认"

    # 4. Security negative test: forbid secret keys in quality signal payload
    bad_sig = client.post(
        "/api/v1/evaluations/signals/ingest",
        json={
            "project_id": pid,
            "signals": [
                {
                    "signal_type": "metric_supplement",
                    "payload": {"api_key": "sk-secret-123"},
                }
            ],
        },
    )
    assert bad_sig.status_code == 422


def test_autowonder_extractor_auto_evaluates_user_dialogue_and_stages(client: TestClient):
    """AutoWonder read-only extractor automatically parses user dialogue replies, stages, and manual outputs."""
    pid = _create_isolated_project(client, "eval-aw-dialogue", "AutoWonder工单对话自动评估")

    class DialogueAutoWonderClient:
        def list_workitems(self, **_kwargs):
            return {"items": [{"workitem_id": "AW-DLG-99"}], "next_cursor": ""}

        def get_workitem(self, workitem_id: str):
            return {
                "workitem_id": workitem_id,
                "title": "REQ-999 结算页优惠券 · 自动化用例生成",
                "task_type": "case_gen",
                "state": "delivered",
                "product_id": "prod-mall",
                "agent": "autocase-agent",
                "duration_ms": 18000,
                "started_at": "2026-12-21T09:00:00Z",
                "feishu_created_tags": ["REQ-999"],
                "stages": [
                    {"stage_key": "match_repo", "stage_label": "历史脚本匹配", "start_ms": 0, "duration_ms": 6000},
                    {"stage_key": "gen_exec", "stage_label": "脚本生成与运行", "start_ms": 6000, "duration_ms": 12000},
                ],
            }

        def get_delivery_recovery(self, workitem_id: str):
            return {"dispatches": [{"dispatch_id": "d-99", "state": "SUCCEEDED", "started_at": "2026-12-21T09:01:00Z"}]}

        def list_workitem_documents(self, workitem_id: str):
            return [
                {
                    "id": "doc-scope-99",
                    "type": "scope_snapshot",
                    "created_at": "2026-12-21T09:00:00Z",
                    "content": {
                        "complete": True,
                        "cases": [{"id": "tc-99-1", "title": "边界满减用例", "scope": "IN_SCOPE"}],
                    },
                }
            ]

        def list_workitem_comments(self, workitem_id: str):
            return [
                {
                    "id": "cmt-user-1",
                    "type": "user_reply",
                    "author": "qa-owner",
                    "created_at": "2026-12-21T09:10:00Z",
                    "summary": "已修改 tc-99-1 满减金额并确认合入 master",
                    "modified_cases": [
                        {
                            "case_id": "tc-99-1",
                            "merged": True,
                            "delivery_confirmed": True,
                            "branch": "master",
                            "data_changes": ["amount: 100 -> 300"],
                        }
                    ],
                }
            ]

        def get_dispatch_activities(self, dispatch_id: str):
            return []

        def get_dispatch_runtime_trace(self, dispatch_id: str):
            return {"turns": []}

        def get_dispatch_turn(self, dispatch_id: str, turn_id: str):
            return {}

        def get_dispatch_observation(self, dispatch_id: str, observation_id: str):
            return {}

    with SessionLocal() as db:
        job = create_eval_job(db, project_id=pid, mode="collect", workitem_id="AW-DLG-99")
        done = execute_job(
            db,
            job.id,
            autowonder_client=DialogueAutoWonderClient(),
            feishu_connector=FeishuProjectConnector(base_url="", space_key=""),
        )
        assert done.status == "succeeded"

    dash = client.get("/api/v1/evaluations/dashboard", params={"project_id": pid}).json()
    assert dash["generation"]["merged"] == 1
    assert len(dash["observability"]["perf"]["stages"]) == 2
    detail = client.get("/api/v1/evaluations/workitems/AW-DLG-99", params={"project_id": pid}).json()
    assert len(detail["dialogue_changes"]) == 1
    assert detail["workitem"]["feishu_created_tags"] == ["REQ-999"]


def test_seeded_demo_project_observability_and_workitems_ready(client: TestClient):
    """Default mall-trade demo project starts with complete 6-dashboard observability + 8 AgentOps workitems."""
    projects = client.get("/api/v1/projects").json()
    mall = next(p for p in projects if p["project_key"] == "mall-trade")

    dash = client.get("/api/v1/evaluations/dashboard", params={"project_id": mall["id"], "window": "7d"}).json()
    obs = dash["observability"]
    assert obs["perf"]["p95_ms"] is not None
    assert len(obs["perf"]["stages"]) == 4
    assert len(obs["perf"]["by_model"]) == 3
    assert obs["cost"]["business_cost"] > 0
    assert obs["cost"]["evaluator_cost"] > 0
    assert obs["biz_outcomes"]["feishu_tag_summary"]["total_process_defects"] == 42
    assert obs["biz_outcomes"]["feishu_tag_summary"]["auto_intercepted_defects"] == 15
    assert obs["biz_outcomes"]["manual_case_adoption_rate"] > 80

    wi_res = client.get("/api/v1/evaluations/workitems", params={"project_id": mall["id"]}).json()
    assert wi_res["counts"]["all"] == 8
    assert wi_res["counts"]["case_gen"] == 3
    assert wi_res["counts"]["case_exec"] == 3
    assert wi_res["counts"]["manual_gen"] == 2

