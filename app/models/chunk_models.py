from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ChunkCreate(BaseModel):
    chunk_num: int
    chunk_name: str
    chunk_des: Optional[str] = None
    lesson_id: str
    mongo_id: Optional[str] = None


class ChunkResponse(BaseModel):
    chunk_id: str
    chunk_num: int
    chunk_name: str
    chunk_des: Optional[str] = None
    lesson_id: str
    minio_url: Optional[str] = None
    mongo_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
