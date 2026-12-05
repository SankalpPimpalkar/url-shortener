from typing import Annotated
from fastapi import Depends, FastAPI, Request
from redis.asyncio import Redis, from_url
from sqlmodel import SQLModel, Session, create_engine
from src.config import CONFIG

if not CONFIG.POSTGRES_URL:
    raise RuntimeError("POSTGRES_URL is not set")
if not CONFIG.REDIS_URL:
    raise RuntimeError("REDIS_URL is not set")

engine = create_engine(CONFIG.POSTGRES_URL)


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
    app.state.redis = from_url(CONFIG.REDIS_URL, decode_responses=True)
    await app.state.redis.ping() 


async def close_redis(app: FastAPI):
    await app.state.redis.aclose()


def get_redis(request: Request) -> Redis:
    return request.app.state.redis


RedisDep = Annotated[Redis, Depends(get_redis)]