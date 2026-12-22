from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.config import settings
from app.database import Base, SessionLocal, engine
import app.evaluation  # noqa: F401 - register evaluation tables on Base.metadata
from app.evaluation import routes as evaluation_routes
from app.routers import (
    artifacts,
    configuration,
    execution_plans,
    ingest,
    meta,
    metrics,
    process_metrics,
    reports,
    ui_cases,
    ui_runs,
)
from app.services.execution_plan_service import ensure_execution_plan_schema
from app.services.seed import seed_demo_data


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)
        ensure_execution_plan_schema(engine)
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


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/api/v1/config/"):
        # FastAPI's default errors echo invalid input, potentially a plaintext secret.
        return JSONResponse({"detail": "仅接受加密请求，请检查请求格式"}, status_code=422)
    return await request_validation_exception_handler(request, exc)


@app.middleware("http")
async def config_response(request: Request, call_next):
    if not request.url.path.startswith("/api/v1/config/"):
        return await call_next(request)
    try:
        response = await call_next(request)
    except (IntegrityError, StaleDataError):
        response = JSONResponse({"detail": "项目或变量已变更，或同名变量的环境范围重叠"}, status_code=409)
    response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(configuration.router)
app.include_router(meta.router)
app.include_router(artifacts.router)
app.include_router(ui_runs.router)
app.include_router(metrics.router)
app.include_router(ingest.router)
app.include_router(reports.router)
app.include_router(ui_cases.router)
app.include_router(process_metrics.router)
app.include_router(execution_plans.router)
app.include_router(evaluation_routes.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": settings.app_name}
