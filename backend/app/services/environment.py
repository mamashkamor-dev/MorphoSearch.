import importlib.metadata
import os
import platform
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import utcnow

PACKAGES = ("fastapi", "uvicorn", "pydantic", "sqlalchemy", "alembic", "psycopg", "pymorphy3",
            "pymorphy3-dicts-ru", "pymupdf", "python-docx")


def _cpu_model() -> str | None:
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(errors="ignore").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or None


def _memory_mb() -> dict | None:
    meminfo = Path("/proc/meminfo")
    if not meminfo.is_file():
        return None
    values = {}
    for line in meminfo.read_text().splitlines():
        key, _, rest = line.partition(":")
        if key in ("MemTotal", "MemAvailable"):
            values[key] = round(int(rest.split()[0]) / 1024)
    return {"total_mb": values.get("MemTotal"), "available_mb": values.get("MemAvailable")}


def _version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def collect_environment(session: Session) -> dict:
    from app.services.dictionary import count_overrides

    return {
        "collected_at": utcnow().isoformat(),
        "os": platform.platform(),
        "machine": platform.machine(),
        "cpu_model": _cpu_model(),
        "cpu_count": os.cpu_count(),
        "memory": _memory_mb(),
        "python": platform.python_version(),
        "postgresql": session.execute(text("SHOW server_version")).scalar(),
        "packages": {p: _version(p) for p in PACKAGES},
        "lexicon_overrides": count_overrides(session),
        "notes": "cpu_model/memory are read from /proc inside the container; null means not determinable",
    }
