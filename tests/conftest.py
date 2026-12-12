import os

# Dummy values so src.config.Settings can load without a real .env.
# Must be set before any `src` module is imported.
os.environ.update(
    {
        "POSTGRES_URL": "sqlite://",
        "POSTGRES_USER": "test",
        "POSTGRES_PASSWORD": "test",
        "POSTGRES_DB": "test",
        "POSTGRES_PORT": "5432",
        "REDIS_PASSWORD": "test",
        "REDIS_URL": "redis://localhost:6379/0",
    }
)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from src.database import get_redis, get_session
from src.links.models import Link
from src.main import app


class FakeRedis:
    """In-memory stand-in for the Redis methods the app uses."""

    def __init__(self):
        self.store = {}
        self.stream = []

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ex=None):
        self.store[key] = value

    async def xadd(self, name, fields, **kwargs):
        self.stream.append((name, fields))


@pytest.fixture
def fake_redis():
    return FakeRedis()


@pytest.fixture
def client(fake_redis):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # Only the links table; the events table needs TimescaleDB.
    SQLModel.metadata.create_all(engine, tables=[Link.__table__])

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_redis] = lambda: fake_redis
    # Not used as a context manager, so the lifespan (real DB/Redis init) is skipped.
    yield TestClient(app)
    app.dependency_overrides.clear()
