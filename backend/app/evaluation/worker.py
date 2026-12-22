"""Hosted background evaluation worker with DB-backed leases, parent/child jobs, and resumable cursors."""

from __future__ import annotations

from datetime import timedelta
import os
import socket
import time
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.evaluation.connectors import (
    AutoWonderConnector,
    FeishuProjectConnector,
    ReadOnlyAutoWonderClient,
    extract_facts_from_autowonder_workitem,
)
from app.evaluation.models import EvalConnectorCursor, EvalJob
from app.evaluation.signals import evaluate_quality_signals
from app.evaluation.storage import ingest_facts, publish_snapshot
from app.evaluation.types import COLLECTOR_VERSION, RULE_VERSION, format_iso_utc, utcnow_naive

LEASE_TTL_SECONDS = 120


def create_eval_job(
    db: Session,
    *,
    project_id: str,
    mode: str,
    trigger: str = "manual",
    workitem_id: str = "",
    workspace_id: str = "",
    scene: str = "",
    parent_id: str | None = None,
) -> EvalJob:
    job = EvalJob(
        parent_id=parent_id,
        project_id=project_id,
        workspace_id=workspace_id or "",
        workitem_id=workitem_id or "",
        scene=scene or "",
        mode=mode,
        trigger=trigger,
        status="queued",
        progress=0,
        collector_version=COLLECTOR_VERSION,
        rule_version=RULE_VERSION,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def cancel_eval_job(db: Session, project_id: str, job_id: str) -> EvalJob | None:
    """Cancel ONLY the evaluation job — never touches or cancels any business AgentOps task."""
    job = db.scalar(
        select(EvalJob).where(EvalJob.id == job_id, EvalJob.project_id == project_id)
    )
    if job is None:
        return None
    if job.status in ("queued", "running"):
        job.status = "canceled"
        job.finished_at = utcnow_naive()
        job.error = "已由用户取消评测任务（不影响业务工单执行）"
        db.commit()
        db.refresh(job)
    return job


def _get_or_create_cursor(
    db: Session, project_id: str, connector: str, workspace_id: str
) -> EvalConnectorCursor:
    row = db.scalar(
        select(EvalConnectorCursor).where(
            EvalConnectorCursor.project_id == project_id,
            EvalConnectorCursor.connector == connector,
            EvalConnectorCursor.workspace_id == workspace_id,
        )
    )
    if row is None:
        row = EvalConnectorCursor(
            project_id=project_id,
            connector=connector,
            workspace_id=workspace_id,
            cursor_token="",
        )
        db.add(row)
        db.flush()
    return row


def execute_job(
    db: Session,
    job_id: str,
    *,
    autowonder_client: ReadOnlyAutoWonderClient | None = None,
    feishu_connector: FeishuProjectConnector | None = None,
    worker_id: str | None = None,
) -> EvalJob:
    """
    Execute one queued evaluation job with lease acquisition, resumable pagination,
    isolated error handling (previous published snapshot stays intact on failure).
    """
    job = db.get(EvalJob, job_id)
    if job is None:
        raise ValueError(f"评测任务不存在: {job_id}")
    if job.status in ("succeeded", "canceled"):
        return job

    owner = worker_id or f"{socket.gethostname()}:{os.getpid()}"
    now = utcnow_naive()
    job.status = "running"
    job.started_at = job.started_at or now
    job.lease_owner = owner
    job.lease_expires_at = now + timedelta(seconds=LEASE_TTL_SECONDS)
    job.progress = 10
    db.commit()

    aw = autowonder_client or AutoWonderConnector()
    fs = feishu_connector or FeishuProjectConnector()

    try:
        if job.mode == "recompute":
            job.progress = 50
            db.commit()
            snap = publish_snapshot(db, job.project_id, job_id=job.id)
            job.snapshot_id = snap.id
            job.input_version = snap.input_version
            job.progress = 100
            job.status = "succeeded"
            job.finished_at = utcnow_naive()
            job.output_json = {
                **(job.output_json or {}),
                "snapshot_id": snap.id,
                "mode": "recompute",
            }
            db.commit()
            db.refresh(job)
            return job

        if job.mode == "evaluate_signals":
            job.progress = 40
            db.commit()
            sig_ids = (job.output_json or {}).get("signal_ids")
            eval_mode = str((job.output_json or {}).get("eval_mode") or "code")
            res = evaluate_quality_signals(
                db,
                job.project_id,
                signal_ids=sig_ids if isinstance(sig_ids, list) else None,
                eval_mode=eval_mode,
                job_id=job.id,
            )
            job.snapshot_id = res.get("snapshot_id")
            job.progress = 100
            job.status = "partial" if res.get("failed") else "succeeded"
            job.finished_at = utcnow_naive()
            job.output_json = {**(job.output_json or {}), **res}
            db.commit()
            db.refresh(job)
            return job

        if job.mode == "collect":
            if not job.workitem_id:
                raise ValueError("单工单采集模式必须提供 workitem_id")
            if autowonder_client is None and not getattr(aw, "configured", False):
                raise RuntimeError(
                    "AutoWonder / AgentOps 只读采集地址尚未配置，无法拉取远端工单（已保留历史快照）"
                )
            job.progress = 30
            db.commit()
            facts, meta = extract_facts_from_autowonder_workitem(
                aw,
                job.workitem_id,
                db=db,
                project_id=job.project_id,
            )
            job.progress = 65
            db.commit()
            ingest_res = ingest_facts(db, job.project_id, facts)

            # Optional Feishu sync if configured
            feishu_count = 0
            if fs.configured:
                fs_facts = fs.fetch_process_defects(
                    project_id=job.project_id,
                    cutoff_iso=format_iso_utc(utcnow_naive()) or "",
                )
                if fs_facts:
                    ingest_facts(db, job.project_id, fs_facts)
                    feishu_count = len(fs_facts)

            snap = publish_snapshot(db, job.project_id, job_id=job.id)
            job.snapshot_id = snap.id
            job.input_version = snap.input_version
            job.progress = 100
            job.status = "partial" if ingest_res["conflicts"] else "succeeded"
            job.finished_at = utcnow_naive()
            job.output_json = {
                **meta,
                "ingest": ingest_res,
                "feishu_facts": feishu_count,
                "snapshot_id": snap.id,
            }
            db.commit()
            db.refresh(job)
            return job

        if job.mode == "scan":
            if autowonder_client is None and not getattr(aw, "configured", False):
                # If no remote AutoWonder configured, gracefully recompute local ingested facts
                snap = publish_snapshot(db, job.project_id, job_id=job.id)
                job.snapshot_id = snap.id
                job.input_version = snap.input_version
                job.progress = 100
                job.status = "partial"
                job.finished_at = utcnow_naive()
                job.output_json = {
                    "snapshot_id": snap.id,
                    "warning": "未配置远端 AutoWonder / AgentOps 只读服务，仅基于已有事实重算快照",
                    "child_jobs": [],
                }
                db.commit()
                db.refresh(job)
                return job

            cursor_row = _get_or_create_cursor(db, job.project_id, "autowonder", job.workspace_id)
            next_cursor = cursor_row.cursor_token or ""
            updated_since = (
                format_iso_utc(cursor_row.last_synced_at - timedelta(minutes=5))
                if cursor_row.last_synced_at
                else ""
            )

            discovered_ids: list[str] = []
            pages = 0
            while True:
                page_res = aw.list_workitems(
                    workspace_id=job.workspace_id,
                    cursor=next_cursor,
                    updated_since=updated_since or "",
                    page_size=50,
                ) or {}
                items = page_res.get("items") or []
                for item in items:
                    # Include ALL states: completed, failed, canceled, waiting_human, running!
                    wid = str(item.get("workitem_id") or item.get("id") or "").strip()
                    if wid:
                        discovered_ids.append(wid)
                pages += 1
                next_cursor = str(page_res.get("next_cursor") or "")
                # Commit cursor atomically with each page so failed pages are never skipped!
                cursor_row.cursor_token = next_cursor
                job.cursor_json = {"pages": pages, "next_cursor": next_cursor, "discovered": len(discovered_ids)}
                job.progress = min(50, 10 + pages * 10)
                db.commit()
                if not next_cursor or pages >= 100:
                    break

            child_results: list[dict[str, Any]] = []
            failed_children = 0
            total_w = max(1, len(discovered_ids))
            for idx, wid in enumerate(discovered_ids, start=1):
                child = create_eval_job(
                    db,
                    project_id=job.project_id,
                    mode="collect",
                    trigger=job.trigger,
                    workitem_id=wid,
                    workspace_id=job.workspace_id,
                    parent_id=job.id,
                )
                child = execute_job(
                    db,
                    child.id,
                    autowonder_client=aw,
                    feishu_connector=fs,
                    worker_id=owner,
                )
                if child.status == "failed":
                    failed_children += 1
                child_results.append({"job_id": child.id, "workitem_id": wid, "status": child.status})
                job.progress = min(90, 50 + int(idx / total_w * 40))
                db.commit()

            # Sync Feishu defects if configured (non-blocking if unconfigured)
            feishu_count = 0
            if fs.configured:
                fs_facts = fs.fetch_process_defects(
                    project_id=job.project_id,
                    cutoff_iso=format_iso_utc(utcnow_naive()) or "",
                )
                if fs_facts:
                    ingest_facts(db, job.project_id, fs_facts)
                    feishu_count = len(fs_facts)

            snap = publish_snapshot(db, job.project_id, job_id=job.id)
            cursor_row.last_synced_at = utcnow_naive()
            cursor_row.cursor_token = ""
            job.snapshot_id = snap.id
            job.input_version = snap.input_version
            job.progress = 100
            job.status = "partial" if failed_children > 0 else "succeeded"
            job.finished_at = utcnow_naive()
            job.output_json = {
                "discovered_workitems": len(discovered_ids),
                "failed_workitems": failed_children,
                "child_jobs": child_results,
                "feishu_facts": feishu_count,
                "snapshot_id": snap.id,
            }
            db.commit()
            db.refresh(job)
            return job

        raise ValueError(f"不支持的任务模式: {job.mode}")
    except Exception as exc:
        db.rollback()
        failed_job = db.get(EvalJob, job_id)
        if failed_job is not None:
            failed_job.status = "failed"
            failed_job.retries = int(failed_job.retries or 0) + 1
            failed_job.error = str(exc)[:1000]
            failed_job.finished_at = utcnow_naive()
            failed_job.lease_expires_at = None
            db.commit()
            db.refresh(failed_job)
            return failed_job
        raise


def claim_next_queued_job(db: Session, worker_id: str) -> EvalJob | None:
    now = utcnow_naive()
    job = db.scalar(
        select(EvalJob)
        .where(
            or_(
                EvalJob.status == "queued",
                (EvalJob.status == "running") & (EvalJob.lease_expires_at < now),
            )
        )
        .order_by(EvalJob.created_at.asc())
        .limit(1)
    )
    if job is None:
        return None
    job.status = "running"
    job.lease_owner = worker_id
    job.lease_expires_at = now + timedelta(seconds=LEASE_TTL_SECONDS)
    job.started_at = job.started_at or now
    db.commit()
    db.refresh(job)
    return job


def run_worker_loop(poll_interval: float = 3.0) -> None:
    """Standalone background worker entrypoint: python -m app.evaluation.worker"""
    worker_id = f"eval-worker-{socket.gethostname()}-{os.getpid()}"
    while True:
        with SessionLocal() as db:
            job = claim_next_queued_job(db, worker_id)
            if job is not None:
                execute_job(db, job.id, worker_id=worker_id)
                continue
        time.sleep(poll_interval)


if __name__ == "__main__":
    run_worker_loop()
