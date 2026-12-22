"""Shared constants, schemas, and validation helpers for QualityHub evaluation."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any
from urllib.parse import parse_qsl, urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

RULE_VERSION = "v0.2.0"
COLLECTOR_VERSION = "v0.2.0"

BADCASE_CAUSES: tuple[str, ...] = (
    "CASE",
    "KNOWLEDGE",
    "DATA",
    "ENV",
    "MATCH",
    "SCRIPT",
    "SDK",
    "HEAL",
    "DIAGNOSIS",
    "PRODUCT",
    "UNKNOWN",
)

BADCASE_CAUSE_LABELS: dict[str, str] = {
    "CASE": "上游手工用例问题",
    "KNOWLEDGE": "业务知识问题",
    "DATA": "测试数据问题",
    "ENV": "环境与配置问题",
    "MATCH": "历史脚本匹配问题",
    "SCRIPT": "脚本生成问题",
    "SDK": "执行框架问题",
    "HEAL": "自愈问题",
    "DIAGNOSIS": "归因及告警问题",
    "PRODUCT": "产品问题",
    "UNKNOWN": "证据不足或待核验",
}

FACT_KINDS: tuple[str, ...] = (
    "workitem",
    "dispatch",
    "scope",
    "case",
    "problem",
    "release",
    "attempt",
    "delivery",
    "product",
    "requirement",
    "alert",
    "defect",
    "badcase",
    "call",
    "ledger",
    "stage_span",
    "feishu_tag_metric",
    "manual_gen_output",
    "dialogue_change",
)

WORKITEM_TASK_TYPES: tuple[str, ...] = (
    "case_gen",
    "case_exec",
    "manual_gen",
)

WORKITEM_TASK_TYPE_LABELS: dict[str, str] = {
    "case_gen": "用例生成任务",
    "case_exec": "用例执行任务",
    "manual_gen": "手工用例生成任务",
}

SIGNAL_TYPES: tuple[str, ...] = (
    "metric_supplement",
    "stage_timing",
    "workitem_dialogue",
    "platform_review",
)

ALLOWED_EVAL_STATES: tuple[str, ...] = (
    "已评估",
    "待复核",
    "已人工确认",
    "已修正归因",
    "已标误判待重算",
)

ALLOWED_DRILLDOWN_TARGETS: tuple[str, ...] = (
    "case",
    "delivery",
    "product",
    "requirement",
    "alert",
    "defect",
    "timeline",
)

ALLOWED_ANNOTATION_RULES: dict[tuple[str, str], str] = {
    ("badcase", "cause"): "cause",
    ("delivery", "correct"): "bool",
    ("attempt", "false_positive"): "bool",
    ("case", "false_positive"): "bool",
    ("case", "exempt"): "bool",
    ("alert", "verdict"): "verdict",
    ("defect", "recallable"): "bool",
    ("workitem", "eval_state"): "eval_state",
    ("workitem", "cause"): "cause",
    ("workitem", "misjudged"): "bool",
}

DEFAULT_METRIC_DEFINITIONS: list[dict[str, Any]] = [
    {
        "code": "first_pass",
        "name": "首次运行通过率",
        "unit": "%",
        "group": "generation",
        "position": 1,
        "dimensions": [
            "project_id",
            "product_id",
            "module",
            "iteration",
            "requirement_id",
            "workitem_id",
            "batch_id",
            "agent",
        ],
        "target": "case",
        "enabled": True,
    },
    {
        "code": "second_pass",
        "name": "二次运行通过率",
        "unit": "%",
        "group": "generation",
        "position": 2,
        "dimensions": [
            "project_id",
            "product_id",
            "module",
            "iteration",
            "requirement_id",
            "workitem_id",
            "batch_id",
            "agent",
        ],
        "target": "case",
        "enabled": True,
    },
    {
        "code": "conversion",
        "name": "用例自动化转化率",
        "unit": "%",
        "group": "generation",
        "position": 3,
        "dimensions": [
            "project_id",
            "product_id",
            "module",
            "iteration",
            "requirement_id",
            "workitem_id",
            "batch_id",
            "agent",
        ],
        "target": "case",
        "enabled": True,
    },
    {
        "code": "merged_rate",
        "name": "实际合入确认率",
        "unit": "%",
        "group": "generation",
        "position": 4,
        "dimensions": [
            "project_id",
            "product_id",
            "module",
            "iteration",
            "requirement_id",
            "workitem_id",
            "batch_id",
            "agent",
        ],
        "target": "case",
        "enabled": True,
    },
    {
        "code": "case_accuracy",
        "name": "用例准确率",
        "unit": "%",
        "group": "generation",
        "position": 5,
        "dimensions": [
            "project_id",
            "product_id",
            "module",
            "iteration",
            "requirement_id",
            "workitem_id",
            "batch_id",
            "agent",
        ],
        "target": "delivery",
        "enabled": True,
    },
    {
        "code": "review_coverage",
        "name": "用例抽检覆盖率",
        "unit": "%",
        "group": "generation",
        "position": 6,
        "dimensions": [
            "project_id",
            "product_id",
            "module",
            "iteration",
            "requirement_id",
            "workitem_id",
            "batch_id",
            "agent",
        ],
        "target": "delivery",
        "enabled": True,
    },
    {
        "code": "product_coverage",
        "name": "产品覆盖率",
        "unit": "%",
        "group": "execution",
        "position": 7,
        "dimensions": ["project_id", "product_id"],
        "target": "product",
        "enabled": True,
    },
    {
        "code": "core_requirement_online",
        "name": "核心需求线上化率",
        "unit": "%",
        "group": "execution",
        "position": 8,
        "dimensions": ["project_id", "product_id", "module", "iteration", "requirement_id"],
        "target": "requirement",
        "enabled": True,
    },
    {
        "code": "alert_precision",
        "name": "告警准确率",
        "unit": "%",
        "group": "execution",
        "position": 9,
        "dimensions": [
            "project_id",
            "product_id",
            "module",
            "iteration",
            "requirement_id",
            "workitem_id",
            "batch_id",
            "agent",
        ],
        "target": "alert",
        "enabled": True,
    },
    {
        "code": "alert_review_coverage",
        "name": "告警人工判定覆盖率",
        "unit": "%",
        "group": "execution",
        "position": 10,
        "dimensions": [
            "project_id",
            "product_id",
            "module",
            "iteration",
            "requirement_id",
            "workitem_id",
            "batch_id",
            "agent",
        ],
        "target": "alert",
        "enabled": True,
    },
    {
        "code": "bug_recall",
        "name": "自动化召回率",
        "unit": "%",
        "group": "execution",
        "position": 11,
        "dimensions": ["project_id", "product_id", "module", "iteration", "requirement_id"],
        "target": "defect",
        "enabled": True,
    },
    {
        "code": "manual_bug_recallable",
        "name": "自动化可召回率",
        "unit": "%",
        "group": "execution",
        "position": 12,
        "dimensions": ["project_id", "product_id", "module", "iteration", "requirement_id"],
        "target": "defect",
        "enabled": True,
    },
]

_SECRET_QUERY_KEY_RE = re.compile(
    r"(token|secret|key|sig|signature|auth|password|passwd|credential|cookie|session)",
    re.I,
)
_FORBIDDEN_DATA_KEYS = frozenset(
    {
        "raw_conversation",
        "full_conversation",
        "raw_prompt",
        "system_prompt",
        "api_key",
        "access_token",
        "refresh_token",
        "authorization",
        "password",
        "secret",
        "cookie",
    }
)
_EVIDENCE_ID_RE = re.compile(r"^[A-Za-z0-9._:/@#\-]{1,256}$")


def parse_iso_utc(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value
    raw = str(value).strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def format_iso_utc(value: datetime | str | None) -> str | None:
    if value is None:
        return None
    dt = parse_iso_utc(value)
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def sanitize_evidence_ref(ref: str) -> str:
    text = str(ref or "").strip()
    if not text:
        raise ValueError("证据引用不能为空")
    if text.startswith("http://") or text.startswith("https://"):
        parsed = urlparse(text)
        if parsed.scheme != "https":
            # Allow loopback http only for local report links; disallow credentials in URL
            if parsed.hostname not in ("127.0.0.1", "localhost"):
                raise ValueError(f"外部证据链接必须使用 https: {text}")
        if parsed.username or parsed.password:
            raise ValueError("证据链接不允许包含凭据信息")
        for k, _ in parse_qsl(parsed.query, keep_blank_values=True):
            if _SECRET_QUERY_KEY_RE.search(k):
                raise ValueError(f"证据链接不允许携带敏感查询参数: {k}")
        return text
    if text.startswith("/reports/") or text.startswith("/ui-runs/") or text.startswith("/storage/"):
        parsed = urlparse(text)
        for k, _ in parse_qsl(parsed.query, keep_blank_values=True):
            if _SECRET_QUERY_KEY_RE.search(k):
                raise ValueError(f"证据链接不允许携带敏感查询参数: {k}")
        return text
    if _EVIDENCE_ID_RE.match(text):
        return text
    raise ValueError(f"不支持或不安全的证据引用格式: {text[:80]}")


def sanitize_fact_data(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("data 必须为 JSON 对象")
    cleaned: dict[str, Any] = {}
    for k, v in data.items():
        if str(k).strip().lower() in _FORBIDDEN_DATA_KEYS:
            raise ValueError(f"禁止写入原始对话或敏感字段: {k}")
        cleaned[str(k)] = v
    return cleaned


def validate_annotation_value(kind: str, field: str, value: Any) -> Any:
    rule = ALLOWED_ANNOTATION_RULES.get((kind, field))
    if not rule:
        raise ValueError(f"不支持对 {kind}.{field} 进行人工标注")
    if rule == "cause":
        s = str(value or "").strip().upper()
        if s not in BADCASE_CAUSES:
            raise ValueError(f"无效的 Badcase 主因分类: {value}")
        return s
    if rule == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{kind}.{field} 的标注值必须为布尔类型")
        return value
    if rule == "verdict":
        s = str(value or "").strip().upper()
        if s not in ("TRUE", "FALSE", "PENDING"):
            raise ValueError(f"告警判定必须为 TRUE / FALSE / PENDING，收到: {value}")
        return s
    if rule == "eval_state":
        s = str(value or "").strip()
        if s not in ALLOWED_EVAL_STATES:
            raise ValueError(f"无效的工单评估状态: {value}")
        return s
    raise ValueError(f"未知标注规则: {rule}")


def fact_content_hash(fact: dict[str, Any]) -> str:
    canonical = json.dumps(fact, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class FactIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: str
    object_id: str = Field(..., min_length=1, max_length=255)
    version: int = Field(default=1, ge=1)
    occurred_at: str
    source: str = Field(default="agentops", max_length=64)
    title: str = Field(default="", max_length=300)
    workspace_id: str = Field(default="", max_length=128)
    workitem_id: str = Field(default="", max_length=128)
    batch_id: str = Field(default="", max_length=128)
    dispatch_id: str = Field(default="", max_length=128)
    product_id: str = Field(default="", max_length=128)
    module: str = Field(default="", max_length=128)
    iteration: str = Field(default="", max_length=128)
    requirement_id: str = Field(default="", max_length=128)
    agent: str = Field(default="", max_length=128)
    agent_version: str = Field(default="", max_length=64)
    trace_id: str = Field(default="", max_length=128)
    stage: str = Field(default="", max_length=64)
    action: str = Field(default="", max_length=64)
    status: str = Field(default="", max_length=64)
    duration_ms: int | None = None
    evidence: list[str] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("kind")
    @classmethod
    def check_kind(cls, v: str) -> str:
        s = (v or "").strip().lower()
        if s not in FACT_KINDS:
            raise ValueError(f"不支持的业务事实类型: {v}")
        return s

    @field_validator("occurred_at")
    @classmethod
    def check_occurred_at(cls, v: str) -> str:
        dt = parse_iso_utc(v)
        if dt is None:
            raise ValueError("occurred_at 必须为合法 ISO 时间格式")
        return format_iso_utc(dt) or v

    @field_validator("evidence")
    @classmethod
    def check_evidence(cls, v: list[str]) -> list[str]:
        return [sanitize_evidence_ref(item) for item in (v or [])]

    @field_validator("data")
    @classmethod
    def check_data(cls, v: dict[str, Any]) -> dict[str, Any]:
        return sanitize_fact_data(v)

    def to_fact_dict(self) -> dict[str, Any]:
        return self.model_dump()


class AnnotationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    object_id: str = Field(..., min_length=1, max_length=255)
    version: int = Field(default=1, ge=1)
    field: str = Field(..., min_length=1, max_length=64)
    value: Any
    operator: str = Field(default="匿名审核人", min_length=1, max_length=100)
    reason: str = Field(default="", max_length=1000)
    evidence: list[str] = Field(default_factory=list)
    expected_revision: int = Field(default=0, ge=0)

    @field_validator("kind")
    @classmethod
    def check_kind(cls, v: str) -> str:
        s = (v or "").strip().lower()
        if s not in FACT_KINDS:
            raise ValueError(f"不支持的对象类型: {v}")
        return s

    @field_validator("evidence")
    @classmethod
    def check_evidence(cls, v: list[str]) -> list[str]:
        return [sanitize_evidence_ref(item) for item in (v or [])]


class MetricConfigItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    unit: str = Field(default="%", max_length=32)
    group: str = Field(default="generation", max_length=32)
    position: int = Field(default=1, ge=1, le=999)
    dimensions: list[str] = Field(default_factory=list)
    target: str = Field(default="case", max_length=32)
    enabled: bool = True

    @field_validator("group")
    @classmethod
    def check_group(cls, v: str) -> str:
        if v not in ("generation", "execution"):
            raise ValueError("指标分组仅支持 generation 或 execution")
        return v

    @field_validator("target")
    @classmethod
    def check_target(cls, v: str) -> str:
        if v not in ALLOWED_DRILLDOWN_TARGETS:
            raise ValueError(f"不支持的下钻目标: {v}")
        return v


class EvalJobCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str = Field(default="recompute")
    workitem_id: str | None = Field(default=None, max_length=128)
    workspace_id: str | None = Field(default=None, max_length=128)
    scene: str | None = Field(default=None, max_length=64)

    @field_validator("mode")
    @classmethod
    def check_mode(cls, v: str) -> str:
        if v not in ("scan", "collect", "recompute", "evaluate_signals"):
            raise ValueError("任务模式仅支持 scan / collect / recompute / evaluate_signals")
        return v


class QualitySignalItemIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    signal_uid: str | None = Field(default=None, max_length=128)
    signal_type: str = Field(..., min_length=1, max_length=40)
    source: str = Field(default="external_api", max_length=64)
    workitem_id: str = Field(default="", max_length=128)
    target_kind: str = Field(default="workitem", max_length=32)
    target_id: str = Field(default="", max_length=255)
    occurred_at: str | None = None
    operator: str = Field(default="system", max_length=100)
    reason: str = Field(default="", max_length=1000)
    evidence: list[str] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("signal_type")
    @classmethod
    def check_signal_type(cls, v: str) -> str:
        s = (v or "").strip().lower()
        if s not in SIGNAL_TYPES:
            raise ValueError(f"不支持的质量信号类型: {v}，仅支持 {', '.join(SIGNAL_TYPES)}")
        return s

    @field_validator("evidence")
    @classmethod
    def check_evidence(cls, v: list[str]) -> list[str]:
        return [sanitize_evidence_ref(item) for item in (v or [])]

    @field_validator("payload")
    @classmethod
    def check_payload(cls, v: dict[str, Any]) -> dict[str, Any]:
        return sanitize_fact_data(v)


class QualitySignalIngestIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    project_id: str | None = None
    project_key: str | None = None
    eval_mode: str = Field(default="code")
    auto_evaluate: bool = True
    signals: list[QualitySignalItemIn] = Field(default_factory=list, min_length=1)

    @field_validator("eval_mode")
    @classmethod
    def check_eval_mode(cls, v: str) -> str:
        s = (v or "code").strip().lower()
        if s not in ("code", "agent"):
            raise ValueError("eval_mode 仅支持 code 或 agent")
        return s


class EvaluationIngestIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    project_id: str | None = None
    project_key: str | None = None
    facts: list[FactIn] = Field(default_factory=list)
    recompute: bool = True
    cutoff: str | None = None
    external_metrics: dict[str, Any] | None = None
