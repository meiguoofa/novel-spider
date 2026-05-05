from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models import ContentType, CrawlTaskStatus, CrawlTaskType


class ChapterSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    novel_id: Optional[int]
    title: str
    content_type: ContentType
    source_url: str
    source_id: str
    chapter_order: int
    word_count: Optional[int]
    published_at: Optional[datetime]
    crawled_at: datetime


class NovelListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    source_site: str
    source_url: str
    category: str
    cover_image: Optional[str]
    description: Optional[str]
    author: Optional[str]
    status: str
    total_chapters: int
    created_at: datetime
    updated_at: datetime


class NovelDetail(NovelListItem):
    chapters: list[ChapterSummary] = Field(default_factory=list)


class NovelListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[NovelListItem]


class ChapterDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    novel_id: Optional[int]
    title: str
    content_type: ContentType
    source_url: str
    source_id: str
    content: Optional[str]
    audio_url: Optional[str]
    audio_local_path: Optional[str]
    images: Optional[list[str]]
    image_local_paths: list[str]
    external_links: Optional[list[str]]
    chapter_order: int
    word_count: Optional[int]
    published_at: Optional[datetime]
    crawled_at: datetime


class ChapterContentResponse(BaseModel):
    id: int
    title: str
    content: str
    word_count: Optional[int]


class ChapterListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[ChapterSummary]


class CrawlTaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_site: str
    task_type: CrawlTaskType
    status: CrawlTaskStatus
    total_items: int
    success_count: int
    fail_count: int
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    error_log: Optional[str]


class CrawlTaskListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[CrawlTaskRead]


class CrawlStartRequest(BaseModel):
    source_site: str = Field(default="mingxx", pattern=r"^(mingxx|sis)$")
    task_type: CrawlTaskType = CrawlTaskType.INCREMENTAL
    max_pages: int = Field(default=1, ge=1, le=100)


class CrawlStartResponse(BaseModel):
    task_id: int
    message: str
