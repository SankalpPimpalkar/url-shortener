import asyncio, json, os, socket
from datetime import datetime, timezone
from redis.asyncio import from_url
from redis.exceptions import ResponseError
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session
from src.config import CONFIG
from src.database import engine, init_db
from src.analytics.models import Event

STREAM, GROUP = "clicks", "click_writers"
CONSUMER = f"worker-{socket.gethostname()}-{os.getpid()}"


def to_row(entry_id, fields):
    e = json.loads(fields["data"])
    return {
        "stream_id": entry_id,
        "ts": datetime.fromtimestamp(e["ts"], tz=timezone.utc),
        "short_id": e["short_id"],
        "ip": e.get("ip"),
        "ua": e.get("ua"),
        "ref": e.get("ref"),
        "lang": e.get("lang"),
    }


def write(rows):
    with Session(engine) as s:
        s.execute(insert(Event).values(rows).on_conflict_do_nothing())
        s.commit()


async def handle(r, entries):
    rows, ids = [], []
    for entry_id, fields in entries:
        ids.append(entry_id)
        try:
            rows.append(to_row(entry_id, fields))
        except Exception:
            pass  # bad payload: skip, but still ack
    if rows:
        await asyncio.to_thread(write, rows)  # raises on DB error, so no ack
    if ids:
        await r.xack(STREAM, GROUP, *ids)


async def main():
    await asyncio.to_thread(init_db)
    redis = from_url(CONFIG.REDIS_URL, decode_responses=True)
    try:
        await redis.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
    except ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise

    while True:
        try:
            # entries left pending by a dead worker
            _, stale, *_ = await redis.xautoclaim(
                STREAM, GROUP, CONSUMER, min_idle_time=60_000, start_id="0-0", count=500
            )
            if stale:
                await handle(redis, stale)

            # new entries (blocks up to 5s waiting)
            resp = await redis.xreadgroup(
                GROUP, CONSUMER, {STREAM: ">"}, count=500, block=5000
            )
            if resp:
                await handle(redis, resp[0][1])
        except Exception as exc:
            print(f"worker error: {exc!r}")
            await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(main())