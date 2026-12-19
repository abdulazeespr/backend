import datetime as dt
from zoneinfo import ZoneInfo

from app.infrastructure.config import settings


def hospital_now() -> dt.datetime:
    """Current wall-clock time at the hospital, without timezone info."""
    return dt.datetime.now(ZoneInfo(settings.hospital_timezone)).replace(tzinfo=None)
