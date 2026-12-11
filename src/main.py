from src.database import (
    close_redis,
    init_db,
    init_redis,
    RedisDep,
    SessionDep,
)
from src.links.routing import router as link_router
from src.analytics.routing import router as analytic_router
from src.links.service import get_link
from src.analytics.service import create_event
from contextlib import asynccontextmanager
from fastapi import FastAPI, status, HTTPException, BackgroundTasks, Request
from fastapi.responses import RedirectResponse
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
app.include_router(analytic_router, prefix="/api/v1/analytics")


@app.get("/{short_id}")
async def redirect(
    short_id: str,
    session: SessionDep,
    redis: RedisDep,
    bg: BackgroundTasks,
    req: Request,
):
    if not SHORT_ID_RE.fullmatch(short_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invalid link"
        )
    longUrl = await get_link(short_id, session, redis)
    if not longUrl:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invalid link"
        )
    bg.add_task(create_event, short_id, redis, req)
    return RedirectResponse(url=longUrl, status_code=status.HTTP_307_TEMPORARY_REDIRECT)


# @app.get("/{short_id}")
# async def redirect(short_id: str, session: SessionDep, redis: RedisDep):
#     if not SHORT_ID_RE.fullmatch(short_id):
#         raise HTTPException(
#             status_code=status.HTTP_404_NOT_FOUND, detail="Invalid link"
#         )

#     key = short_id
#     longUrl = await cache_get(redis, key)

#     if not longUrl:
#         link = await run_in_threadpool(get_link, short_id, session)
#         if not link:
#             raise HTTPException(
#                 status_code=status.HTTP_404_NOT_FOUND, detail="Invalid link"
#             )
#         longUrl = link.longUrl
#     await cache_set(redis, key, longUrl)

#     return RedirectResponse(url=longUrl, status_code=status.HTTP_302_FOUND)
