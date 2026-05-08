from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import Chapter, Novel
from app.schemas import NovelDetail, NovelListItem, NovelListResponse

router = APIRouter(prefix="/api/novels", tags=["novels"])


@router.get("", response_model=NovelListResponse)
def list_novels(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=10000),
    search: Optional[str] = Query(default=None),
    source_site: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> NovelListResponse:
    query = select(Novel)

    if search:
        like = f"%{search}%"
        query = query.where(or_(Novel.title.ilike(like), Novel.description.ilike(like)))
    if source_site:
        query = query.where(Novel.source_site == source_site)
    if category:
        query = query.where(Novel.category == category)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0

    rows = db.scalars(
        query.order_by(Novel.updated_at.desc(), Novel.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return NovelListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[NovelListItem.model_validate(row) for row in rows],
    )


@router.get("/{novel_id}", response_model=NovelDetail)
def get_novel_detail(novel_id: int, db: Session = Depends(get_db)) -> NovelDetail:
    stmt = (
        select(Novel)
        .options(selectinload(Novel.chapters))
        .where(Novel.id == novel_id)
    )
    novel = db.scalar(stmt)
    if novel is None:
        raise HTTPException(status_code=404, detail="Novel not found")

    novel.chapters.sort(key=lambda item: (item.chapter_order, item.id))
    return NovelDetail.model_validate(novel)


@router.get("/{novel_id}/chapters", response_model=list[int])
def list_novel_chapter_ids(novel_id: int, db: Session = Depends(get_db)) -> list[int]:
    """Lightweight endpoint for clients that only need ordered chapter ids."""
    exists = db.scalar(select(Novel.id).where(Novel.id == novel_id))
    if exists is None:
        raise HTTPException(status_code=404, detail="Novel not found")

    chapter_ids = db.scalars(
        select(Chapter.id)
        .where(Chapter.novel_id == novel_id)
        .order_by(Chapter.chapter_order.asc(), Chapter.id.asc())
    ).all()
    return chapter_ids
