"""Backward-compatible re-exports. Prefer domain-specific model modules."""

from app.models.chunk_models import ChunkCreate, ChunkResponse
from app.models.class_models import ClassCreate, ClassResponse
from app.models.keyword_models import (
    ChunkKeywordLink,
    ChunkKeywordResponse,
    KeywordCreate,
    KeywordResponse,
)
from app.models.lesson_models import LessonCreate, LessonResponse
from app.models.search_models import SearchResponse, SearchResultItem
from app.models.subject_models import SubjectCreate, SubjectResponse
from app.models.topic_models import TopicCreate, TopicResponse

__all__ = [
    "ClassCreate",
    "ClassResponse",
    "SubjectCreate",
    "SubjectResponse",
    "TopicCreate",
    "TopicResponse",
    "LessonCreate",
    "LessonResponse",
    "ChunkCreate",
    "ChunkResponse",
    "KeywordCreate",
    "KeywordResponse",
    "ChunkKeywordLink",
    "ChunkKeywordResponse",
    "SearchResultItem",
    "SearchResponse",
]
