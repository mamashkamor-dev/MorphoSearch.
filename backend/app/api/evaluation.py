import io
import zipfile

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.db.session import session_scope
from app.errors import NotFound
from app.models import BenchmarkRun
from app.schemas import DatasetOut, RunListItem, RunOut, RunRequest, RunStarted
from app.services import benchmark, evaluation
from app.services.jobs import jobs
from app.services.morphology import get_morphology

router = APIRouter(prefix="/evaluation", tags=["Эксперименты"])


@router.get("/datasets", response_model=list[DatasetOut], summary="Экспериментальные корпуса")
def datasets(session: Session = Depends(get_session)):
    return [evaluation.dataset_summary(session)]


@router.get("/runs", response_model=list[RunListItem], summary="Список прогонов")
def runs(session: Session = Depends(get_session)):
    return session.scalars(select(BenchmarkRun).order_by(BenchmarkRun.created_at.desc()).limit(50)).all()


def start_run(request: RunRequest, session: Session):
    if request.kind == "quality":
        settings = {"configurations": evaluation.CONFIGURATIONS, "k": evaluation.K}
    else:
        settings = {"profile": request.profile, "sizes": benchmark.PROFILES[request.profile],
                    "repetitions": request.repetitions, "warmup": request.warmup, "seed": benchmark.SEED}
    run = evaluation.create_run(session, request.kind, settings)
    run_id = run.id

    def work(job):
        with session_scope() as worker:
            try:
                morph = get_morphology()
                record = worker.get(BenchmarkRun, run_id)
                if request.kind == "quality":
                    result = evaluation.run_quality(worker, morph, record, job.progress)
                else:
                    result = benchmark.run_performance(worker, morph, settings, job.progress)
                evaluation.finish_run(worker, run_id, result)
                return {"run_id": run_id}
            except Exception as exc:
                evaluation.finish_run(worker, run_id, None, str(exc) or exc.__class__.__name__)
                raise

    job = jobs.start(f"evaluation-{request.kind}", work, group="experiments")
    return run, job


@router.post("/runs", response_model=RunStarted, status_code=202, summary="Запуск эксперимента")
def create_run(request: RunRequest, session: Session = Depends(get_session)):
    run, job = start_run(request, session)
    return {"run": run, "job": job}


@router.get("/runs/{run_id}", response_model=RunOut, summary="Статус и результаты прогона")
def get_run(run_id: int, session: Session = Depends(get_session)):
    run = session.get(BenchmarkRun, run_id)
    if run is None:
        raise NotFound("Прогон не найден")
    return run


@router.get("/runs/{run_id}/export", summary="Экспорт результатов (ZIP с CSV и JSON)")
def export_run(run_id: int, session: Session = Depends(get_session)):
    run = session.get(BenchmarkRun, run_id)
    if run is None:
        raise NotFound("Прогон не найден")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in evaluation.export_files(run).items():
            archive.writestr(f"evaluation/{name}", content)
    buffer.seek(0)
    filename = f"morphosearch-{run.kind}-run-{run.id}.zip"
    return StreamingResponse(buffer, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})
