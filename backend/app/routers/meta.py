from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import (
    KnowledgeBlock,
    KnowledgeDoc,
    Module,
    Project,
    Requirement,
    UiAutoRepo,
    Version,
)
from app.schemas import (
    KnowledgeDocCreate,
    KnowledgeDocDetailOut,
    KnowledgeDocOut,
    ModuleCreate,
    ModuleOut,
    ProjectCreate,
    ProjectOut,
    RequirementCreate,
    RequirementOut,
    UiAutoRepoCreate,
    UiAutoRepoOut,
    VersionCreate,
    VersionOut,
)
from app.services.markdown_slicer import sha256_text, slice_markdown

router = APIRouter(prefix="/api/v1", tags=["Metadata"])


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    return db.scalars(select(Project).order_by(Project.created_at.desc())).all()


@router.get("/projects/by-key/{project_key}", response_model=ProjectOut)
def project_by_key(project_key: str, db: Session = Depends(get_db)):
    project = db.scalar(select(Project).where(Project.project_key == project_key))
    if not project or project.project_key != project_key:
        raise HTTPException(status_code=404, detail="项目不存在")
    return project


@router.post("/projects", response_model=ProjectOut)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    if db.scalar(select(Project).where(Project.project_key == payload.project_key)):
        raise HTTPException(status_code=409, detail="project_key 已存在")
    proj = Project(**payload.model_dump())
    db.add(proj)
    db.commit()
    db.refresh(proj)
    return proj


@router.get("/versions", response_model=list[VersionOut])
def list_versions(project_id: str | None = None, db: Session = Depends(get_db)):
    q = select(Version)
    if project_id:
        q = q.where(Version.project_id == project_id)
    return db.scalars(q.order_by(Version.created_at.desc())).all()


@router.post("/versions", response_model=VersionOut)
def create_version(payload: VersionCreate, db: Session = Depends(get_db)):
    ver = Version(**payload.model_dump())
    db.add(ver)
    db.commit()
    db.refresh(ver)
    return ver


@router.get("/modules", response_model=list[ModuleOut])
def list_modules(project_id: str | None = None, db: Session = Depends(get_db)):
    q = select(Module)
    if project_id:
        q = q.where(Module.project_id == project_id)
    return db.scalars(q.order_by(Module.pos.asc())).all()


@router.post("/modules", response_model=ModuleOut)
def create_module(payload: ModuleCreate, db: Session = Depends(get_db)):
    mod = Module(**payload.model_dump())
    db.add(mod)
    db.commit()
    db.refresh(mod)
    return mod


@router.get("/requirements", response_model=list[RequirementOut])
def list_requirements(
    project_id: str | None = None,
    version_id: str | None = None,
    db: Session = Depends(get_db),
):
    q = select(Requirement)
    if project_id:
        q = q.where(Requirement.project_id == project_id)
    if version_id:
        q = q.where(Requirement.version_id == version_id)
    return db.scalars(q.order_by(Requirement.created_at.desc())).all()


@router.post("/requirements", response_model=RequirementOut)
def create_requirement(payload: RequirementCreate, db: Session = Depends(get_db)):
    req = Requirement(**payload.model_dump())
    db.add(req)
    db.commit()
    db.refresh(req)
    return req


@router.get("/knowledge-docs", response_model=list[KnowledgeDocOut])
def list_knowledge_docs(project_id: str | None = None, db: Session = Depends(get_db)):
    q = select(KnowledgeDoc)
    if project_id:
        q = q.where(KnowledgeDoc.project_id == project_id)
    docs = db.scalars(q.order_by(KnowledgeDoc.created_at.desc())).all()
    counts = dict(
        db.execute(
            select(KnowledgeBlock.doc_id, func.count(KnowledgeBlock.id)).group_by(
                KnowledgeBlock.doc_id
            )
        ).all()
    )
    return [
        KnowledgeDocOut(
            id=d.id,
            project_id=d.project_id,
            requirement_id=d.requirement_id,
            title=d.title,
            doc_version=d.doc_version,
            content_hash=d.content_hash,
            source_url=d.source_url,
            created_at=d.created_at,
            block_count=counts.get(d.id, 0),
        )
        for d in docs
    ]


@router.get("/knowledge-docs/{doc_id}", response_model=KnowledgeDocDetailOut)
def get_knowledge_doc(doc_id: str, db: Session = Depends(get_db)):
    doc = db.scalar(
        select(KnowledgeDoc)
        .options(selectinload(KnowledgeDoc.blocks))
        .where(KnowledgeDoc.id == doc_id)
    )
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    return KnowledgeDocDetailOut(
        id=doc.id,
        project_id=doc.project_id,
        requirement_id=doc.requirement_id,
        title=doc.title,
        doc_version=doc.doc_version,
        content_hash=doc.content_hash,
        source_url=doc.source_url,
        created_at=doc.created_at,
        block_count=len(doc.blocks),
        markdown_content=doc.markdown_content,
        blocks=doc.blocks,
    )


@router.post("/knowledge-docs", response_model=KnowledgeDocDetailOut)
def create_knowledge_doc(payload: KnowledgeDocCreate, db: Session = Depends(get_db)):
    project_id = payload.project_id
    if not project_id and payload.project_key:
        proj = db.scalar(select(Project).where(Project.project_key == payload.project_key))
        if not proj:
            raise HTTPException(status_code=404, detail="project_key 不存在")
        project_id = proj.id
    if not project_id:
        raise HTTPException(status_code=400, detail="必须提供 project_id 或 project_key")

    req_id = payload.requirement_id
    if not req_id and payload.requirement_external_id:
        req = db.scalar(
            select(Requirement).where(
                Requirement.project_id == project_id,
                Requirement.external_id == payload.requirement_external_id,
            )
        )
        if req:
            req_id = req.id

    doc = KnowledgeDoc(
        project_id=project_id,
        requirement_id=req_id,
        title=payload.title,
        doc_version=payload.doc_version,
        markdown_content=payload.markdown_content,
        content_hash=sha256_text(payload.markdown_content),
        source_url=payload.source_url,
    )
    db.add(doc)
    db.flush()

    blocks: list[KnowledgeBlock] = []
    for b in slice_markdown(payload.markdown_content):
        kb = KnowledgeBlock(
            doc_id=doc.id,
            block_key=b.block_key,
            heading_path=b.heading_path,
            block_type=b.block_type,
            content=b.content,
            content_hash=b.content_hash,
            seq_no=b.seq_no,
        )
        db.add(kb)
        blocks.append(kb)
    db.commit()
    db.refresh(doc)
    return KnowledgeDocDetailOut(
        id=doc.id,
        project_id=doc.project_id,
        requirement_id=doc.requirement_id,
        title=doc.title,
        doc_version=doc.doc_version,
        content_hash=doc.content_hash,
        source_url=doc.source_url,
        created_at=doc.created_at,
        block_count=len(blocks),
        markdown_content=doc.markdown_content,
        blocks=blocks,
    )


@router.get("/ui-repos", response_model=list[UiAutoRepoOut])
def list_ui_repos(project_id: str | None = None, db: Session = Depends(get_db)):
    q = select(UiAutoRepo)
    if project_id:
        q = q.where(UiAutoRepo.project_id == project_id)
    return db.scalars(q).all()


@router.post("/ui-repos", response_model=UiAutoRepoOut)
def create_ui_repo(payload: UiAutoRepoCreate, db: Session = Depends(get_db)):
    if db.scalar(select(UiAutoRepo).where(UiAutoRepo.repo_key == payload.repo_key)):
        raise HTTPException(status_code=409, detail="repo_key 已存在")
    repo = UiAutoRepo(**payload.model_dump())
    db.add(repo)
    db.commit()
    db.refresh(repo)
    return repo
