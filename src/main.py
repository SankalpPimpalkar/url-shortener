from src.database import close_redis, init_db, init_redis, RedisDep
from contextlib import asynccontextmanager
from fastapi import FastAPI


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    await init_redis(app)
    yield
    await close_redis(app)


app = FastAPI(lifespan=lifespan)


@app.get("/")
def read_root():
    return {"Hello": "World"}


@app.post("/items/{key}")
async def set_item(key: str, value: str, redis: RedisDep):
    await redis.set(key, value, ex=60)
    return {"key": key, "value": value}


@app.get("/items/{key}")
async def get_item(key: str, redis: RedisDep):
    val = await redis.get(key)
    return {"key": key, "value": val}
