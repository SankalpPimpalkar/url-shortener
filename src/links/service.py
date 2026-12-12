from src.core.hashing import generate_id
from sqlalchemy.exc import IntegrityError
from src.links.models import Link
from sqlmodel import Session, select
from src.database import RedisDep, cache_set, cache_get
from starlette.concurrency import run_in_threadpool
from src.config import CONFIG


# ALGORITHM
# 1. Check if the generated id exists in db
# 2. If it exists check for longUrl is same if not try another salt else return existing row
# 3. If it does not exists create new link
# 4. Start a transaction to add new link
# 5. If transaction fails due to duplication check for existing row with same short_id
# 6. Check if longUrl is same if its not try another salt else return existing row
# 7. If transaction succeds commit the change and return created link
# 8. If every attempt fails raise an exception
def create_link(longUrl: str, session: Session) -> Link:
    def get_row(short_id: str):
        q = select(Link).where(Link.short_id == short_id)
        return session.exec(q).first()

    for salt in range(CONFIG.MAX_URL_GENERATION_ATTEMPTS):
        short_id = generate_id(longUrl, salt)
        existing = get_row(short_id)

        if existing:
            if existing.longUrl == longUrl:
                return existing
            continue

        link = Link(short_id=short_id, longUrl=longUrl)
        try:
            with session.begin_nested():
                session.add(link)
                session.flush()
        except IntegrityError:
            existing = get_row(short_id)
            if existing and existing.longUrl == longUrl:
                return existing
            continue
        session.commit()
        return link
    raise RuntimeError("Could not generate a unique short_id")


def get_link_from_db(short_id: str, session: Session) -> Link | None:
    return session.get(Link, short_id)


async def get_link(short_id: str, session: Session, redis: RedisDep) -> Link | None:
    key = f"link:{short_id}"
    longUrl = await cache_get(redis, key)

    if not longUrl:
        link = await run_in_threadpool(get_link_from_db, short_id, session)
        if not link:
            return None
        longUrl = link.longUrl
    await cache_set(redis, key, longUrl)
    return longUrl
