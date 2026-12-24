import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

os.environ["SEED_ON_START"] = "false"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://wms:wms@127.0.0.1:5432/warehouse_test",
)

from app.config import get_settings
from app.db import Base, SessionLocal, make_engine, reset_db
from app.main import app
from app.models import Location, Sku
from app.seed import seed_catalog

get_settings.cache_clear()


@pytest.fixture()
def engine():
    settings = get_settings()
    test_engine = make_engine(settings.test_database_url)
    reset_db(test_engine)
    yield test_engine
    test_engine.dispose()


@pytest.fixture()
def db(engine) -> Session:
    SessionLocal.configure(bind=engine)
    session = SessionLocal()
    seed_catalog(session)
    session.commit()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(engine, db) -> TestClient:
    SessionLocal.configure(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def ids(db: Session) -> dict[str, int]:
    skus = {sku.sku_code: sku.id for sku in db.query(Sku).all()}
    locations = {location.code: location.id for location in db.query(Location).all()}
    return {**{f"sku:{key}": value for key, value in skus.items()}, **{f"loc:{key}": value for key, value in locations.items()}}
