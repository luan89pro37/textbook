from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class AiPdfJobCreate(BaseModel):
    book_name: str
    class_name: str
    subject_name: str
    subject_type: str = "schoolbook"


class AiPdfJobResponse(BaseModel):
    job_id: str
    book_name: str
    class_name: str
    subject_name: str
    subject_type: str
    status: str
    stage: Optional[str] = None
    message: Optional[str] = None
    source_object_key: Optional[str] = None
    source_minio_url: Optional[str] = None
    error_message: Optional[str] = None
    topic_count: int = 0
    lesson_count: int = 0
    chunk_count: int = 0
    topics_approved: bool = False
    lessons_approved: bool = False
    chunks_approved: bool = False
    imported_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    can_review_topics: bool = False
    can_review_lessons: bool = False
    can_review_chunks: bool = False
    can_import: bool = False


class AiPdfStatusResponse(BaseModel):
    job_id: str
    status: str
    stage: Optional[str] = None
    message: Optional[str] = None
    percent: Optional[float] = None
    topic_count: int = 0
    lesson_count: int = 0
    chunk_count: int = 0
    topics_approved: bool = False
    lessons_approved: bool = False
    chunks_approved: bool = False
    can_review_topics: bool = False
    can_review_lessons: bool = False
    can_review_chunks: bool = False
    error_message: Optional[str] = None


class AiPdfTopicItem(BaseModel):
    topic_num: int
    topic_name: str
    start: Optional[int] = None
    end: Optional[int] = None
    raw_heading: Optional[str] = None
    raw_title: Optional[str] = None
    approved: bool = False
    topic_minio_url: Optional[str] = None
    minio_url: Optional[str] = None
    mongo_id: Optional[str] = None
    topic_object_key: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class AiPdfTopicsPayload(BaseModel):
    topics: list[AiPdfTopicItem] = Field(default_factory=list)


class AiPdfLessonItem(BaseModel):
    topic_num: int
    lesson_num: int
    lesson_name: str
    lesson_type: Optional[str] = None
    approved: bool = False
    start: Optional[int] = None
    end: Optional[int] = None
    start_page: Optional[int] = None
    end_page: Optional[int] = None
    lesson_object_key: Optional[str] = None
    lesson_minio_url: Optional[str] = None
    minio_url: Optional[str] = None
    mongo_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class AiPdfLessonsPayload(BaseModel):
    lessons: list[AiPdfLessonItem] = Field(default_factory=list)


class AiPdfChunkItem(BaseModel):
    topic_num: int
    lesson_num: int
    chunk_num: int
    chunk_name: str
    start: Optional[int] = None
    end: Optional[int] = None
    chunk_des: Optional[str] = None
    approved: bool = False
    chunk_object_key: Optional[str] = None
    chunk_minio_url: Optional[str] = None
    minio_url: Optional[str] = None
    mongo_id: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class AiPdfChunksPayload(BaseModel):
    chunks: list[AiPdfChunkItem] = Field(default_factory=list)


class AiPdfImportResponse(BaseModel):
    ok: bool = True
    job_id: str
    class_name: str
    subject_name: str
    imported: dict[str, int]
    topic_keys: int = 0
    lesson_keys: int = 0


class AiPdfGenericResponse(BaseModel):
    ok: bool = True
    message: Optional[str] = None
    data: Optional[dict[str, Any]] = None
