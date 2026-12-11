from src.analytics.schemas import AnalyticsResponse, Granularity
from fastapi import APIRouter
from src.analytics.service import read_events
from src.database import SessionDep
from datetime import datetime

router = APIRouter()


@router.get("/{short_id}", response_model=AnalyticsResponse)
async def analytics(
    short_id: str,
    duration: Granularity = Granularity.DAY,
    start: datetime | None = None,
    end: datetime | None = None,
    session: SessionDep = ...,
):
    return await read_events(short_id, duration, session, start, end)
