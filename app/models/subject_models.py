from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class SubjectCreate(BaseModel):
    subject_name: str
    subject_type: str
    class_id: str
    mongo_id: Optional[str] = None


class SubjectResponse(BaseModel):
    subject_id: str
    subject_name: str
    subject_type: str
    class_id: str
    minio_url: Optional[str] = None
    mongo_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
