from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import settings

_connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True, connect_args=_connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


_clock_override: datetime | None = None


def utcnow() -> datetime:
    """Current time. The demo generator moves this clock to simulate months of activity."""
    return _clock_override or datetime.now(UTC)


def set_clock(dt: datetime | None) -> None:
    global _clock_override
    _clock_override = dt


def store_tz() -> ZoneInfo:
    return ZoneInfo(settings.STORE_TIMEZONE)


def to_local(dt: datetime) -> datetime:
    return as_utc(dt).astimezone(store_tz())


def as_utc(dt: datetime | None) -> datetime | None:
    """Normalise to an aware UTC datetime. Some drivers return naive datetimes; treat those as UTC."""
    if dt is None:
        return None
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
