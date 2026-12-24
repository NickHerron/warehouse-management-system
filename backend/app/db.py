from collections.abc import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str | None = None):
    settings = get_settings()
    engine = create_engine(url or settings.database_url, pool_pre_ping=True, future=True)

    @event.listens_for(engine, "connect")
    def _set_utc(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("SET TIME ZONE 'UTC'")
        cursor.close()

    return engine


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


LEDGER_GUARD_SQL = """
CREATE OR REPLACE FUNCTION reject_ledger_mutation()
RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'stock_movements is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS stock_movements_no_update ON stock_movements;
CREATE TRIGGER stock_movements_no_update
BEFORE UPDATE OR DELETE ON stock_movements
FOR EACH ROW EXECUTE FUNCTION reject_ledger_mutation();
"""


def apply_ledger_guard(bind_engine=None) -> None:
    target = bind_engine or engine
    with target.begin() as conn:
        conn.execute(text(LEDGER_GUARD_SQL))


def reset_db(bind_engine=None) -> None:
    from app import models  # noqa: F401

    target = bind_engine or engine
    Base.metadata.drop_all(bind=target)
    Base.metadata.create_all(bind=target)
    apply_ledger_guard(target)


def init_db(bind_engine=None) -> None:
    from app import models  # noqa: F401

    target = bind_engine or engine
    Base.metadata.create_all(bind=target)
    apply_ledger_guard(target)
