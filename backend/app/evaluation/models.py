"""SQLAlchemy persistence models for QualityHub automated agent evaluation."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models import new_id, utcnow


class EvalFact(Base):
    """Versioned structured business facts backing all evaluation metrics and timelines."""

    __tablename__ = "tp_eval_fact"
    __table_args__ = (
        UniqueConstraint("project_id", "kind", "object_id", "version", name="uq_eval_fact_obj_ver"),
        Index("idx_eval_fact_proj_kind_active", "project_id", "kind", "is_active"),
        Index("idx_eval_fact_proj_workitem", "project_id", "workitem_id"),
        Index("idx_eval_fact_proj_batch", "project_id", "batch_id"),
        Index("idx_eval_fact_proj_occurred", "project_id", "occurred_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    object_id: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    process_record_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    supersedes_id: Mapped[str | None] = mapped_column(String(32), nullable=True)

    source: Mapped[str] = mapped_column(String(64), default="agentops", nullable=False)
    title: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    workitem_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    batch_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    dispatch_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    product_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    module: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    iteration: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    requirement_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    agent: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    agent_version: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    trace_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    stage: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    action: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    occurred_date: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    evidence_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    data_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class EvalFactConflict(Base):
    """Quarantined payload when same object+version arrives with conflicting content."""

    __tablename__ = "tp_eval_fact_conflict"
    __table_args__ = (
        Index("idx_eval_conflict_proj_obj", "project_id", "kind", "object_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    object_id: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    existing_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    incoming_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    incoming_payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class EvalAnnotation(Base):
    """Immutable, append-only human review / override records (never overwritten by AI)."""

    __tablename__ = "tp_eval_annotation"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "kind",
            "object_id",
            "target_version",
            "field",
            "revision",
            name="uq_eval_annotation_rev",
        ),
        Index("idx_eval_ann_proj_obj", "project_id", "kind", "object_id", "target_version"),
        Index("idx_eval_ann_proj_created", "project_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    object_id: Mapped[str] = mapped_column(String(255), nullable=False)
    target_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    field: Mapped[str] = mapped_column(String(64), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    previous_value_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    new_value_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    operator: Mapped[str] = mapped_column(String(100), nullable=False)
    operator_source: Mapped[str] = mapped_column(String(32), default="SELF_REPORTED", nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evidence_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    supersedes_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class EvalMetricConfig(Base):
    """Per-project display config for evaluation metrics (formulas remain backend-versioned)."""

    __tablename__ = "tp_eval_metric_config"
    __table_args__ = (
        UniqueConstraint("project_id", "code", name="uq_eval_metric_cfg"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True, nullable=False
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="%", nullable=False)
    group: Mapped[str] = mapped_column(String(32), default="generation", nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    dimensions_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    target: Mapped[str] = mapped_column(String(32), default="case", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class EvalJob(Base):
    """Hosted evaluation tasks with database-backed leases, parent/child linkage, and retries."""

    __tablename__ = "tp_eval_job"
    __table_args__ = (
        Index("idx_eval_job_proj_status", "project_id", "status", "created_at"),
        Index("idx_eval_job_parent", "parent_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    parent_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True, nullable=False
    )
    workspace_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    workitem_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    scene: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    mode: Mapped[str] = mapped_column(String(32), default="recompute", nullable=False)
    trigger: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    input_version: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    collector_version: Mapped[str] = mapped_column(String(32), default="v0.2.0", nullable=False)
    rule_version: Mapped[str] = mapped_column(String(32), default="v0.2.0", nullable=False)
    cursor_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    output_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    retries: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lease_owner: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    snapshot_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class EvalSnapshot(Base):
    """Immutable snapshot anchoring cards, trends, and drill-down member lists."""

    __tablename__ = "tp_eval_snapshot"
    __table_args__ = (
        Index("idx_eval_snap_proj_created", "project_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True, nullable=False
    )
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    rule_version: Mapped[str] = mapped_column(String(32), default="v0.2.0", nullable=False)
    input_version: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    cutoff_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    fact_watermark_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    annotation_watermark_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    unfiltered_filter_id: Mapped[str] = mapped_column(String(32), default="all", nullable=False)
    frozen_fact_ids_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    frozen_annotation_ids_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class EvalSnapshotView(Base):
    """Materialized metric summary per (snapshot_id, filter_id) ensuring card/list parity."""

    __tablename__ = "tp_eval_snapshot_view"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "filter_id", name="uq_eval_snap_view"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    snapshot_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_eval_snapshot.id", ondelete="CASCADE"), index=True, nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True, nullable=False
    )
    filter_id: Mapped[str] = mapped_column(String(32), nullable=False)
    filters_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    facets_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    metrics_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    generation_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    execution_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    badcase_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    usage_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    trend_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    distribution_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    warnings_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    case_summaries_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class EvalSnapshotMember(Base):
    """Exact business object membership per (snapshot_id, filter_id, metric_code) for drill-down."""

    __tablename__ = "tp_eval_snapshot_member"
    __table_args__ = (
        Index(
            "idx_eval_member_lookup",
            "snapshot_id",
            "filter_id",
            "metric_code",
            "passed",
            "pending",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    snapshot_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_eval_snapshot.id", ondelete="CASCADE"), nullable=False
    )
    filter_id: Mapped[str] = mapped_column(String(32), nullable=False)
    metric_code: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    object_id: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    label: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    pending: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    group_label: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    workitem_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    batch_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    product_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    module: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    agent: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class EvalConnectorCursor(Base):
    """Persistent incremental collection cursor & scheduler lease per project/connector."""

    __tablename__ = "tp_eval_connector_cursor"
    __table_args__ = (
        UniqueConstraint("project_id", "connector", "workspace_id", name="uq_eval_cursor"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True, nullable=False
    )
    connector: Mapped[str] = mapped_column(String(32), nullable=False)
    workspace_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    cursor_token: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    meta_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class EvalQualitySignal(Base):
    """
    Unified quality table (质量表) for:
      1. metric_supplement  - Missing/external metric data (e.g., Feishu tag-aggregate recall, manual adoption)
      2. stage_timing       - Pluggable execution stage durations adapted per company
      3. workitem_dialogue  - Structured case/data change signals extracted from workitem user dialogue
      4. platform_review    - Human review/tagging actions performed on the platform
    All writes enter this table first and then trigger code-based or Agent-based evaluation.
    """

    __tablename__ = "tp_eval_quality_signal"
    __table_args__ = (
        UniqueConstraint("project_id", "signal_uid", name="uq_eval_quality_signal_uid"),
        Index("idx_eval_signal_proj_status", "project_id", "status", "created_at"),
        Index("idx_eval_signal_proj_wi", "project_id", "workitem_id"),
        Index("idx_eval_signal_proj_type", "project_id", "signal_type"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tp_project.id", ondelete="CASCADE"), index=True, nullable=False
    )
    signal_uid: Mapped[str] = mapped_column(String(128), nullable=False)
    signal_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="external_api", nullable=False)
    workitem_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    target_kind: Mapped[str] = mapped_column(String(32), default="workitem", nullable=False)
    target_id: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    eval_mode: Mapped[str] = mapped_column(String(16), default="code", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending_eval", nullable=False)
    operator: Mapped[str] = mapped_column(String(100), default="system", nullable=False)
    operator_source: Mapped[str] = mapped_column(String(32), default="SELF_REPORTED", nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    result_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    snapshot_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
