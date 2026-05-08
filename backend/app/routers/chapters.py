from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Chapter, ContentType
from app.schemas import ChapterContentResponse, ChapterDetail, ChapterListResponse, ChapterSummary

router = APIRouter(prefix="/api/chapters", tags=["chapters"])


@router.get("", response_model=ChapterListResponse)
def list_chapters(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=10000),
    novel_id: Optional[int] = Query(default=None),
    content_type: Optional[ContentType] = Query(default=None),
    db: Session = Depends(get_db),
) -> ChapterListResponse:
    query = select(Chapter)

    if novel_id is not None:
        query = query.where(Chapter.novel_id == novel_id)
    if content_type is not None:
        query = query.where(Chapter.content_type == content_type)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0

    rows = db.scalars(
        query.order_by(Chapter.crawled_at.desc(), Chapter.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return ChapterListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[ChapterSummary.model_validate(row) for row in rows],
    )


@router.get("/{chapter_id}", response_model=ChapterDetail)
def get_chapter_detail(chapter_id: int, db: Session = Depends(get_db)) -> ChapterDetail:
    chapter = db.get(Chapter, chapter_id)
    if chapter is None:
        raise HTTPException(status_code=404, detail="Chapter not found")
    return ChapterDetail.model_validate(chapter)


@router.get("/{chapter_id}/content", response_model=ChapterContentResponse)
def get_chapter_content(chapter_id: int, db: Session = Depends(get_db)) -> ChapterContentResponse:
    chapter = db.get(Chapter, chapter_id)
    if chapter is None:
        raise HTTPException(status_code=404, detail="Chapter not found")
    if chapter.content_type != ContentType.NOVEL_TEXT:
        raise HTTPException(status_code=400, detail="This chapter is not text content")
    if not chapter.content:
        raise HTTPException(status_code=404, detail="Text content not available")

    return ChapterContentResponse(
        id=chapter.id,
        title=chapter.title,
        content=chapter.content,
        word_count=chapter.word_count,
    )
