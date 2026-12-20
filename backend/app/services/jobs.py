# Долгие операции (импорт, переиндексация) запускаем в отдельном потоке,
# а фронт опрашивает их прогресс. Хранятся в памяти, после перезапуска сервера пропадают.

import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from app.errors import AppError, Conflict
from app.models import utcnow

log = logging.getLogger(__name__)


@dataclass(slots=True)
class Job:
    id: str
    kind: str
    group: str
    status: str = "running"
    done: int = 0
    total: int = 0
    message: str = ""
    result: dict | None = None
    error: str | None = None
    started_at: datetime = field(default_factory=utcnow)
    finished_at: datetime | None = None

    def progress(self, done: int, total: int, message: str | None = None) -> None:
        self.done, self.total = done, total
        if message is not None:
            self.message = message


class JobRegistry:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def start(self, kind: str, target: Callable[[Job], dict | None], group: str | None = None) -> Job:
        # две операции из одной группы (например, обе меняют индекс) одновременно не запускаем
        with self._lock:
            group = group or kind
            if any(j.status == "running" and j.group == group for j in self._jobs.values()):
                raise Conflict("Такая операция уже выполняется, дождитесь её завершения")
            job = Job(id=uuid.uuid4().hex[:12], kind=kind, group=group)
            self._jobs[job.id] = job
        threading.Thread(target=self._run, args=(job, target), daemon=True, name=f"job-{kind}").start()
        return job

    def _run(self, job: Job, target: Callable[[Job], dict | None]) -> None:
        try:
            job.result = target(job)
            job.status = "completed"
        except AppError as exc:
            job.status, job.error = "failed", exc.message
        except Exception:
            log.exception("Задание %s (%s) завершилось ошибкой", job.id, job.kind)
            job.status, job.error = "failed", "Внутренняя ошибка при выполнении задания; подробности в журнале сервера"
        finally:
            job.finished_at = utcnow()

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def active(self) -> list[Job]:
        return [j for j in self._jobs.values() if j.status == "running"]


jobs = JobRegistry()
