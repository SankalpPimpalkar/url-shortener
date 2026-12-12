from src.database import RedisDep, SessionDep
from redis.exceptions import RedisError
from sqlalchemy import func, case
from timescaledb.hyperfunctions import time_bucket
from sqlmodel import select
from src.config import CONFIG
from src.analytics.models import Event
from src.analytics.schemas import Granularity, AnalyticsPoint, AnalyticsResponse
from datetime import datetime
from typing import List
from fastapi import Request
import time, json

BUCKETS = {
    Granularity.DAY: "1 day",
    Granularity.MONTH: "1 month",
    Granularity.YEAR: "1 year",
}


async def create_event(short_id: str, redis: RedisDep, req: Request):
    event = {
        "short_id": short_id,
        "ts": time.time(),
        "ip": req.client.host if req.client else None,
        "ua": req.headers.get("user-agent"),
        "ref": req.headers.get("referer"),
        "lang": req.headers.get("accept-language"),
    }

    try:
        await redis.xadd(
            "clicks",
            {"data": json.dumps(event)},
            maxlen=CONFIG.REDIS_QUEUE_SIZE,
            approximate=True,
        )
    except RedisError:
        pass


async def read_events(
    short_id: str,
    duration: Granularity,
    session: SessionDep,
    start: datetime | None = None,
    end: datetime | None = None,
) -> AnalyticsResponse:
    bucket = time_bucket(BUCKETS[duration], Event.ts)
    os_case = case(
        (Event.ua.ilike("%windows%"), "Windows"),
        (Event.ua.ilike("%iphone%"), "iOS"),
        (Event.ua.ilike("%ipad%"), "iOS"),
        (Event.ua.ilike("%macintosh%"), "MacOS"),
        (Event.ua.ilike("%android%"), "Android"),
        (Event.ua.ilike("%linux%"), "Linux"),
        else_="Other",
    )

    q = (
        select(
            bucket.label("bucket"),
            os_case.label("os"),
            func.count().label("count"),
        )
        .where(Event.short_id == short_id)
        .group_by("bucket", "os")
        .order_by("bucket", func.count().desc())
    )

    if start:
        q = q.where(Event.ts >= start)
    if end:
        q = q.where(Event.ts < end)

    res = await session.exec(q)
    rows: List[Event] = res.all()
    data = [AnalyticsPoint(bucket=bucket, os=os, count=count) for bucket, os, count in rows]

    return AnalyticsResponse(
        short_id=short_id, granularity=duration, total=sum(p.count for p in data), data=data
    )
