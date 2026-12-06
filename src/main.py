from src.database import (
    close_redis,
    init_db,
    init_redis,
    RedisDep,
    SessionDep,
    cache_get,
    cache_set,
)
from src.links.routing import router as link_router
from src.links.service import get_link
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, status
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool
import re

SHORT_ID_RE = re.compile(r"^[0-9a-zA-Z]{7,8}$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    await init_redis(app)
    try:
        yield
    finally:
        await close_redis(app)


app = FastAPI(lifespan=lifespan)

# Routes
app.include_router(link_router, prefix="/api/v1/links")


@app.get("/{short_id}")
async def redirect(short_id: str, session: SessionDep, redis: RedisDep):
    if not SHORT_ID_RE.fullmatch(short_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invalid link"
        )

    key = short_id
    longUrl = await cache_get(redis, key)

    if not longUrl:
        link = await run_in_threadpool(get_link, short_id, session)
        if not link:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Invalid link"
            )
        longUrl = link.longUrl
    await cache_set(redis, key, longUrl)

    return RedirectResponse(url=longUrl, status_code=status.HTTP_302_FOUND)
