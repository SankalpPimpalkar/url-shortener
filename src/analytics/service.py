from src.database import RedisDep
from redis.exceptions import RedisError
from src.config import CONFIG
from fastapi import Request
import time, json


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
