from app.db.session import get_session
from app.services.morphology import Morphology, get_morphology


def morphology() -> Morphology:
    return get_morphology()


__all__ = ["get_session", "morphology"]
