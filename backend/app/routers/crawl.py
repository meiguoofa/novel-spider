from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.models import CrawlTask, CrawlTaskStatus
from app.schemas import (
    CrawlStartRequest,
    CrawlStartResponse,
    CrawlTaskListResponse,
    CrawlTaskRead,
    ExportFileResponse,
    ResolveTargetRequest,
    ResolveTargetResponse,
)
from scraper.registry import get_adapter_by_name, pick_adapter_for_url

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXPORT_ROOT = PROJECT_ROOT / "media" / "exports"

router = APIRouter(prefix="/api/crawl", tags=["crawl"])


def _run_crawl_task(
    task_id: int,
    source_site: str,
    max_pages: int,
    target_url: str | None,
    selected_novel: str | None,
) -> None:
    adapter = get_adapter_by_name(source_site)
    if adapter is None:
        db = SessionLocal()
        try:
            task = db.get(CrawlTask, task_id)
            if task is not None:
                task.status = CrawlTaskStatus.FAILED
                task.completed_at = datetime.utcnow()
                task.error_log = f"Unknown source site: {source_site}"
                db.commit()
        finally:
            db.close()
        return

    try:
        asyncio.run(
            adapter.crawl_task(
                task_id=task_id,
                max_pages=max_pages,
                target_url=target_url,
                selected_novel=selected_novel,
            )
        )
    except Exception as exc:  # noqa: BLE001
        db = SessionLocal()
        try:
            task = db.get(CrawlTask, task_id)
            if task is not None:
                task.status = CrawlTaskStatus.FAILED
                task.completed_at = datetime.utcnow()
                task.error_log = str(exc)
                db.commit()
        finally:
            db.close()


def _select_adapter(source_site: str, target_url: str | None):
    requested = (source_site or "auto").strip().lower()
    if requested and requested != "auto":
        adapter = get_adapter_by_name(requested)
        if adapter is None:
            raise HTTPException(status_code=400, detail=f"Unsupported source_site: {source_site}")
        return adapter

    if target_url:
        return pick_adapter_for_url(target_url)

    fallback = get_adapter_by_name("mingxx")
    if fallback is None:
        raise HTTPException(status_code=500, detail="Default adapter not available")
    return fallback


@router.post("/resolve-target", response_model=ResolveTargetResponse)
def resolve_crawl_target(request: ResolveTargetRequest) -> ResolveTargetResponse:
    adapter = _select_adapter("auto", request.target_url)
    try:
        resolution = asyncio.run(adapter.resolve_target(request.target_url, max_pages=request.max_pages))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return ResolveTargetResponse(
        mode=resolution.mode,
        normalized_url=resolution.normalized_url,
        novel_title=resolution.novel_title,
        candidates=[
            {"novel_title": item.novel_title, "chapter_hits": item.chapter_hits, "sample_url": item.sample_url}
            for item in (resolution.candidates or [])
        ],
    )


@router.post("/start", response_model=CrawlStartResponse)
def start_crawl_task(
    request: CrawlStartRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> CrawlStartResponse:
    target_url = request.target_url.strip() if request.target_url else None
    selected_novel = request.selected_novel.strip() if request.selected_novel else None
    adapter = _select_adapter(request.source_site, target_url)

    if target_url:
        try:
            resolution = asyncio.run(adapter.resolve_target(target_url, max_pages=min(request.max_pages, 8)))
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if resolution.mode == "select" and not selected_novel:
            raise HTTPException(status_code=400, detail="selected_novel is required for listing URLs")

    task = CrawlTask(
        source_site=adapter.name,
        task_type=request.task_type,
        status=CrawlTaskStatus.PENDING,
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    background_tasks.add_task(
        _run_crawl_task,
        task.id,
        adapter.name,
        request.max_pages,
        target_url,
        selected_novel,
    )

    return CrawlStartResponse(task_id=task.id, message="Crawl task started")


@router.get("/tasks", response_model=CrawlTaskListResponse)
def list_crawl_tasks(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=10000),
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


@router.get("/tasks/{task_id}/export", response_model=ExportFileResponse)
def get_task_export(task_id: int, db: Session = Depends(get_db)) -> ExportFileResponse:
    task = db.get(CrawlTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Crawl task not found")

    export_file = _find_export_file(task_id)
    if export_file is None:
        return ExportFileResponse(task_id=task_id, available=False)

    return ExportFileResponse(
        task_id=task_id,
        available=True,
        file_name=export_file.name,
        file_size=export_file.stat().st_size,
        download_url=f"/api/crawl/tasks/{task_id}/export/download",
    )


@router.get("/tasks/{task_id}/export/download")
def download_task_export(task_id: int, db: Session = Depends(get_db)) -> FileResponse:
    task = db.get(CrawlTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Crawl task not found")

    export_file = _find_export_file(task_id)
    if export_file is None:
        raise HTTPException(status_code=404, detail="Export not ready")

    return FileResponse(
        path=export_file,
        media_type="application/zip",
        filename=export_file.name,
    )


def _find_export_file(task_id: int) -> Path | None:
    if not EXPORT_ROOT.exists():
        return None

    matches = sorted(EXPORT_ROOT.glob(f"**/task-{task_id}/*.zip"))
    if not matches:
        return None
    return matches[-1]
