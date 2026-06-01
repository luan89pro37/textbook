from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class TopicCreate(BaseModel):
    topic_num: int
    topic_name: str
    subject_id: str
    mongo_id: Optional[str] = None


class TopicResponse(BaseModel):
    topic_id: str
    topic_num: int
    topic_name: str
    subject_id: str
    minio_url: Optional[str] = None
    mongo_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
