from __future__ import annotations

import asyncio
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.models import CrawlTask, CrawlTaskStatus
from app.schemas import CrawlStartRequest, CrawlStartResponse, CrawlTaskListResponse, CrawlTaskRead
from scraper.mingxx import crawl_mingxx

router = APIRouter(prefix="/api/crawl", tags=["crawl"])


def _run_crawl_task(task_id: int, source_site: str, max_pages: int) -> None:
    if source_site != "mingxx":
        db = SessionLocal()
        try:
            task = db.get(CrawlTask, task_id)
            if task is not None:
                task.status = CrawlTaskStatus.FAILED
                task.completed_at = datetime.utcnow()
                task.error_log = "Source site not supported yet in MVP"
                db.commit()
        finally:
            db.close()
        return

    asyncio.run(crawl_mingxx(task_id=task_id, max_pages=max_pages))


@router.post("/start", response_model=CrawlStartResponse)
def start_crawl_task(
    request: CrawlStartRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> CrawlStartResponse:
    task = CrawlTask(
        source_site=request.source_site,
        task_type=request.task_type,
        status=CrawlTaskStatus.PENDING,
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    background_tasks.add_task(_run_crawl_task, task.id, request.source_site, request.max_pages)

    return CrawlStartResponse(task_id=task.id, message="Crawl task started")


@router.get("/tasks", response_model=CrawlTaskListResponse)
def list_crawl_tasks(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> CrawlTaskListResponse:
    query = select(CrawlTask)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0

    rows = db.scalars(
        query.order_by(CrawlTask.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()

    return CrawlTaskListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[CrawlTaskRead.model_validate(row) for row in rows],
    )


@router.get("/tasks/{task_id}", response_model=CrawlTaskRead)
def get_crawl_task(task_id: int, db: Session = Depends(get_db)) -> CrawlTaskRead:
    task = db.get(CrawlTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Crawl task not found")
    return CrawlTaskRead.model_validate(task)
