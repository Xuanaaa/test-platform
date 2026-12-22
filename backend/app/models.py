from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def new_id() -> str:
    return uuid.uuid4().hex[:32]


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Cross-dialect long text: LONGTEXT on MySQL, TEXT on SQLite (for unit tests)
LongText = Text().with_variant(LONGTEXT, "mysql")


class Project(Base):
    __tablename__ = "tp_project"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Version(Base):
    __tablename__ = "tp_version"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class Module(Base):
    __tablename__ = "tp_module"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    pos: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Requirement(Base):
    __tablename__ = "tp_requirement"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_version.id", ondelete="SET NULL"), nullable=True, index=True)
    external_id: Mapped[str] = mapped_column(String(100), default="", index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_url: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class KnowledgeDoc(Base):
    __tablename__ = "tp_knowledge_doc"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    requirement_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_requirement.id", ondelete="SET NULL"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    doc_version: Mapped[str] = mapped_column(String(32), default="v1.0", nullable=False)
    markdown_content: Mapped[str] = mapped_column(LongText, default="", nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    source_url: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    blocks: Mapped[list["KnowledgeBlock"]] = relationship(
        back_populates="doc", cascade="all, delete-orphan", order_by="KnowledgeBlock.seq_no"
    )


class KnowledgeBlock(Base):
    __tablename__ = "tp_knowledge_block"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    doc_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_knowledge_doc.id", ondelete="CASCADE"), index=True)
    block_key: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    heading_path: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    block_type: Mapped[str] = mapped_column(String(32), default="PARAGRAPH", nullable=False)
    content: Mapped[str] = mapped_column(LongText, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    seq_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    doc: Mapped["KnowledgeDoc"] = relationship(back_populates="blocks")


class DeliveryBatch(Base):
    """外部 Agent 平台推送的只读交付批次（本平台不运行 Agent，仅接收上报）。"""

    __tablename__ = "tp_delivery_batch"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_version.id", ondelete="SET NULL"), nullable=True, index=True)
    requirement_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_requirement.id", ondelete="SET NULL"), nullable=True, index=True)
    source_system: Mapped[str] = mapped_column(String(100), default="external-agent", nullable=False)
    batch_type: Mapped[str] = mapped_column(String(32), default="MINDMAP", nullable=False)
    external_task_id: Mapped[str] = mapped_column(String(128), default="", index=True, nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="SUCCESS", nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    trace_id: Mapped[str] = mapped_column(String(128), default="", index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class TestPoint(Base):
    __tablename__ = "tp_ai_test_point"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    batch_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_delivery_batch.id", ondelete="CASCADE"), index=True)
    module_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_module.id", ondelete="SET NULL"), nullable=True, index=True)
    parent_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="正常场景", nullable=False)
    priority: Mapped[str] = mapped_column(String(16), default="P1", nullable=False)
    verification: Mapped[str] = mapped_column(Text, default="", nullable=False)


class FunctionalCase(Base):
    __tablename__ = "tp_functional_case"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    module_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_module.id", ondelete="SET NULL"), nullable=True, index=True)
    version_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_version.id", ondelete="SET NULL"), nullable=True, index=True)
    batch_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_delivery_batch.id", ondelete="CASCADE"), nullable=True, index=True)
    test_point_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_ai_test_point.id", ondelete="SET NULL"), nullable=True, index=True)
    case_code: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), default="P1", nullable=False)
    precondition: Mapped[str] = mapped_column(Text, default="", nullable=False)
    steps: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    ai_created: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class EvidenceRef(Base):
    __tablename__ = "tp_evidence_ref"
    __table_args__ = (Index("idx_evidence_target", "target_type", "target_id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)  # TEST_POINT / FUNCTIONAL_CASE
    target_id: Mapped[str] = mapped_column(String(32), nullable=False)
    doc_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_knowledge_doc.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_knowledge_block.id", ondelete="SET NULL"), nullable=True, index=True)
    quote_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    quote_start: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quote_end: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quote_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)


class UiAutoRepo(Base):
    __tablename__ = "tp_ui_auto_repo"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    repo_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    git_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    default_branch: Mapped[str] = mapped_column(String(100), default="main", nullable=False)
    gitlab_project_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    sdk_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    lint_status: Mapped[str] = mapped_column(String(16), default="PASS", nullable=False)


class ProcessRecord(Base):
    """统一过程活动大宽表：承载任意数字人 / AutoWonder / CI / SDK 的操作活动与可聚合数值。"""

    __tablename__ = "tp_process_record"
    __table_args__ = (
        Index("idx_proc_proj_date", "project_id", "occurred_date"),
        Index("idx_proc_proj_actor_stage", "project_id", "actor_name", "stage"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    record_uid: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    source_system: Mapped[str] = mapped_column(String(64), default="AUTOWONDER", index=True, nullable=False)
    actor_type: Mapped[str] = mapped_column(String(32), default="DIGITAL_HUMAN", index=True, nullable=False)
    actor_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    stage: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    domain_module: Mapped[str] = mapped_column(String(120), default="default", index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="SUCCESS", index=True, nullable=False)
    summary: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    duration_ms: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    passed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    adopted_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    trace_id: Mapped[str] = mapped_column(String(128), default="", index=True, nullable=False)
    external_ref_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    extra_dims: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    extra_metrics: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    raw_payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)
    occurred_date: Mapped[str] = mapped_column(String(10), index=True, nullable=False)


class UiAutoCase(Base):
    __tablename__ = "tp_ui_auto_case"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    repo_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_ui_auto_repo.id", ondelete="CASCADE"), index=True)
    module_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_module.id", ondelete="SET NULL"), nullable=True)
    case_key: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    engine_type: Mapped[str] = mapped_column(String(16), default="YAML", nullable=False)  # YAML / PW
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    owner_name: Mapped[str] = mapped_column(String(64), default="", nullable=False)


class UiExecutionPlan(Base):
    """UI 自动化执行计划：代表一次完整的目标测试范围（如 170 条用例），可关联多次执行记录并按最后一次结果实时汇总达成度。"""

    __tablename__ = "tp_ui_execution_plan"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_version.id", ondelete="SET NULL"), nullable=True, index=True)
    repo_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_ui_auto_repo.id", ondelete="SET NULL"), nullable=True, index=True)
    plan_key: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), default="MANUAL_CASES", nullable=False)
    source_ref: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    branch: Mapped[str] = mapped_column(String(100), default="main", nullable=False)
    env_name: Mapped[str] = mapped_column(String(64), default="staging", nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), default="automation-repo", nullable=False)
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="IN_PROGRESS", nullable=False)

    # Latest-run aggregated rollup metrics across all planned cases
    total_cases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    executed_cases: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    not_run_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    running_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    passed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    data_blocked_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    business_issue_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    script_issue_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    other_failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    warning_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    run_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    pass_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)

    latest_run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    latest_run_key: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    latest_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    extra_meta: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    plan_cases: Mapped[list["UiExecutionPlanCase"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", order_by="UiExecutionPlanCase.seq_no"
    )
    runs: Mapped[list["UiExecutionRun"]] = relationship(
        back_populates="plan", order_by="UiExecutionRun.started_at.desc()"
    )


class UiExecutionPlanCase(Base):
    """执行计划下的每条预期自动化用例，持久化并实时刷新其最后一次执行记录的结果与归因阻塞分类。"""

    __tablename__ = "tp_ui_execution_plan_case"
    __table_args__ = (Index("idx_plan_case_lookup", "plan_id", "case_key"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    plan_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_ui_execution_plan.id", ondelete="CASCADE"), index=True)
    case_key: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    case_code: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    source_case_ref: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    module_name: Mapped[str] = mapped_column(String(120), default="default", nullable=False)
    suite: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    suite_title: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    engine_type: Mapped[str] = mapped_column(String(16), default="PW", nullable=False)
    owner_name: Mapped[str] = mapped_column(String(64), default="qa-team", nullable=False)
    priority: Mapped[str] = mapped_column(String(16), default="P1", nullable=False)
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    # Latest execution rollup for this planned case
    latest_status: Mapped[str] = mapped_column(String(32), default="NOT_RUN", index=True, nullable=False)
    block_category: Mapped[str] = mapped_column(String(32), default="", index=True, nullable=False)
    impact_level: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    failure_category: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    diagnosis_phenomenon: Mapped[str] = mapped_column(Text, default="", nullable=False)
    diagnosis_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    diagnosis_impact: Mapped[str] = mapped_column(Text, default="", nullable=False)
    diagnosis_suggestion: Mapped[str] = mapped_column(Text, default="", nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    trace_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    has_warning: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    warning_message: Mapped[str] = mapped_column(Text, default="", nullable=False)

    latest_run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    latest_run_key: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    latest_duration_ms: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    latest_replay_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    latest_data_file: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    latest_executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    execution_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pass_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fail_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    seq_no: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    plan: Mapped["UiExecutionPlan"] = relationship(back_populates="plan_cases")


class UiExecutionRun(Base):
    __tablename__ = "tp_ui_execution_run"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_version.id", ondelete="SET NULL"), nullable=True, index=True)
    repo_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_ui_auto_repo.id", ondelete="SET NULL"), nullable=True, index=True)
    plan_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_ui_execution_plan.id", ondelete="SET NULL"), nullable=True, index=True)
    run_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    pipeline_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    branch: Mapped[str] = mapped_column(String(100), default="main", nullable=False)
    plan_key: Mapped[str] = mapped_column(String(120), default="default", index=True, nullable=False)
    run_scope: Mapped[str] = mapped_column(String(32), default="FULL", nullable=False)  # FULL / PARTIAL / DEBUG / RETRY
    trigger_type: Mapped[str] = mapped_column(String(32), default="CI", nullable=False)
    env_name: Mapped[str] = mapped_column(String(64), default="staging", nullable=False)
    runner_node: Mapped[str] = mapped_column(String(100), default="ubuntu-4c8g-e2e-runner", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PASSED", nullable=False)
    total_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    passed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pass_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    duration_ms: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    report_url: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    summary_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    plan: Mapped["UiExecutionPlan | None"] = relationship(back_populates="runs")
    case_records: Mapped[list["UiCaseExecRecord"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class UiCaseExecRecord(Base):
    __tablename__ = "tp_ui_case_exec_record"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_ui_execution_run.id", ondelete="CASCADE"), index=True)
    ui_case_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_ui_auto_case.id", ondelete="SET NULL"), nullable=True, index=True)
    case_name: Mapped[str] = mapped_column(String(255), nullable=False)
    module_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    engine_type: Mapped[str] = mapped_column(String(16), default="YAML", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PASSED", nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    error_category: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    step_snapshots: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    ai_token_usage: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    replay_rel_path: Mapped[str] = mapped_column(String(500), default="", nullable=False)

    run: Mapped["UiExecutionRun"] = relationship(back_populates="case_records")


class DeliveryArtifact(Base):
    __tablename__ = "tp_delivery_artifact"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_version.id", ondelete="SET NULL"), nullable=True, index=True)
    requirement_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_requirement.id", ondelete="SET NULL"), nullable=True, index=True)
    batch_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_delivery_batch.id", ondelete="SET NULL"), nullable=True, index=True)
    ui_run_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_ui_execution_run.id", ondelete="SET NULL"), nullable=True, index=True)
    artifact_type: Mapped[str] = mapped_column(String(32), default="MARKDOWN", index=True, nullable=False)
    render_mode: Mapped[str] = mapped_column(String(32), default="MARKDOWN", nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    producer_name: Mapped[str] = mapped_column(String(120), default="external-agent", nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    entry_url: Mapped[str] = mapped_column(String(1000), default="", nullable=False)
    content_text: Mapped[str] = mapped_column(LongText, default="", nullable=False)
    summary_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    review_status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)  # PENDING/VIEWED/FLAGGED
    review_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class TelemetryEvent(Base):
    __tablename__ = "tp_telemetry_event"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    event_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_version.id", ondelete="SET NULL"), nullable=True, index=True)
    event_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="AGENT", index=True, nullable=False)  # AGENT/SDK/CI/WEB
    producer_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    trace_id: Mapped[str] = mapped_column(String(128), default="", index=True, nullable=False)
    dimensions: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)


class MetricDefinition(Base):
    __tablename__ = "tp_metric_definition"

    metric_code: Mapped[str] = mapped_column(String(64), primary_key=True)
    metric_name: Mapped[str] = mapped_column(String(128), nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="AI_EFFICIENCY", nullable=False)
    agg_formula: Mapped[str] = mapped_column(String(500), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="count", nullable=False)
    supported_dims: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class MetricAggregate(Base):
    __tablename__ = "tp_metric_aggregate"
    __table_args__ = (
        Index("idx_metric_agg_lookup", "metric_code", "project_id", "granularity", "period_key"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    metric_code: Mapped[str] = mapped_column(String(64), ForeignKey("tp_metric_definition.metric_code", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tp_version.id", ondelete="SET NULL"), nullable=True, index=True)
    granularity: Mapped[str] = mapped_column(String(16), default="DAY", nullable=False)  # DAY/WEEK/VERSION
    period_key: Mapped[str] = mapped_column(String(32), nullable=False)
    dimensions: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    metric_value: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=Decimal("0"), nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class ConfigVariable(Base):
    __tablename__ = "tp_config_variable"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True
    )  # NULL = global
    var_key: Mapped[str] = mapped_column(String(128))
    encrypted_value: Mapped[str | None] = mapped_column(LongText)
    visibility: Mapped[str] = mapped_column(String(20))
    variable_type: Mapped[str] = mapped_column(String(8))
    protected: Mapped[bool] = mapped_column(Boolean)
    expand: Mapped[bool] = mapped_column(Boolean)
    required: Mapped[bool] = mapped_column(Boolean)
    description: Mapped[str] = mapped_column(String(300))
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    targets: Mapped[list["ConfigTarget"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin"
    )
    __mapper_args__ = {"version_id_col": revision}


class ConfigTarget(Base):
    """One slot per target prevents overlapping shared definitions, including concurrent writes."""
    __tablename__ = "tp_config_target"

    # Includes the non-null owner (* or project ID) so MySQL enforces global uniqueness too.
    slot: Mapped[str] = mapped_column(String(161).with_variant(
        String(161, collation="utf8mb4_bin"), "mysql"
    ), primary_key=True)
    env_name: Mapped[str] = mapped_column(String(64).with_variant(
        String(64, collation="utf8mb4_bin"), "mysql"
    ), primary_key=True)
    variable_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_config_variable.id", ondelete="CASCADE"), index=True
    )


class ConfigToken(Base):
    __tablename__ = "tp_config_token"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True
    )
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    purpose: Mapped[str] = mapped_column(String(12))
    env_name: Mapped[str] = mapped_column(String(64))
    protected: Mapped[bool] = mapped_column(Boolean)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class ConfigGitlab(Base):
    """Explicit trust binding, independent of the public UI repository metadata."""
    __tablename__ = "tp_config_gitlab"

    gitlab_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    env_name: Mapped[str] = mapped_column(String(64).with_variant(
        String(64, collation="utf8mb4_bin"), "mysql"
    ), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True
    )
    protected_only: Mapped[bool] = mapped_column(Boolean, default=True)
