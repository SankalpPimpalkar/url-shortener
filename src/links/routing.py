from fastapi import APIRouter, Request
from src.database import SessionDep, cache_set, RedisDep
from src.links.schemas import LinkCreate, LinkResponse
from src.links.service import create_link

router = APIRouter()


@router.post("/shorten", response_model=LinkResponse)
async def create_shorturl(
    payload: LinkCreate, session: SessionDep, req: Request, redis: RedisDep
):
    baseUrl = str(req.base_url)
    longUrl = str(payload.longUrl).rstrip("/")

    if len(longUrl) > 2048:
        raise ValueError("URL is too long")

    link = create_link(longUrl, session)
    key = f"link:{link.short_id}"
    res = LinkResponse(
        short_id=link.short_id,
        shortUrl=f"{baseUrl}{link.short_id}",
        longUrl=link.longUrl,
        created_at=link.created_at,
    )
    await cache_set(redis, key, longUrl)
    return res
