from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Chapter, ContentType, Novel
from app.schemas import StatsResponse

router = APIRouter(prefix="/api", tags=["stats"])


@router.get("/stats", response_model=StatsResponse)
def get_stats(db: Session = Depends(get_db)) -> StatsResponse:
    total_novels = db.scalar(select(func.count(Novel.id))) or 0
    total_chapters = db.scalar(select(func.count(Chapter.id))) or 0
    audio_count = db.scalar(select(func.count(Chapter.id)).where(Chapter.content_type == ContentType.AUDIO)) or 0
    image_set_count = db.scalar(
        select(func.count(Chapter.id)).where(Chapter.content_type == ContentType.IMAGE_SET)
    ) or 0

    since = datetime.utcnow() - timedelta(days=7)
    recent_rows = db.execute(
        select(func.date(Chapter.crawled_at), func.count(Chapter.id))
        .where(Chapter.crawled_at >= since)
        .group_by(func.date(Chapter.crawled_at))
        .order_by(func.date(Chapter.crawled_at).asc())
    ).all()

    recent_chapters = [
        {"date": str(date_value), "count": int(count_value)}
        for date_value, count_value in recent_rows
    ]

    return StatsResponse(
        total_novels=int(total_novels),
        total_chapters=int(total_chapters),
        audio_count=int(audio_count),
        image_set_count=int(image_set_count),
        recent_chapters=recent_chapters,
    )
