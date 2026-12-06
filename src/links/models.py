from datetime import datetime, timezone
from sqlmodel import Field, SQLModel


def get_utc_now():
    return datetime.now(timezone.utc)


class Link(SQLModel, table=True):
    __tablename__ = "links"

    short_id: str = Field(primary_key=True, max_length=8)
    longUrl: str = Field(max_length=2048)
    created_at: datetime = Field(default_factory=get_utc_now)