from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ClassCreate(BaseModel):
    class_name: str
    mongo_id: Optional[str] = None


class ClassResponse(BaseModel):
    class_id: str
    class_name: str
    minio_url: Optional[str] = None
    mongo_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
