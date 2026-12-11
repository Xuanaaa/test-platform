from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.routers import artifacts, execution_plans, ingest, meta, metrics, process_metrics, reports, ui_cases, ui_runs
from app.services.seed import seed_demo_data


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)
    if settings.auto_seed_demo:
        with SessionLocal() as db:
            seed_demo_data(db)
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="AI 测试交付产物 Review 与过程数据指标度量平台（外部 Agent / SDK / CI 通过 OpenAPI 上报）",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount local static storage for Allure 3 reports, screenshots, and replay assets
app.mount(
    "/storage",
    StaticFiles(directory=str(settings.storage_path)),
    name="storage",
)

app.include_router(meta.router)
app.include_router(artifacts.router)
app.include_router(ui_runs.router)
app.include_router(metrics.router)
app.include_router(ingest.router)
app.include_router(reports.router)
app.include_router(ui_cases.router)
app.include_router(process_metrics.router)
app.include_router(execution_plans.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": settings.app_name}
