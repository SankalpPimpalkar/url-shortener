from datetime import datetime
from sqlalchemy import Column, DateTime
from sqlmodel import Field
from timescaledb import TimescaleModel


class Event(TimescaleModel, table=True):
    __tablename__ = "events"

    ts: datetime = Field(sa_column=Column(DateTime(timezone=True), primary_key=True))
    stream_id: str = Field(primary_key=True, max_length=32)
    short_id: str = Field(max_length=8, index=True)
    ip: str | None = None
    ua: str | None = None
    ref: str | None = None
    lang: str | None = None

    __time_column__ = "ts"
    __chunk_time_interval__ = "INTERVAL 1 day"
    __drop_after__ = "INTERVAL 3 months"
