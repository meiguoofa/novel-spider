from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Chapter, ContentType, Novel

router = APIRouter(prefix="/api", tags=["stats"])


@router.get("/stats")
def get_stats(db: Session = Depends(get_db)) -> dict[str, int]:
    total_novels = db.scalar(select(func.count(Novel.id))) or 0
    total_chapters = db.scalar(select(func.count(Chapter.id))) or 0
    audio_count = db.scalar(select(func.count(Chapter.id)).where(Chapter.content_type == ContentType.AUDIO)) or 0
    image_set_count = db.scalar(
        select(func.count(Chapter.id)).where(Chapter.content_type == ContentType.IMAGE_SET)
    ) or 0

    return {
        "total_novels": int(total_novels),
        "total_chapters": int(total_chapters),
        "audio_count": int(audio_count),
        "image_set_count": int(image_set_count),
    }
