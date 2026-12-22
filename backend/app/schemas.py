from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Project & Metadata ----------
class ProjectCreate(BaseModel):
    project_key: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    description: str = ""


class ProjectOut(ORMModel):
    id: str
    project_key: str
    name: str
    description: str
    created_at: datetime


class VersionCreate(BaseModel):
    project_id: str
    name: str = Field(..., min_length=1, max_length=100)
    enabled: bool = True


class VersionOut(ORMModel):
    id: str
    project_id: str
    name: str
    enabled: bool
    created_at: datetime


class ModuleCreate(BaseModel):
    project_id: str
    parent_id: str | None = None
    name: str
    pos: int = 0


class ModuleOut(ORMModel):
    id: str
    project_id: str
    parent_id: str | None
    name: str
    pos: int


class RequirementCreate(BaseModel):
    project_id: str
    version_id: str | None = None
    external_id: str = ""
    title: str
    source_url: str = ""
    status: str = "ACTIVE"


class RequirementOut(ORMModel):
    id: str
    project_id: str
    version_id: str | None
    external_id: str
    title: str
    source_url: str
    status: str
    created_at: datetime


class KnowledgeBlockOut(ORMModel):
    id: str
    doc_id: str
    block_key: str
    heading_path: str
    block_type: str
    content: str
    content_hash: str
    seq_no: int


class KnowledgeDocCreate(BaseModel):
    project_key: str | None = None
    project_id: str | None = None
    requirement_id: str | None = None
    requirement_external_id: str | None = None
    title: str
    doc_version: str = "v1.0"
    markdown_content: str
    source_url: str = ""


class KnowledgeDocOut(ORMModel):
    id: str
    project_id: str
    requirement_id: str | None
    title: str
    doc_version: str
    content_hash: str
    source_url: str
    created_at: datetime
    block_count: int = 0


class KnowledgeDocDetailOut(KnowledgeDocOut):
    markdown_content: str
    blocks: list[KnowledgeBlockOut] = []


class UiAutoRepoCreate(BaseModel):
    project_id: str
    repo_key: str
    git_url: str = ""
    default_branch: str = "main"
    gitlab_project_id: str = ""
    sdk_version: str = "1.0.0"
    lint_status: str = "PASS"


class UiAutoRepoOut(ORMModel):
    id: str
    project_id: str
    repo_key: str
    git_url: str
    default_branch: str
    gitlab_project_id: str
    sdk_version: str
    lint_status: str


# ---------- Delivery Artifacts & Review ----------
class DeliveryArtifactOut(ORMModel):
    id: str
    project_id: str
    version_id: str | None
    requirement_id: str | None
    batch_id: str | None
    ui_run_id: str | None
    artifact_type: str
    render_mode: str
    title: str
    producer_name: str
    storage_key: str
    entry_url: str
    content_text: str
    summary_json: dict[str, Any]
    review_status: str
    review_note: str
    created_at: datetime


class ArtifactReviewUpdate(BaseModel):
    review_status: str = Field(..., pattern="^(PENDING|VIEWED|FLAGGED)$")
    review_note: str = ""


# ---------- Mindmap & Original Evidence ----------
class EvidenceItemOut(BaseModel):
    id: str
    doc_id: str
    doc_title: str
    doc_version: str
    block_id: str | None
    block_key: str
    heading_path: str
    quote_text: str
    quote_hash: str


class MindmapCaseNode(BaseModel):
    id: str
    case_code: str
    name: str
    priority: str
    precondition: str
    steps: list[dict[str, Any]]
    tags: list[str]
    evidence_count: int
    evidences: list[EvidenceItemOut]


class MindmapTestPointNode(BaseModel):
    id: str
    name: str
    category: str
    priority: str
    verification: str
    evidence_count: int
    evidences: list[EvidenceItemOut]
    cases: list[MindmapCaseNode]


class MindmapModuleNode(BaseModel):
    id: str
    name: str
    test_points: list[MindmapTestPointNode]


class MindmapPayloadOut(BaseModel):
    artifact_id: str
    title: str
    requirement_title: str
    producer_name: str
    total_points: int
    total_cases: int
    evidence_coverage_rate: float
    modules: list[MindmapModuleNode]


# ---------- UI Automation Runs ----------
class UiCaseExecRecordOut(ORMModel):
    id: str
    run_id: str
    case_name: str
    module_name: str
    engine_type: str
    status: str
    retry_count: int
    duration_ms: int
    error_category: str
    error_message: str
    step_snapshots: list[dict[str, Any]]
    ai_token_usage: dict[str, Any]
    replay_rel_path: str


class UiExecutionRunOut(ORMModel):
    id: str
    project_id: str
    version_id: str | None
    repo_id: str | None
    plan_id: str | None = None
    run_key: str
    pipeline_id: str
    branch: str
    plan_key: str
    run_scope: str = "FULL"
    trigger_type: str
    env_name: str
    runner_node: str
    status: str
    total_count: int
    passed_count: int
    failed_count: int
    pass_rate: float
    duration_ms: int
    report_url: str
    summary_json: dict[str, Any]
    started_at: datetime
    finished_at: datetime | None


class UiExecutionRunDetailOut(UiExecutionRunOut):
    case_records: list[UiCaseExecRecordOut] = []


class UiExecutionPlanCaseOut(ORMModel):
    id: str
    plan_id: str
    case_key: str
    case_code: str
    source_case_ref: str
    name: str
    module_name: str
    suite: str
    suite_title: str
    engine_type: str
    owner_name: str
    priority: str
    tags: list[str]
    latest_status: str
    block_category: str
    impact_level: str
    failure_category: str
    diagnosis_phenomenon: str
    diagnosis_summary: str
    diagnosis_impact: str
    diagnosis_suggestion: str
    error_message: str
    trace_id: str
    has_warning: bool
    warning_message: str
    latest_run_id: str | None
    latest_run_key: str
    latest_duration_ms: int
    latest_replay_url: str
    latest_data_file: str
    latest_executed_at: datetime | None
    execution_count: int
    pass_count: int
    fail_count: int
    seq_no: int


class UiExecutionPlanOut(ORMModel):
    id: str
    project_id: str
    version_id: str | None
    repo_id: str | None
    plan_key: str
    name: str
    description: str
    source_type: str
    source_ref: str
    branch: str
    env_name: str
    created_by: str
    tags: list[str]
    status: str
    total_cases: int
    executed_cases: int
    not_run_count: int
    running_count: int
    passed_count: int
    failed_count: int
    data_blocked_count: int
    business_issue_count: int
    script_issue_count: int
    other_failed_count: int
    warning_count: int
    run_count: int
    completion_rate: float
    pass_rate: float
    latest_run_id: str | None
    latest_run_key: str
    latest_run_at: datetime | None
    extra_meta: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class UiExecutionPlanDetailOut(UiExecutionPlanOut):
    plan_cases: list[UiExecutionPlanCaseOut] = []
    runs: list[UiExecutionRunOut] = []
    analysis: dict[str, Any] = {}


# ---------- External Ingest OpenAPI ----------
class EvidenceInput(BaseModel):
    doc_id: str
    block_key: str | None = None
    block_id: str | None = None
    quote_text: str
    quote_start: int = 0
    quote_end: int = 0


class MindmapCaseInput(BaseModel):
    case_code: str = ""
    name: str
    priority: str = "P1"
    precondition: str = ""
    steps: list[dict[str, Any]] = []
    tags: list[str] = []
    evidences: list[EvidenceInput] = []


class MindmapTestPointInput(BaseModel):
    module_name: str = "默认模块"
    name: str
    category: str = "正常场景"
    priority: str = "P1"
    verification: str = ""
    evidences: list[EvidenceInput] = []
    cases: list[MindmapCaseInput] = []


class MindmapBundleIngest(BaseModel):
    project_key: str
    version_name: str | None = None
    requirement_external_id: str | None = None
    title: str
    producer_name: str = "external-agent"
    external_task_id: str = ""
    model_name: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    duration_ms: int = 0
    trace_id: str = ""
    test_points: list[MindmapTestPointInput] = []


class GenericArtifactIngest(BaseModel):
    project_key: str
    version_name: str | None = None
    requirement_external_id: str | None = None
    artifact_type: str = "TEST_PLAN"  # TEST_PLAN / TEST_DATA / SUMMARY / HTML / MARKDOWN
    render_mode: str = "MARKDOWN"     # MARKDOWN / JSON_TABLE / HTML / ALLURE_IFRAME
    title: str
    producer_name: str = "external-agent"
    entry_url: str = ""
    content_text: str = ""
    summary_json: dict[str, Any] = {}
    external_task_id: str = ""
    model_name: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    duration_ms: int = 0
    trace_id: str = ""


class UiCaseRecordInput(BaseModel):
    case_name: str
    module_name: str = ""
    suite: str = ""
    suite_title: str = ""
    engine_type: str = "YAML"
    status: str = "PASSED"
    retry_count: int = 0
    duration_ms: int = 0
    error_category: str = ""
    error_message: str = ""
    block_category: str = ""
    impact_level: str = ""
    failure_category_code: str = ""
    diagnosis_phenomenon: str = ""
    diagnosis_summary: str = ""
    diagnosis_impact: str = ""
    diagnosis_suggestion: str = ""
    trace_id: str = ""
    has_warning: bool = False
    warning_message: str = ""
    step_snapshots: list[dict[str, Any]] = []
    ai_token_usage: dict[str, Any] = {}
    replay_rel_path: str = ""


class UiRunIngest(BaseModel):
    project_key: str
    version_name: str | None = None
    repo_key: str | None = None
    run_key: str
    report_name: str = ""
    pipeline_id: str = ""
    branch: str = "main"
    plan_key: str = "default"
    plan_name: str = ""
    run_scope: str = "FULL"
    source_ref: str = ""
    trigger_type: str = "CI"
    env_name: str = "staging"
    runner_node: str = ""
    status: str = "PASSED"
    duration_ms: int = 0
    report_url: str = ""
    summary_json: dict[str, Any] = {}
    replay_index: dict[str, Any] | None = None
    replay_data: dict[str, Any] | None = None
    history_jsonl: str | None = None
    case_records: list[UiCaseRecordInput] = []


class TelemetryEventInput(BaseModel):
    event_id: str
    project_key: str
    version_name: str | None = None
    event_name: str
    source: str = "AGENT"
    producer_name: str = ""
    trace_id: str = ""
    dimensions: dict[str, Any] = {}
    metrics: dict[str, Any] = {}
    occurred_at: datetime | None = None


class TelemetryEventOut(ORMModel):
    id: str
    event_id: str
    project_id: str
    version_id: str | None
    event_name: str
    source: str
    producer_name: str
    trace_id: str
    dimensions: dict[str, Any]
    metrics: dict[str, Any]
    occurred_at: datetime


# ---------- Metrics ----------
class MetricDefinitionIn(BaseModel):
    metric_code: str = Field(..., min_length=1, max_length=64)
    metric_name: str
    category: str = "AI_EFFICIENCY"
    agg_formula: str
    unit: str = "count"
    supported_dims: list[str] = []
    description: str = ""
    enabled: bool = True


class MetricDefinitionOut(ORMModel):
    metric_code: str
    metric_name: str
    category: str
    agg_formula: str
    unit: str
    supported_dims: list[str]
    description: str
    enabled: bool


class DashboardOverviewOut(BaseModel):
    artifact_total: int
    artifact_pending: int
    evidence_coverage_rate: float
    evidence_covered_nodes: int
    evidence_total_nodes: int
    ui_pass_rate: float
    ui_total_cases: int
    ui_failed_cases: int
    total_tokens: int
    avg_delivery_duration_ms: int
    daily_trend: list[dict[str, Any]]
    failure_categories: list[dict[str, Any]]
    recent_artifacts: list[DeliveryArtifactOut]
