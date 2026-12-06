from typing import Annotated
from fastapi import Depends, FastAPI, Request
from redis.asyncio import Redis, from_url
from sqlmodel import SQLModel, Session, create_engine
from redis.exceptions import RedisError
from src.config import CONFIG

if not CONFIG.POSTGRES_URL:
    raise RuntimeError("POSTGRES_URL is not set")
if not CONFIG.REDIS_URL:
    raise RuntimeError("REDIS_URL is not set")

engine = create_engine(CONFIG.POSTGRES_URL, pool_pre_ping=True)


# Postgres
def init_db():
    print("Initializing Postgres...")
    SQLModel.metadata.create_all(engine)


def get_session():
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


# Redis
async def init_redis(app: FastAPI):
    print("Initializing Redis...")
    app.state.redis = from_url(
        CONFIG.REDIS_URL,
        decode_responses=True,
        max_connections=50,  # pool cap; size to your expected concurrency
        socket_connect_timeout=2,  # fail fast if Redis is unreachable
        socket_timeout=2,  # don't hang a request on a stuck Redis
        health_check_interval=30,  # detect dead pooled connections
    )
    await app.state.redis.ping()


async def close_redis(app: FastAPI):
    await app.state.redis.aclose()


def get_redis(request: Request) -> Redis:
    return request.app.state.redis

async def cache_get(redis: Redis, key: str):
    try:
        return await redis.get(key)
    except RedisError:
        return None

async def cache_set(redis: Redis, key: str, value: str, ttl: int = 3600):
    try:
        await redis.set(key, value, ex=ttl)
    except RedisError:
        pass

RedisDep = Annotated[Redis, Depends(get_redis)]