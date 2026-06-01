from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class LessonCreate(BaseModel):
    lesson_num: int
    lesson_name: str
    lesson_type: Optional[str] = None
    lesson_des: Optional[str] = None
    topic_id: str
    minio_url: Optional[str] = None
    mongo_id: Optional[str] = None


class LessonResponse(BaseModel):
    lesson_id: str
    lesson_num: int
    lesson_name: str
    lesson_type: Optional[str] = None
    lesson_des: Optional[str] = None
    topic_id: str
    minio_url: Optional[str] = None
    mongo_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
