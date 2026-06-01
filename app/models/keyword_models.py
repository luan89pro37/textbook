from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class KeywordCreate(BaseModel):
    keyword_name: str
    keyword_slug: Optional[str] = None
    mongo_id: Optional[str] = None


class KeywordResponse(BaseModel):
    keyword_id: str
    keyword_name: str
    keyword_slug: str
    mongo_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ChunkKeywordLink(BaseModel):
    chunk_id: str
    keyword_id: str
    mongo_id: Optional[str] = None


class ChunkKeywordResponse(BaseModel):
    chunk_id: str
    keyword_id: str
    mongo_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
