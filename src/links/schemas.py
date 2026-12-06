from datetime import datetime
from pydantic import BaseModel, HttpUrl

class LinkCreate(BaseModel):
    longUrl: HttpUrl

class LinkResponse(BaseModel):
    short_id: str
    shortUrl: HttpUrl
    longUrl: HttpUrl
    created_at: datetime