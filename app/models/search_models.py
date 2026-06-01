from typing import List, Optional

from pydantic import BaseModel


class SearchResultItem(BaseModel):
    id: str
    name: str
    type: str
    parent_name: Optional[str] = None
    parent_id: Optional[str] = None


class SearchResponse(BaseModel):
    items: List[SearchResultItem]
    total: int
    page: int
    size: int
