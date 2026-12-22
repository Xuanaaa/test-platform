"""Read-only external connectors (AgentOps/AutoWonder, QualityHub local data, GitLab, Feishu hook) & extractor."""

from __future__ import annotations

from datetime import datetime
import hashlib
import os
from typing import Any, Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.evaluation.types import (
    BADCASE_CAUSES,
    FactIn,
    format_iso_utc,
    utcnow_naive,
)
from app.models import DeliveryArtifact, TelemetryEvent, UiAutoRepo, UiCaseExecRecord, UiExecutionRun


class ReadOnlyAutoWonderClient(Protocol):
    """Strictly read-only interface matching AgentOps / AutoWonder capabilities."""

    def list_workitems(
        self,
        *,
        workspace_id: str = "",
        cursor: str = "",
        updated_since: str = "",
        page_size: int = 50,
    ) -> dict[str, Any]: ...

    def get_workitem(self, workitem_id: str) -> dict[str, Any]: ...

    def get_delivery_recovery(self, workitem_id: str) -> dict[str, Any]: ...

    def get_dispatch_runtime_trace(self, dispatch_id: str) -> dict[str, Any]: ...

    def get_dispatch_turn(self, dispatch_id: str, turn_id: str) -> dict[str, Any]: ...

    def get_dispatch_observation(self, dispatch_id: str, observation_id: str) -> dict[str, Any]: ...

    def get_dispatch_activities(self, dispatch_id: str) -> list[dict[str, Any]]: ...

    def list_workitem_documents(self, workitem_id: str) -> list[dict[str, Any]]: ...

    def list_workitem_comments(self, workitem_id: str) -> list[dict[str, Any]]: ...


class AutoWonderConnector:
    """
    Read-only AgentOps / AutoWonder connector supporting:
    - HTTP REST API (AUTOWONDER_BASE_URL + optional AUTOWONDER_TOKEN)
    - MCP JSON-RPC tool bridge (AUTOWONDER_MCP_URL)
    Never exposes write, dispatch, comment, or business-rerun operations.
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        mcp_url: str | None = None,
        token: str | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self.base_url = (base_url if base_url is not None else os.getenv("AUTOWONDER_BASE_URL", "")).rstrip("/")
        self.mcp_url = (mcp_url if mcp_url is not None else os.getenv("AUTOWONDER_MCP_URL", "")).rstrip("/")
        self._token = token if token is not None else os.getenv("AUTOWONDER_TOKEN", "")
        self.timeout_seconds = timeout_seconds

    @property
    def configured(self) -> bool:
        return bool(self.base_url or self.mcp_url)

    @property
    def transport(self) -> str:
        if self.base_url:
            return "http"
        if self.mcp_url:
            return "mcp"
        return "unconfigured"

    def _headers(self) -> dict[str, str]:
        hdrs = {"Accept": "application/json"}
        if self._token:
            hdrs["Authorization"] = f"Bearer {self._token}"
        return hdrs

    def _call_mcp(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        payload = {
            "jsonrpc": "2.0",
            "id": f"qh-{tool_name}",
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.post(self.mcp_url, json=payload, headers=self._headers())
            resp.raise_for_status()
            body = resp.json()
            if "error" in body and body["error"]:
                raise RuntimeError(f"AutoWonder MCP 调用失败 ({tool_name}): {body['error'].get('message', 'unknown')}")
            res = body.get("result") or {}
            if isinstance(res, dict) and "structuredContent" in res:
                return res["structuredContent"]
            return res

    def _get_http(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{path}"
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.get(url, params=params, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    def list_workitems(
        self,
        *,
        workspace_id: str = "",
        cursor: str = "",
        updated_since: str = "",
        page_size: int = 50,
    ) -> dict[str, Any]:
        args = {
            "workspace_id": workspace_id,
            "cursor": cursor,
            "updated_since": updated_since,
            "page_size": page_size,
        }
        if self.base_url:
            return self._get_http("/api/workitems", {k: v for k, v in args.items() if v})
        if self.mcp_url:
            return self._call_mcp("list_workitems", {k: v for k, v in args.items() if v})
        raise RuntimeError("AutoWonder / AgentOps 只读服务尚未配置（请设置 AUTOWONDER_BASE_URL 或 AUTOWONDER_MCP_URL）")

    def get_workitem(self, workitem_id: str) -> dict[str, Any]:
        if self.base_url:
            return self._get_http(f"/api/workitems/{workitem_id}")
        if self.mcp_url:
            return self._call_mcp("get_workitem", {"workitem_id": workitem_id})
        raise RuntimeError("AutoWonder 未配置")

    def get_delivery_recovery(self, workitem_id: str) -> dict[str, Any]:
        if self.base_url:
            return self._get_http(f"/api/workitems/{workitem_id}/delivery-recovery")
        if self.mcp_url:
            return self._call_mcp("get_delivery_recovery", {"workitem_id": workitem_id})
        raise RuntimeError("AutoWonder 未配置")

    def get_dispatch_runtime_trace(self, dispatch_id: str) -> dict[str, Any]:
        if self.base_url:
            return self._get_http(f"/api/dispatches/{dispatch_id}/runtime-trace")
        if self.mcp_url:
            return self._call_mcp("get_dispatch_runtime_trace", {"dispatch_id": dispatch_id})
        raise RuntimeError("AutoWonder 未配置")

    def get_dispatch_turn(self, dispatch_id: str, turn_id: str) -> dict[str, Any]:
        if self.base_url:
            return self._get_http(f"/api/dispatches/{dispatch_id}/turns/{turn_id}")
        if self.mcp_url:
            return self._call_mcp("get_dispatch_turn", {"dispatch_id": dispatch_id, "turn_id": turn_id})
        raise RuntimeError("AutoWonder 未配置")

    def get_dispatch_observation(self, dispatch_id: str, observation_id: str) -> dict[str, Any]:
        if self.base_url:
            return self._get_http(f"/api/dispatches/{dispatch_id}/observations/{observation_id}")
        if self.mcp_url:
            return self._call_mcp(
                "get_dispatch_observation",
                {"dispatch_id": dispatch_id, "observation_id": observation_id},
            )
        raise RuntimeError("AutoWonder 未配置")

    def get_dispatch_activities(self, dispatch_id: str) -> list[dict[str, Any]]:
        if self.base_url:
            res = self._get_http(f"/api/dispatches/{dispatch_id}/activities")
            return res.get("items", res) if isinstance(res, dict) else list(res or [])
        if self.mcp_url:
            res = self._call_mcp("get_dispatch_activities", {"dispatch_id": dispatch_id})
            return res.get("items", res) if isinstance(res, dict) else list(res or [])
        raise RuntimeError("AutoWonder 未配置")

    def list_workitem_documents(self, workitem_id: str) -> list[dict[str, Any]]:
        if self.base_url:
            res = self._get_http(f"/api/workitems/{workitem_id}/documents")
            return res.get("items", res) if isinstance(res, dict) else list(res or [])
        if self.mcp_url:
            res = self._call_mcp("list_workitem_documents", {"workitem_id": workitem_id})
            return res.get("items", res) if isinstance(res, dict) else list(res or [])
        raise RuntimeError("AutoWonder 未配置")

    def list_workitem_comments(self, workitem_id: str) -> list[dict[str, Any]]:
        if self.base_url:
            res = self._get_http(f"/api/workitems/{workitem_id}/comments")
            return res.get("items", res) if isinstance(res, dict) else list(res or [])
        if self.mcp_url:
            res = self._call_mcp("list_workitem_comments", {"workitem_id": workitem_id})
            return res.get("items", res) if isinstance(res, dict) else list(res or [])
        raise RuntimeError("AutoWonder 未配置")


class FeishuProjectConnector:
    """
    Reserved read-only integration point for Feishu Project (飞书项目研发流程部空间) defect ingestion.
    Gracefully reports unconfigured when FEISHU_PROJECT_BASE_URL is not set, without blocking other metrics.
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        space_key: str | None = None,
        token: str | None = None,
    ) -> None:
        self.base_url = (base_url if base_url is not None else os.getenv("FEISHU_PROJECT_BASE_URL", "")).rstrip("/")
        self.space_key = space_key if space_key is not None else os.getenv("FEISHU_PROJECT_SPACE_KEY", "")
        self._token = token if token is not None else os.getenv("FEISHU_PROJECT_TOKEN", "")

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.space_key)

    def fetch_tag_aggregate_metrics(
        self,
        *,
        project_id: str,
        cutoff_iso: str,
        tag_name: str = "自动化拦截",
    ) -> list[FactIn]:
        """
        Preferred Feishu Project integration: query ONLY aggregate defect counts by tag
        (total process defects vs automation-intercepted tag count).
        QualityHub does NOT pull individual Feishu defect rows into Process Records.
        """
        if not self.configured:
            return []
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(
                f"{self.base_url}/spaces/{self.space_key}/metrics/defect-tags",
                params={"project_id": project_id, "tag": tag_name, "cutoff": cutoff_iso},
                headers=headers,
            )
            resp.raise_for_status()
            payload = resp.json()
        buckets = payload.get("items") or ([payload] if "total_process_defects" in payload else [])
        facts: list[FactIn] = []
        for idx, b in enumerate(buckets):
            prod_id = str(b.get("product_id") or "")
            ver_name = str(b.get("version_name") or b.get("iteration") or "current")
            oid = f"feishu-tag:{prod_id or self.space_key}:{ver_name}:{idx}"
            facts.append(
                FactIn(
                    kind="feishu_tag_metric",
                    object_id=oid,
                    version=int(b.get("version") or 1),
                    occurred_at=str(b.get("updated_at") or cutoff_iso),
                    source="feishu_project",
                    title=f"{b.get('product_name') or prod_id or '飞书空间'} · 标签聚合统计"[:300],
                    product_id=prod_id,
                    iteration=ver_name,
                    data={
                        "product_name": str(b.get("product_name") or prod_id or "默认产品线"),
                        "version_name": ver_name,
                        "tag_name": str(b.get("tag_name") or tag_name),
                        "total_process_defects": max(0, int(b.get("total_process_defects") or 0)),
                        "auto_intercepted_defects": max(0, int(b.get("auto_intercepted_defects") or 0)),
                        "gap": str(b.get("gap") or ""),
                    },
                )
            )
        return facts

    def fetch_process_defects(self, *, project_id: str, cutoff_iso: str) -> list[FactIn]:
        """
        Hook for future Feishu Project bug synchronization.
        When configured, returns FactIn(kind='defect') + FactIn(kind='ledger', data={'entity': 'defect', 'complete': True}).
        """
        if not self.configured:
            return []
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(
                f"{self.base_url}/spaces/{self.space_key}/work_items",
                params={"type": "bug", "project_id": project_id, "cutoff": cutoff_iso},
                headers=headers,
            )
            resp.raise_for_status()
            payload = resp.json()
        items = payload.get("items") or []
        facts: list[FactIn] = []
        for item in items:
            did = str(item.get("id") or item.get("defect_id") or "")
            if not did:
                continue
            facts.append(
                FactIn(
                    kind="defect",
                    object_id=did,
                    version=int(item.get("version") or 1),
                    occurred_at=str(item.get("created_at") or cutoff_iso),
                    source="feishu_project",
                    title=str(item.get("title") or did)[:300],
                    product_id=str(item.get("product_id") or ""),
                    module=str(item.get("module") or ""),
                    iteration=str(item.get("iteration") or ""),
                    requirement_id=str(item.get("requirement_id") or ""),
                    evidence=[str(item["url"])] if item.get("url") else [],
                    data={
                        "defect_id": did,
                        "type": "bug",
                        "state": str(item.get("state") or "OPEN"),
                        "closed_at": item.get("closed_at"),
                        "found_by": str(item.get("found_by") or "UNKNOWN").upper(),
                        "recallable": item.get("recallable"),
                        "reason": str(item.get("reason") or ""),
                        "history": item.get("history") or [],
                    },
                )
            )
        facts.append(
            FactIn(
                kind="ledger",
                object_id=f"feishu-defects-{self.space_key}",
                version=1,
                occurred_at=cutoff_iso,
                source="feishu_project",
                title="飞书项目过程缺陷台账",
                data={"entity": "defect", "complete": True},
            )
        )
        return facts


def get_connector_status() -> dict[str, Any]:
    aw = AutoWonderConnector()
    fs = FeishuProjectConnector()
    return {
        "autowonder": {
            "name": "AgentOps / AutoWonder",
            "configured": aw.configured,
            "transport": aw.transport,
            "readonly": True,
            "note": (
                "已连接只读采集接口"
                if aw.configured
                else "未配置远端地址（可通过 AUTOWONDER_BASE_URL / AUTOWONDER_MCP_URL 接入，或直接通过 /api/v1/ingest/evaluations 上报验证）"
            ),
        },
        "qualityhub_local": {
            "name": "QualityHub 本地执行报告与产物",
            "configured": True,
            "transport": "internal_db",
            "readonly": True,
            "note": "直接关联本地 UI 执行记录、回放、交付产物与 SDK 遥测",
        },
        "feishu_project": {
            "name": "飞书项目（研发流程部空间）",
            "configured": fs.configured,
            "transport": "http" if fs.configured else "hook_reserved",
            "readonly": True,
            "note": (
                f"已接入空间 {fs.space_key}"
                if fs.configured
                else "已预留只读接入入口（待配置 FEISHU_PROJECT_BASE_URL / FEISHU_PROJECT_SPACE_KEY 后自动同步过程缺陷）"
            ),
        },
    }


def _classify_failure_cause(error_text: str) -> str:
    low = (error_text or "").lower()
    if any(k in low for k in ("permission", "401", "403", "timeout", "502", "503", "econnrefused", "环境", "权限")):
        return "ENV"
    if any(k in low for k in ("测试数据", "账号不存在", "余额不足", "库存", "冲突", "fixture", "seed data")):
        return "DATA"
    if any(k in low for k in ("locator", "selector", "syntax", "assertionerror", "元素定位", "断言")):
        return "SCRIPT"
    if any(k in low for k in ("知识", "入口缺失", "流程", "规则")):
        return "KNOWLEDGE"
    if any(k in low for k in ("手工用例", "步骤缺失", "预期不明", "前置条件")):
        return "CASE"
    if any(k in low for k in ("sdk", "playwright", "midscene", "runner")):
        return "SDK"
    return "UNKNOWN"


def extract_facts_from_autowonder_workitem(
    client: ReadOnlyAutoWonderClient,
    workitem_id: str,
    *,
    db: Session | None = None,
    project_id: str | None = None,
) -> tuple[list[FactIn], dict[str, Any]]:
    """
    Evaluation Agent structured-first extractor for one AgentOps / AutoWonder workitem.
    Reads workitem + delivery_recovery + documents + comments + dispatch_activities first;
    only reads runtime_trace / turn / observation when structured artifacts lack evidence.
    """
    wi = client.get_workitem(workitem_id)
    now_iso = format_iso_utc(utcnow_naive()) or "2026-01-01T00:00:00Z"
    ws_id = str(wi.get("workspace_id") or "")
    batch_id = str(wi.get("batch_id") or f"batch-{workitem_id}")
    product_id = str(wi.get("product_id") or "")
    module = str(wi.get("module") or "")
    iteration = str(wi.get("iteration") or "")
    req_id = str(wi.get("requirement_id") or "")
    agent_name = str(wi.get("agent") or "automation-digital-human")
    agent_ver = str(wi.get("agent_version") or "")
    scene = str(wi.get("scene") or "case2autocase")
    raw_task_type = str(wi.get("task_type") or "").strip().lower()
    if raw_task_type in ("case_gen", "case_exec", "manual_gen"):
        task_type = raw_task_type
    elif "manual" in scene.lower() or "手工" in str(wi.get("title") or ""):
        task_type = "manual_gen"
    elif "exec" in scene.lower() or "regression" in scene.lower() or "回归" in str(wi.get("title") or ""):
        task_type = "case_exec"
    else:
        task_type = "case_gen"
    wi_url = str(wi.get("url") or "")
    wi_occ = str(wi.get("started_at") or wi.get("created_at") or now_iso)

    common_dims = {
        "workspace_id": ws_id,
        "workitem_id": workitem_id,
        "batch_id": batch_id,
        "product_id": product_id,
        "module": module,
        "iteration": iteration,
        "requirement_id": req_id,
        "agent": agent_name,
        "agent_version": agent_ver,
    }

    facts: list[FactIn] = [
        FactIn(
            kind="workitem",
            object_id=workitem_id,
            version=int(wi.get("version") or 1),
            occurred_at=wi_occ,
            source="autowonder",
            title=str(wi.get("title") or workitem_id)[:300],
            status=str(wi.get("state") or "UNKNOWN"),
            duration_ms=wi.get("duration_ms"),
            evidence=[wi_url] if wi_url else [],
            data={
                "scene": scene,
                "task_type": task_type,
                "url": wi_url,
                "state": str(wi.get("state") or "UNKNOWN"),
                "started_at": wi.get("started_at"),
                "finished_at": wi.get("finished_at"),
                "role": str(wi.get("role") or "business"),
                "feishu_created_tags": list(wi.get("feishu_created_tags") or []),
            },
            **common_dims,
        )
    ]

    # Pluggable execution stages attached directly on workitem (optional)
    for sidx, st in enumerate(wi.get("stages") or []):
        if isinstance(st, dict) and st.get("stage_key") and st.get("duration_ms") is not None:
            facts.append(
                FactIn(
                    kind="stage_span",
                    object_id=f"stage:{workitem_id}:{st['stage_key']}:{sidx}",
                    version=1,
                    occurred_at=str(st.get("occurred_at") or wi_occ),
                    source="autowonder",
                    title=str(st.get("stage_label") or st["stage_key"])[:300],
                    stage=str(st["stage_key"]),
                    status=str(st.get("status") or "SUCCEEDED"),
                    duration_ms=max(0, int(st["duration_ms"])),
                    data={
                        "stage_key": str(st["stage_key"]),
                        "stage_label": str(st.get("stage_label") or st["stage_key"]),
                        "start_ms": max(0, int(st.get("start_ms") or 0)),
                        "duration_ms": max(0, int(st["duration_ms"])),
                        "model": str(st.get("model") or ""),
                    },
                    **common_dims,
                )
            )

    recovery = client.get_delivery_recovery(workitem_id) or {}
    dispatches = recovery.get("dispatches") or []
    documents = client.list_workitem_documents(workitem_id) or []
    comments = client.list_workitem_comments(workitem_id) or []

    trace_reads = 0
    has_structured_calls = False
    has_structured_attempts = False

    # 1. Extract structured artifacts from documents first
    for doc in documents:
        dtype = str(doc.get("type") or "").strip().lower()
        content = doc.get("content") or {}
        if not isinstance(content, dict):
            continue
        doc_ref = str(doc.get("url") or doc.get("id") or "")
        doc_ev = [doc_ref] if doc_ref else []
        doc_occ = str(doc.get("created_at") or wi_occ)

        if dtype in ("scope_snapshot", "manual_case_roster", "scope"):
            raw_cases = content.get("cases") or []
            case_ids = []
            for c in raw_cases:
                cid = str(c.get("object_id") or c.get("source_id") or c.get("id") or "")
                if not cid:
                    continue
                case_ids.append(cid)
                facts.append(
                    FactIn(
                        kind="case",
                        object_id=cid,
                        version=int(c.get("version") or 1),
                        occurred_at=str(c.get("assigned_at") or doc_occ),
                        source="autowonder",
                        title=str(c.get("title") or cid)[:300],
                        evidence=doc_ev,
                        data={
                            "source_id": str(c.get("source_id") or cid),
                            "source_version": str(c.get("source_version") or "v1"),
                            "scope": str(c.get("scope") or "IN_SCOPE").upper(),
                            "excluded_reason": str(c.get("excluded_reason") or ""),
                            "admitted": bool(c.get("admitted", True)),
                            "generated": bool(c.get("generated", False)),
                            "reused": bool(c.get("reused", False)),
                            "expected": str(c.get("expected") or "")[:500],
                            "steps": [str(s)[:200] for s in (c.get("steps") or [])][:30],
                            "script_ref": str(c.get("script_ref") or ""),
                            "required_tests": c.get("required_tests") or [],
                            "assigned_at": str(c.get("assigned_at") or doc_occ),
                            "merged": bool(c.get("merged", False)),
                            "branch": str(c.get("branch") or ""),
                            "sha": str(c.get("sha") or ""),
                            "mr_url": str(c.get("mr_url") or ""),
                            "delivery_confirmed": bool(c.get("delivery_confirmed", False)),
                            "input_version": str(c.get("input_version") or "v1"),
                        },
                        **common_dims,
                    )
                )
            facts.append(
                FactIn(
                    kind="scope",
                    object_id=str(doc.get("id") or f"scope-{batch_id}"),
                    version=int(doc.get("version") or 1),
                    occurred_at=doc_occ,
                    source="autowonder",
                    title=str(doc.get("title") or "原始手工用例范围快照")[:300],
                    evidence=doc_ev,
                    data={
                        "complete": bool(content.get("complete", True)),
                        "case_ids": case_ids,
                    },
                    **common_dims,
                )
            )
        elif dtype in ("execution_report", "attempts"):
            has_structured_attempts = True
            for att in content.get("attempts") or []:
                aid = str(att.get("id") or att.get("attempt_id") or "")
                if not aid:
                    continue
                att_ev = list(doc_ev)
                if att.get("report_url"):
                    att_ev.append(str(att["report_url"]))
                facts.append(
                    FactIn(
                        kind="attempt",
                        object_id=aid,
                        version=int(att.get("version") or 1),
                        occurred_at=str(att.get("started_at") or doc_occ),
                        source="autowonder",
                        title=str(att.get("title") or att.get("test_id") or aid)[:300],
                        dispatch_id=str(att.get("dispatch_id") or ""),
                        status=str(att.get("result") or "UNKNOWN"),
                        duration_ms=att.get("duration_ms"),
                        evidence=att_ev,
                        data={
                            "run_key": str(att.get("run_key") or ""),
                            "pipeline_id": str(att.get("pipeline_id") or ""),
                            "job_id": str(att.get("job_id") or ""),
                            "shard": str(att.get("shard") or ""),
                            "test_id": str(att.get("test_id") or ""),
                            "script_version": str(att.get("script_version") or ""),
                            "attempt_no": int(att.get("attempt_no") or 1),
                            "result": str(att.get("result") or "UNKNOWN").upper(),
                            "healed": bool(att.get("healed", False)),
                            "weakened": bool(att.get("weakened", False)),
                            "skipped_required": bool(att.get("skipped_required", False)),
                            "diff_ref": str(att.get("diff_ref") or ""),
                            "replay_url": str(att.get("replay_url") or ""),
                            "report_url": str(att.get("report_url") or ""),
                            "reached_checkpoint": att.get("reached_checkpoint"),
                            "business_failure": bool(att.get("business_failure", False)),
                            "links": att.get("links") or [],
                            "started_at": att.get("started_at"),
                            "finished_at": att.get("finished_at"),
                        },
                        **common_dims,
                    )
                )
        elif dtype in ("delivery_manifest", "deliveries"):
            for dlv in content.get("deliveries") or []:
                did = str(dlv.get("test_id") or dlv.get("id") or "")
                if not did:
                    continue
                facts.append(
                    FactIn(
                        kind="delivery",
                        object_id=did,
                        version=int(dlv.get("version") or 1),
                        occurred_at=str(dlv.get("merged_at") or doc_occ),
                        source="autowonder",
                        title=str(dlv.get("title") or did)[:300],
                        evidence=doc_ev + ([str(dlv["mr_url"])] if dlv.get("mr_url") else []),
                        data={
                            "test_id": did,
                            "case_ids": [str(x) for x in (dlv.get("case_ids") or [])],
                            "branch": str(dlv.get("branch") or ""),
                            "merged": bool(dlv.get("merged", False)),
                            "sha": str(dlv.get("sha") or ""),
                            "mr_url": str(dlv.get("mr_url") or ""),
                            "delivery_confirmed": bool(dlv.get("delivery_confirmed", False)),
                            "script_version": str(dlv.get("script_version") or ""),
                        },
                        **common_dims,
                    )
                )
        elif dtype in ("manual_gen_output", "manual_cases"):
            facts.append(
                FactIn(
                    kind="manual_gen_output",
                    object_id=str(doc.get("id") or f"manual-gen-{workitem_id}"),
                    version=int(doc.get("version") or 1),
                    occurred_at=doc_occ,
                    source="autowonder",
                    title=str(doc.get("title") or f"手工用例生成 {workitem_id}")[:300],
                    evidence=doc_ev,
                    data={
                        "generated_cases": max(0, int(content.get("generated_cases") or 0)),
                        "adopted_cases": max(0, int(content.get("adopted_cases") or 0)),
                        "traced_cases": max(0, int(content.get("traced_cases") or 0)),
                    },
                    **common_dims,
                )
            )
        elif dtype in ("stage_timings", "stages"):
            for sidx, st in enumerate(content.get("stages") or []):
                if isinstance(st, dict) and st.get("stage_key") and st.get("duration_ms") is not None:
                    facts.append(
                        FactIn(
                            kind="stage_span",
                            object_id=f"stage:{workitem_id}:{st['stage_key']}:{sidx}",
                            version=1,
                            occurred_at=str(st.get("occurred_at") or doc_occ),
                            source="autowonder",
                            title=str(st.get("stage_label") or st["stage_key"])[:300],
                            stage=str(st["stage_key"]),
                            duration_ms=max(0, int(st["duration_ms"])),
                            data={
                                "stage_key": str(st["stage_key"]),
                                "stage_label": str(st.get("stage_label") or st["stage_key"]),
                                "start_ms": max(0, int(st.get("start_ms") or 0)),
                                "duration_ms": max(0, int(st["duration_ms"])),
                                "model": str(st.get("model") or ""),
                            },
                            **common_dims,
                        )
                    )
        elif dtype == "usage":
            has_structured_calls = True
            for citem in content.get("calls") or []:
                cid = str(citem.get("request_id") or citem.get("tool_call_id") or citem.get("id") or "")
                if not cid:
                    continue
                facts.append(
                    FactIn(
                        kind="call",
                        object_id=cid,
                        version=1,
                        occurred_at=str(citem.get("occurred_at") or doc_occ),
                        source="autowonder",
                        title=str(citem.get("model") or citem.get("tool") or cid)[:300],
                        duration_ms=citem.get("duration_ms"),
                        data={
                            "role": str(citem.get("role") or "business"),
                            "type": str(citem.get("type") or "model"),
                            "provider": str(citem.get("provider") or "unknown"),
                            "request_id": str(citem.get("request_id") or ""),
                            "tool_call_id": str(citem.get("tool_call_id") or ""),
                            "tool": str(citem.get("tool") or ""),
                            "model": str(citem.get("model") or ""),
                            "input_tokens": citem.get("input_tokens"),
                            "output_tokens": citem.get("output_tokens"),
                            "cost": citem.get("cost"),
                            "cost_source": str(citem.get("cost_source") or ""),
                            "price_version": str(citem.get("price_version") or ""),
                            "retry": bool(citem.get("retry", False)),
                            "outcome": str(citem.get("outcome") or "SUCCESS").upper(),
                        },
                        **common_dims,
                    )
                )

    # 2. Extract problems & validated replies from structured comments
    for cmt in comments:
        ctype = str(cmt.get("type") or "").strip().lower()
        cmt_id = str(cmt.get("id") or "")
        cmt_occ = str(cmt.get("created_at") or wi_occ)
        cmt_ref = str(cmt.get("url") or cmt_id)
        if ctype == "problem":
            facts.append(
                FactIn(
                    kind="problem",
                    object_id=str(cmt.get("problem_id") or cmt_id),
                    version=int(cmt.get("version") or 1),
                    occurred_at=cmt_occ,
                    source="autowonder",
                    title=str(cmt.get("summary") or "待补充信息")[:300],
                    evidence=[cmt_ref] if cmt_ref else [],
                    data={
                        "case_ids": [str(x) for x in (cmt.get("case_ids") or [])],
                        "round": int(cmt.get("round") or 1),
                        "required": bool(cmt.get("required", True)),
                        "answer_ref": str(cmt.get("answer_ref") or ""),
                        "validated": bool(cmt.get("validated", False)),
                        "validated_at": cmt.get("validated_at"),
                        "validation_reason": str(cmt.get("validation_reason") or ""),
                    },
                    **common_dims,
                )
            )
        elif ctype == "release":
            rel_id = str(cmt.get("release_id") or cmt_id)
            facts.append(
                FactIn(
                    kind="release",
                    object_id=rel_id,
                    version=1,
                    occurred_at=cmt_occ,
                    source="autowonder",
                    title=f"用例放行 {cmt.get('case_id') or ''}",
                    evidence=[cmt_ref] if cmt_ref else [],
                    data={
                        "case_id": str(cmt.get("case_id") or ""),
                        "problem_ids": [str(x) for x in (cmt.get("problem_ids") or [])],
                        "confirmed": bool(cmt.get("confirmed", False)),
                        "input_version": str(cmt.get("input_version") or "v2"),
                        "release_id": rel_id,
                    },
                    **common_dims,
                )
            )
        elif ctype in ("user_reply", "dialogue", "case_modification", "review_feedback") or cmt.get("modified_cases"):
            # Automated extraction of user dialogue replies (which cases changed & what data was modified)
            mod_cases = list(cmt.get("modified_cases") or [])
            data_changes = list(cmt.get("data_changes") or [])
            summary_txt = str(cmt.get("summary") or cmt.get("body") or "工单用户回复变更")[:300]
            facts.append(
                FactIn(
                    kind="dialogue_change",
                    object_id=f"dlg:{workitem_id}:{cmt_id or len(facts)}",
                    version=int(cmt.get("version") or 1),
                    occurred_at=cmt_occ,
                    source="autowonder",
                    title=summary_txt,
                    evidence=[cmt_ref] if cmt_ref else [],
                    data={
                        "summary": summary_txt,
                        "modified_cases": mod_cases,
                        "data_changes": data_changes,
                        "operator": str(cmt.get("author") or "用户"),
                    },
                    **common_dims,
                )
            )
            for mc in mod_cases:
                if not isinstance(mc, dict) or not mc.get("case_id"):
                    continue
                mc_cid = str(mc["case_id"])
                if mc.get("validated_problem_id"):
                    pid_prob = str(mc["validated_problem_id"])
                    rel_id = str(mc.get("release_id") or f"rel-{workitem_id}-{mc_cid}")
                    facts.append(
                        FactIn(
                            kind="problem",
                            object_id=pid_prob,
                            version=int(mc.get("problem_version") or 2),
                            occurred_at=cmt_occ,
                            source="autowonder",
                            title=f"对话回复已校验问题 {pid_prob}"[:300],
                            evidence=[cmt_ref] if cmt_ref else [],
                            data={
                                "case_ids": [mc_cid],
                                "round": int(mc.get("round") or 1),
                                "required": True,
                                "validated": True,
                                "validation_reason": summary_txt[:200],
                            },
                            **common_dims,
                        )
                    )
                    facts.append(
                        FactIn(
                            kind="release",
                            object_id=rel_id,
                            version=1,
                            occurred_at=cmt_occ,
                            source="autowonder",
                            title=f"用户回复放行 {mc_cid}"[:300],
                            evidence=[cmt_ref] if cmt_ref else [],
                            data={
                                "case_id": mc_cid,
                                "problem_ids": [pid_prob],
                                "confirmed": True,
                                "input_version": str(mc.get("input_version") or "v2"),
                                "release_id": rel_id,
                            },
                            **common_dims,
                        )
                    )
                if mc.get("scope") or isinstance(mc.get("merged"), bool) or isinstance(mc.get("exempt"), bool) or mc.get("data_changes"):
                    facts.append(
                        FactIn(
                            kind="case",
                            object_id=mc_cid,
                            version=int(mc.get("version") or 2),
                            occurred_at=cmt_occ,
                            source="autowonder",
                            title=str(mc.get("title") or mc_cid)[:300],
                            evidence=[cmt_ref] if cmt_ref else [],
                            data={
                                "source_id": mc_cid,
                                "scope": str(mc.get("scope") or "IN_SCOPE").upper(),
                                "merged": bool(mc.get("merged", False)),
                                "branch": str(mc.get("branch") or ("master" if mc.get("merged") else "")),
                                "delivery_confirmed": bool(mc.get("delivery_confirmed", mc.get("merged", False))),
                                "exemption_approved": bool(mc.get("exempt", False)),
                                "dialogue_data_changes": mc.get("data_changes") or [],
                                "input_version": str(mc.get("input_version") or "v2"),
                            },
                            **common_dims,
                        )
                    )

    # 3. Extract dispatches, activities, and conditionally inspect runtime trace only when evidence is missing
    for disp in dispatches:
        did = str(disp.get("dispatch_id") or disp.get("id") or "")
        if not did:
            continue
        facts.append(
            FactIn(
                kind="dispatch",
                object_id=did,
                version=1,
                occurred_at=str(disp.get("started_at") or wi_occ),
                source="autowonder",
                title=f"派发 {did}",
                dispatch_id=did,
                status=str(disp.get("state") or "UNKNOWN"),
                data={
                    "state": str(disp.get("state") or "UNKNOWN"),
                    "started_at": disp.get("started_at"),
                    "finished_at": disp.get("finished_at"),
                    "role": "business",
                },
                **common_dims,
            )
        )
        acts = client.get_dispatch_activities(did) or []
        for act in acts:
            atype = str(act.get("type") or "").strip().lower()
            if atype == "badcase":
                cause = str(act.get("cause") or _classify_failure_cause(str(act.get("symptom") or ""))).upper()
                if cause not in BADCASE_CAUSES:
                    cause = "UNKNOWN"
                facts.append(
                    FactIn(
                        kind="badcase",
                        object_id=str(act.get("issue_id") or act.get("id") or f"bc-{did}"),
                        version=1,
                        occurred_at=str(act.get("occurred_at") or wi_occ),
                        source="autowonder",
                        title=str(act.get("symptom") or f"{cause} 问题")[:300],
                        dispatch_id=did,
                        data={
                            "case_id": str(act.get("case_id") or ""),
                            "round": int(act.get("round") or 1),
                            "cause": cause,
                            "subcause": str(act.get("subcause") or ""),
                            "secondary": list(act.get("secondary") or []),
                            "symptom": str(act.get("symptom") or "")[:400],
                            "suggestion": str(act.get("suggestion") or "")[:400],
                            "owner": str(act.get("owner") or ""),
                            "state": str(act.get("state") or "OPEN").upper(),
                            "repeated": bool(act.get("repeated", False)),
                            "false_positive": bool(act.get("false_positive", False)),
                            "missing_diagnosis": bool(act.get("missing_diagnosis", False)),
                            "attempt_id": str(act.get("attempt_id") or ""),
                        },
                        **common_dims,
                    )
                )

        # Structured-first: only read trace/turn/observation if calls or attempts were missing in structured docs!
        if not has_structured_calls or not has_structured_attempts:
            trace = client.get_dispatch_runtime_trace(did) or {}
            trace_reads += 1
            for turn_ref in (trace.get("turns") or [])[:20]:
                tid = str(turn_ref.get("turn_id") or turn_ref.get("id") or "")
                if not tid:
                    continue
                turn = client.get_dispatch_turn(did, tid) or {}
                if not has_structured_calls and turn.get("request_id"):
                    facts.append(
                        FactIn(
                            kind="call",
                            object_id=f"req-{turn['request_id']}",
                            version=1,
                            occurred_at=str(turn.get("occurred_at") or wi_occ),
                            source="autowonder",
                            title=str(turn.get("model") or "model-call")[:300],
                            dispatch_id=did,
                            duration_ms=turn.get("duration_ms"),
                            data={
                                "role": "business",
                                "type": "model",
                                "provider": str(turn.get("provider") or "unknown"),
                                "request_id": str(turn["request_id"]),
                                "model": str(turn.get("model") or ""),
                                "input_tokens": turn.get("input_tokens"),
                                "output_tokens": turn.get("output_tokens"),
                                "cost": turn.get("cost"),
                                "cost_source": str(turn.get("cost_source") or ""),
                                "price_version": str(turn.get("price_version") or ""),
                                "retry": bool(turn.get("retry", False)),
                                "outcome": str(turn.get("outcome") or "SUCCESS").upper(),
                            },
                            **common_dims,
                        )
                    )
                for obs_id in (turn.get("observation_ids") or [])[:10]:
                    obs = client.get_dispatch_observation(did, str(obs_id)) or {}
                    if obs.get("tool_call_id"):
                        facts.append(
                            FactIn(
                                kind="call",
                                object_id=f"tool-{obs['tool_call_id']}",
                                version=1,
                                occurred_at=str(obs.get("occurred_at") or wi_occ),
                                source="autowonder",
                                title=str(obs.get("tool") or "tool-call")[:300],
                                dispatch_id=did,
                                duration_ms=obs.get("duration_ms"),
                                data={
                                    "role": "business",
                                    "type": "tool",
                                    "tool_call_id": str(obs["tool_call_id"]),
                                    "tool": str(obs.get("tool") or ""),
                                    "retry": bool(obs.get("retry", False)),
                                    "outcome": str(obs.get("outcome") or "SUCCESS").upper(),
                                },
                                **common_dims,
                            )
                        )

    # 4. Cross-link local QualityHub execution reports if available
    if db is not None and project_id:
        run_keys = {
            str(f.data.get("run_key") or "")
            for f in facts
            if f.kind == "attempt" and f.data.get("run_key")
        }
        if run_keys:
            runs = db.scalars(
                select(UiExecutionRun).where(
                    UiExecutionRun.project_id == project_id,
                    UiExecutionRun.run_key.in_(list(run_keys)),
                )
            ).all()
            run_map = {r.run_key: r for r in runs}
            for f in facts:
                if f.kind == "attempt":
                    rk = str(f.data.get("run_key") or "")
                    if rk in run_map and not f.data.get("report_url"):
                        f.data["report_url"] = run_map[rk].report_url or f"/ui-runs/{rk}/report"
                        if f.data["report_url"] not in f.evidence:
                            f.evidence.append(f.data["report_url"])

    # Record evaluator's own extraction overhead separately (role="evaluator")
    eval_hash = hashlib.sha256(f"{workitem_id}:{len(facts)}:{now_iso}".encode("utf-8")).hexdigest()[:12]
    facts.append(
        FactIn(
            kind="call",
            object_id=f"eval-extract-{workitem_id}-{eval_hash}",
            version=1,
            occurred_at=now_iso,
            source="qualityhub_evaluator",
            title=f"评测采集提取 {workitem_id}",
            duration_ms=0,
            data={
                "role": "evaluator",
                "type": "tool",
                "tool_call_id": f"extract-{workitem_id}-{eval_hash}",
                "tool": "autowonder_readonly_extract",
                "outcome": "SUCCESS",
            },
            **common_dims,
        )
    )

    meta = {
        "workitem_id": workitem_id,
        "extracted_facts": len(facts),
        "dispatches": len(dispatches),
        "documents": len(documents),
        "comments": len(comments),
        "trace_reads": trace_reads,
    }
    return facts, meta
