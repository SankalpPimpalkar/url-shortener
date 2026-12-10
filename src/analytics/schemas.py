from datetime import datetime
from enum import Enum
from pydantic import BaseModel

class Granularity(str, Enum):
    DAY = "day"
    MONTH = "month"
    YEAR = "year"

class AnalyticsPoint(BaseModel):
    bucket: datetime
    os: str
    count: int

class AnalyticsResponse(BaseModel):
    short_id: str
    granularity: Granularity
    start: datetime | None
    end: datetime | None
    total: int
    data: list[AnalyticsPoint]