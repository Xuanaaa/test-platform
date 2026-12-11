from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    DeliveryArtifact,
    EvidenceRef,
    FunctionalCase,
    KnowledgeBlock,
    KnowledgeDoc,
    Module,
    Requirement,
    TestPoint,
)
from app.schemas import (
    ArtifactReviewUpdate,
    DeliveryArtifactOut,
    EvidenceItemOut,
    MindmapCaseNode,
    MindmapModuleNode,
    MindmapPayloadOut,
    MindmapTestPointNode,
)

router = APIRouter(prefix="/api/v1/artifacts", tags=["Delivery Artifacts & Mindmap"])


@router.get("", response_model=list[DeliveryArtifactOut])
def list_artifacts(
    project_id: str | None = None,
    version_id: str | None = None,
    artifact_type: str | None = None,
    review_status: str | None = None,
    keyword: str | None = None,
    db: Session = Depends(get_db),
):
    q = select(DeliveryArtifact)
    if project_id:
        q = q.where(DeliveryArtifact.project_id == project_id)
    if version_id:
        q = q.where(DeliveryArtifact.version_id == version_id)
    if artifact_type:
        q = q.where(DeliveryArtifact.artifact_type == artifact_type)
    if review_status:
        q = q.where(DeliveryArtifact.review_status == review_status)
    if keyword:
        q = q.where(DeliveryArtifact.title.contains(keyword))
    return db.scalars(q.order_by(DeliveryArtifact.created_at.desc())).all()


@router.get("/{artifact_id}", response_model=DeliveryArtifactOut)
def get_artifact(artifact_id: str, db: Session = Depends(get_db)):
    art = db.get(DeliveryArtifact, artifact_id)
    if not art:
        raise HTTPException(status_code=404, detail="交付产物不存在")
    return art


@router.patch("/{artifact_id}/review", response_model=DeliveryArtifactOut)
def update_artifact_review(
    artifact_id: str, payload: ArtifactReviewUpdate, db: Session = Depends(get_db)
):
    art = db.get(DeliveryArtifact, artifact_id)
    if not art:
        raise HTTPException(status_code=404, detail="交付产物不存在")
    art.review_status = payload.review_status
    art.review_note = payload.review_note
    db.commit()
    db.refresh(art)
    return art


@router.get("/{artifact_id}/mindmap", response_model=MindmapPayloadOut)
def get_artifact_mindmap(artifact_id: str, db: Session = Depends(get_db)):
    art = db.get(DeliveryArtifact, artifact_id)
    if not art:
        raise HTTPException(status_code=404, detail="交付产物不存在")
    if not art.batch_id:
        raise HTTPException(status_code=400, detail="该产物未关联脑图交付批次")

    req_title = art.title
    if art.requirement_id:
        req = db.get(Requirement, art.requirement_id)
        if req:
            req_title = f"{req.external_id} {req.title}".strip()

    test_points = db.scalars(
        select(TestPoint).where(TestPoint.batch_id == art.batch_id)
    ).all()
    cases = db.scalars(
        select(FunctionalCase).where(FunctionalCase.batch_id == art.batch_id)
    ).all()

    mod_ids = {tp.module_id for tp in test_points if tp.module_id}
    mod_map: dict[str, str] = {}
    if mod_ids:
        for m in db.scalars(select(Module).where(Module.id.in_(mod_ids))).all():
            mod_map[m.id] = m.name

    tp_ids = [tp.id for tp in test_points]
    case_ids = [c.id for c in cases]
    evi_rows = db.scalars(
        select(EvidenceRef).where(
            ((EvidenceRef.target_type == "TEST_POINT") & (EvidenceRef.target_id.in_(tp_ids or ["__none__"])))
            | ((EvidenceRef.target_type == "FUNCTIONAL_CASE") & (EvidenceRef.target_id.in_(case_ids or ["__none__"])))
        )
    ).all()

    doc_ids = {e.doc_id for e in evi_rows}
    block_ids = {e.block_id for e in evi_rows if e.block_id}
    doc_map = {
        d.id: d
        for d in db.scalars(select(KnowledgeDoc).where(KnowledgeDoc.id.in_(doc_ids or ["__none__"]))).all()
    }
    block_map = {
        b.id: b
        for b in db.scalars(select(KnowledgeBlock).where(KnowledgeBlock.id.in_(block_ids or ["__none__"]))).all()
    }

    evi_by_target: dict[tuple[str, str], list[EvidenceItemOut]] = defaultdict(list)
    for e in evi_rows:
        d = doc_map.get(e.doc_id)
        b = block_map.get(e.block_id) if e.block_id else None
        evi_by_target[(e.target_type, e.target_id)].append(
            EvidenceItemOut(
                id=e.id,
                doc_id=e.doc_id,
                doc_title=d.title if d else "关联文档",
                doc_version=d.doc_version if d else "v1.0",
                block_id=e.block_id,
                block_key=b.block_key if b else "",
                heading_path=b.heading_path if b else "文档正文",
                quote_text=e.quote_text,
                quote_hash=e.quote_hash,
            )
        )

    cases_by_tp: dict[str, list[MindmapCaseNode]] = defaultdict(list)
    covered = 0
    for c in cases:
        c_evis = evi_by_target[("FUNCTIONAL_CASE", c.id)]
        if c_evis:
            covered += 1
        cases_by_tp[c.test_point_id or "__unassigned__"].append(
            MindmapCaseNode(
                id=c.id,
                case_code=c.case_code,
                name=c.name,
                priority=c.priority,
                precondition=c.precondition,
                steps=c.steps or [],
                tags=c.tags or [],
                evidence_count=len(c_evis),
                evidences=c_evis,
            )
        )

    modules_bucket: dict[str, list[MindmapTestPointNode]] = defaultdict(list)
    for tp in test_points:
        tp_evis = evi_by_target[("TEST_POINT", tp.id)]
        if tp_evis:
            covered += 1
        mod_key = tp.module_id or "default"
        modules_bucket[mod_key].append(
            MindmapTestPointNode(
                id=tp.id,
                name=tp.name,
                category=tp.category,
                priority=tp.priority,
                verification=tp.verification,
                evidence_count=len(tp_evis),
                evidences=tp_evis,
                cases=cases_by_tp.get(tp.id, []),
            )
        )

    modules_out = [
        MindmapModuleNode(
            id=mid,
            name=mod_map.get(mid, "默认模块"),
            test_points=tps,
        )
        for mid, tps in modules_bucket.items()
    ]
    total_nodes = len(test_points) + len(cases)
    cov_rate = round(covered / total_nodes * 100, 1) if total_nodes else 0.0

    return MindmapPayloadOut(
        artifact_id=art.id,
        title=art.title,
        requirement_title=req_title,
        producer_name=art.producer_name,
        total_points=len(test_points),
        total_cases=len(cases),
        evidence_coverage_rate=cov_rate,
        modules=modules_out,
    )
