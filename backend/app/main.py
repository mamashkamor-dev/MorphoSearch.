import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text, update

from app import auth
from app.api import dictionary, documents, evaluation, index, search
from app.config import get_settings
from app.db.session import session_scope
from app.errors import AppError
from app.models import MAIN_SCOPE, BenchmarkRun, Document
from app.services import demo
from app.services.dictionary import load_overrides
from app.services.jobs import jobs
from app.services.morphology import get_morphology

logging.basicConfig(level=get_settings().log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("morphosearch")


def _seed_demo_once() -> None:
    with session_scope() as session:
        if demo.get_setting(session, demo.DEMO_FLAG):
            return

    def work(job):
        with session_scope() as session:
            counts = demo.seed(session, get_morphology(), MAIN_SCOPE, lambda d, t: job.progress(d, t))
            demo.set_setting(session, demo.DEMO_FLAG, "1")
            log.info("Демонстрационный корпус загружен: %s", counts)
            return counts

    jobs.start("seed", work, group="index")


@asynccontextmanager
async def lifespan(_: FastAPI):
    morph = get_morphology()
    with session_scope() as session:
        load_overrides(session, morph)
        session.execute(
            update(BenchmarkRun).where(BenchmarkRun.status == "running")
            .values(status="failed", error_message="Прогон прерван перезапуском сервера")
        )
        session.commit()
    if get_settings().seed_demo_on_start:
        _seed_demo_once()
    yield


app = FastAPI(
    title="MorphoSearch API",
    description="Морфологический полнотекстовый поиск для русского языка",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)


@app.middleware("http")
async def require_api_auth(request: Request, call_next):
    public_paths = (
        "/api/auth/login",
        "/api/health",
        "/api/docs",
        "/api/openapi.json",
    )
    if request.url.path.startswith("/api/") and request.url.path not in public_paths:
        try:
            auth._authenticated_username(request)
        except Exception:
            return JSONResponse(status_code=401, content={"detail": "Требуется авторизация"})
    return await call_next(request)


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.message})


def _field_label(loc: tuple) -> str:
    parts = [str(p) for p in loc if p not in ("body", "query", "path", "form")]
    return ".".join(parts) or "запрос"


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError):
    problems = [f"{_field_label(tuple(e['loc']))}: {e['msg']}" for e in exc.errors()[:5]]
    return JSONResponse(status_code=422, content={"detail": "Некорректные параметры запроса", "errors": problems})


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    log.exception("Необработанная ошибка при запросе %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Внутренняя ошибка сервера. Подробности записаны в журнал."})


system = APIRouter(tags=["Система"])


@system.get("/health", summary="Готовность приложения и БД")
def health():
    with session_scope() as session:
        session.execute(text("SELECT 1"))
        revision = session.execute(text("SELECT version_num FROM alembic_version")).scalar()
        documents_count = session.scalar(select(func.count()).select_from(Document)
                                         .where(Document.dataset_scope == MAIN_SCOPE))
        seeded = bool(demo.get_setting(session, demo.DEMO_FLAG))
    active = [{"id": j.id, "kind": j.kind, "done": j.done, "total": j.total} for j in jobs.active()]
    return {"status": "ok", "database": "ok", "migration": revision, "documents": documents_count,
            "demo_seeded": seeded, "active_jobs": active}


for router in (system, auth.router, search.router, documents.router, index.router, dictionary.router, evaluation.router):
    app.include_router(router, prefix="/api")
