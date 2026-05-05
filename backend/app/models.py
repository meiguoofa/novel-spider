from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from sqlalchemy import DateTime, Enum as SQLEnum, ForeignKey, Integer, JSON, String, Text, func
from sqlalchemy.ext.mutable import MutableList
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class ContentType(str, Enum):
    NOVEL_TEXT = "novel_text"
    AUDIO = "audio"
    IMAGE_SET = "image_set"
    EXTERNAL_LINK = "external_link"


class CrawlTaskType(str, Enum):
    FULL = "full"
    INCREMENTAL = "incremental"
    SINGLE = "single"


class CrawlTaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class Novel(Base):
    __tablename__ = "novels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    source_site: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source_url: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    category: Mapped[str] = mapped_column(String(128), nullable=False, default="未分类")
    cover_image: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    author: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ongoing")
    total_chapters: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    chapters: Mapped[list[Chapter]] = relationship(
        "Chapter",
        back_populates="novel",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Chapter(Base):
    __tablename__ = "chapters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    novel_id: Mapped[Optional[int]] = mapped_column(ForeignKey("novels.id", ondelete="SET NULL"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    content_type: Mapped[ContentType] = mapped_column(SQLEnum(ContentType), nullable=False, index=True)
    source_url: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    audio_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    audio_local_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    images: Mapped[Optional[list[str]]] = mapped_column(MutableList.as_mutable(JSON), nullable=True)
    image_local_paths: Mapped[list[str]] = mapped_column(MutableList.as_mutable(JSON), nullable=False, default=list)
    external_links: Mapped[Optional[list[str]]] = mapped_column(MutableList.as_mutable(JSON), nullable=True)
    chapter_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    word_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    crawled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    novel: Mapped[Optional[Novel]] = relationship("Novel", back_populates="chapters")


class CrawlTask(Base):
    __tablename__ = "crawl_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    source_site: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    task_type: Mapped[CrawlTaskType] = mapped_column(SQLEnum(CrawlTaskType), nullable=False)
    status: Mapped[CrawlTaskStatus] = mapped_column(SQLEnum(CrawlTaskStatus), nullable=False, default=CrawlTaskStatus.PENDING)
    total_items: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    success_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fail_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error_log: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
