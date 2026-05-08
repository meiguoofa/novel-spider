from __future__ import annotations

import asyncio
import hashlib
import re
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Chapter, ContentType, CrawlTask, CrawlTaskStatus, Novel
from scraper.contracts import ScraperAdapter, TargetResolution

try:
    from scrapling.parser import Selector  # type: ignore
except Exception:  # noqa: BLE001
    Selector = None  # type: ignore[assignment]

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXPORT_DIR = PROJECT_ROOT / "media" / "exports"
CHAPTER_HINT = re.compile(r"(第\s*[0-9一二三四五六七八九十百千零两]+\s*[章节回卷]|chapter\s*\d+|ep(isode)?\s*\d+)", re.IGNORECASE)
NUMBER_HINT = re.compile(r"(\d{1,5})")
CONTENT_SELECTORS = [
    "article",
    "main",
    ".entry-content",
    ".post-content",
    ".chapter-content",
    "#content",
    ".content",
    ".article-content",
]


class GenericAdapter(ScraperAdapter):
    name = "generic"

    def supports_url(self, target_url: str) -> bool:
        parsed = urlparse(target_url if "://" in target_url else f"https://{target_url}")
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)

    async def resolve_target(self, target_url: str, max_pages: int = 4) -> TargetResolution:
        normalized = _normalize_url(target_url)
        guessed_title = _guess_title_from_url(normalized)
        return TargetResolution(mode="direct", normalized_url=normalized, novel_title=guessed_title)

    async def crawl_task(
        self,
        task_id: int,
        max_pages: int = 30,
        target_url: str | None = None,
        selected_novel: str | None = None,
    ) -> None:
        if not target_url:
            raise ValueError("target_url is required for generic adapter")
        await crawl_generic_target(
            task_id=task_id,
            target_url=target_url,
            selected_novel=selected_novel,
            max_pages=max_pages,
        )


async def crawl_generic_target(task_id: int, target_url: str, selected_novel: str | None, max_pages: int = 30) -> None:
    normalized = _normalize_url(target_url)
    db = SessionLocal()

    try:
        task = db.get(CrawlTask, task_id)
        if task is None:
            return

        task.status = CrawlTaskStatus.RUNNING
        task.started_at = datetime.utcnow()
        task.completed_at = None
        task.error_log = None
        task.total_items = 0
        task.success_count = 0
        task.fail_count = 0
        db.commit()

        async with _make_client() as client:
            landing_html = await _fetch_html(client, normalized)
            chapter_links = _extract_candidate_links(landing_html, normalized, max_pages=max_pages)

            if not chapter_links:
                # fallback: treat the given URL itself as one chapter-like page
                chapter_links = [normalized]

            task.total_items = len(chapter_links)
            db.commit()

            novel_title = (selected_novel or "").strip() or _guess_title_from_html(landing_html, normalized)
            source_site = _source_site_from_url(normalized)

            for index, link in enumerate(chapter_links, start=1):
                try:
                    chapter_html = await _fetch_html(client, link)
                    chapter_title, chapter_text, chapter_order = _extract_chapter(chapter_html, link)
                    if len(chapter_text) < 80:
                        raise ValueError("content too short for chapter")
                    _persist_text_chapter(
                        db=db,
                        source_site=source_site,
                        novel_title=novel_title,
                        novel_source_url=normalized,
                        chapter_url=link,
                        chapter_title=chapter_title,
                        chapter_text=chapter_text,
                        chapter_order=chapter_order,
                    )
                    task.success_count = index - task.fail_count
                except Exception as post_error:  # noqa: BLE001
                    task.fail_count += 1
                    _append_error(task, f"{link}: {post_error}")
                finally:
                    db.commit()
                    await asyncio.sleep(0.08)

        novel = db.scalar(select(Novel).where(Novel.source_site == source_site, Novel.source_url == normalized))
        if novel is not None:
            _refresh_total_chapters(db, novel.id)
            _build_text_zip_export(db, task_id=task_id, novel=novel)

        task.status = CrawlTaskStatus.COMPLETED
        task.completed_at = datetime.utcnow()
        if task.total_items == 0:
            _append_error(task, "no links collected")
        db.commit()
    except Exception as crawl_error:  # noqa: BLE001
        task = db.get(CrawlTask, task_id)
        if task is not None:
            task.status = CrawlTaskStatus.FAILED
            task.completed_at = datetime.utcnow()
            _append_error(task, str(crawl_error))
            db.commit()
    finally:
        db.close()


def _normalize_url(raw: str) -> str:
    value = raw.strip()
    if not value:
        raise ValueError("target_url is required")

    parsed = urlparse(value)
    if not parsed.scheme:
        parsed = urlparse(f"https://{value}")
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("target_url must be http or https")
    if not parsed.netloc:
        raise ValueError("target_url host is missing")

    return urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", parsed.query, ""))


def _source_site_from_url(url: str) -> str:
    host = urlparse(url).netloc.lower()
    cleaned = re.sub(r"[^a-z0-9.-]", "", host)
    short = cleaned[:24] if cleaned else "unknown"
    return f"g:{short}"[:32]


def _guess_title_from_url(url: str) -> str:
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    if query.get("title"):
        return query["title"][0].strip() or parsed.netloc
    tail = parsed.path.rstrip("/").split("/")[-1]
    if tail:
        return re.sub(r"[-_]+", " ", tail).strip() or parsed.netloc
    return parsed.netloc


def _guess_title_from_html(html: str, url: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for selector in ["meta[property='og:site_name']", "meta[property='og:title']", "h1", "title"]:
        node = soup.select_one(selector)
        if node is None:
            continue
        if node.name == "meta":
            text = (node.get("content") or "").strip()
        else:
            text = node.get_text(strip=True)
        if text:
            return text[:120]
    return _guess_title_from_url(url)


def _extract_candidate_links(html: str, base_url: str, max_pages: int) -> list[str]:
    anchors = _extract_anchors(html, base_url)
    if not anchors:
        return []

    base_host = urlparse(base_url).netloc
    chapter_like: list[tuple[int, str]] = []
    internal: list[tuple[int, str]] = []
    seen: set[str] = set()

    for text, href in anchors:
        parsed = urlparse(href)
        if parsed.scheme not in {"http", "https"}:
            continue
        if parsed.netloc != base_host:
            continue
        clean = urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", parsed.query, ""))
        if clean in seen:
            continue
        seen.add(clean)
        score = _score_link(text, clean)
        if score >= 2:
            chapter_like.append((_extract_order(text, clean), clean))
        else:
            internal.append((_extract_order(text, clean), clean))

    cap = max(5, min(max_pages * 30, 1200))
    if chapter_like:
        chapter_like.sort(key=lambda x: (x[0], x[1]))
        return [link for _, link in chapter_like[:cap]]

    internal.sort(key=lambda x: (x[0], x[1]))
    return [link for _, link in internal[: min(cap, 80)]]


def _extract_anchors(html: str, base_url: str) -> list[tuple[str, str]]:
    if Selector is not None:
        try:
            selector = Selector(html, url=base_url)
            links = selector.css("a::attr(href)").getall() or []
            texts = selector.css("a::text").getall() or []
            results: list[tuple[str, str]] = []
            for idx, raw_href in enumerate(links):
                href = urljoin(base_url, str(raw_href).strip())
                text = texts[idx].strip() if idx < len(texts) else ""
                if href:
                    results.append((text, href))
            if results:
                return results
        except Exception:  # noqa: BLE001
            pass

    soup = BeautifulSoup(html, "lxml")
    entries: list[tuple[str, str]] = []
    for a in soup.select("a[href]"):
        href = (a.get("href") or "").strip()
        if not href:
            continue
        entries.append((a.get_text(strip=True), urljoin(base_url, href)))
    return entries


def _score_link(text: str, href: str) -> int:
    t = (text or "").strip().lower()
    u = href.lower()
    score = 0
    if CHAPTER_HINT.search(t) or CHAPTER_HINT.search(u):
        score += 3
    if any(key in t for key in ["目录", "正文", "章节", "chapter", "episode"]):
        score += 2
    if any(key in u for key in ["chapter", "chap", "/go/?p=", "/read", "/book", "/novel"]):
        score += 1
    return score


def _extract_order(text: str, href: str) -> int:
    for candidate in [text, href]:
        m = NUMBER_HINT.search(candidate or "")
        if m:
            try:
                return int(m.group(1))
            except ValueError:
                continue
    return 10**9


def _extract_chapter(html: str, url: str) -> tuple[str, str, int]:
    soup = BeautifulSoup(html, "lxml")
    title = ""
    for selector in ["h1", "meta[property='og:title']", "title"]:
        node = soup.select_one(selector)
        if node is None:
            continue
        if node.name == "meta":
            title = (node.get("content") or "").strip()
        else:
            title = node.get_text(strip=True)
        if title:
            break
    if not title:
        title = _guess_title_from_url(url)

    best_text = ""
    for selector in CONTENT_SELECTORS:
        node = soup.select_one(selector)
        if node is None:
            continue
        text = "\n".join(line.strip() for line in node.get_text("\n").splitlines() if line.strip())
        if len(text) > len(best_text):
            best_text = text

    if not best_text:
        best_text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())

    return title[:255], best_text, _extract_order(title, url)


def _persist_text_chapter(
    db,
    source_site: str,
    novel_title: str,
    novel_source_url: str,
    chapter_url: str,
    chapter_title: str,
    chapter_text: str,
    chapter_order: int,
) -> None:
    novel = db.scalar(select(Novel).where(Novel.source_site == source_site, Novel.source_url == novel_source_url))
    if novel is None:
        novel = Novel(
            title=novel_title,
            source_site=source_site,
            source_url=novel_source_url,
            category="通用抓取",
            description=chapter_text[:800] or None,
            status="ongoing",
            total_chapters=0,
        )
        db.add(novel)
        db.flush()

    chapter = db.scalar(select(Chapter).where(Chapter.source_url == chapter_url))
    source_id = _source_id(chapter_url)
    if chapter is None:
        chapter = Chapter(
            novel_id=novel.id,
            title=chapter_title,
            content_type=ContentType.NOVEL_TEXT,
            source_url=chapter_url,
            source_id=source_id,
            chapter_order=chapter_order,
        )
        db.add(chapter)

    chapter.novel_id = novel.id
    chapter.title = chapter_title
    chapter.content_type = ContentType.NOVEL_TEXT
    chapter.source_id = source_id
    chapter.content = chapter_text
    chapter.audio_url = None
    chapter.audio_local_path = None
    chapter.images = None
    chapter.image_local_paths = []
    chapter.external_links = None
    chapter.chapter_order = chapter_order
    chapter.word_count = len(chapter_text)
    chapter.crawled_at = datetime.utcnow()


def _source_id(url: str) -> str:
    parsed = urlparse(url)
    tail = parsed.path.rstrip("/").split("/")[-1]
    if tail:
        return tail[:64]
    return hashlib.sha1(url.encode("utf-8", errors="ignore")).hexdigest()[:40]


def _refresh_total_chapters(db, novel_id: int) -> None:
    novel = db.get(Novel, novel_id)
    if novel is None:
        return
    chapter_count = db.scalar(select(func.count(Chapter.id)).where(Chapter.novel_id == novel_id))
    novel.total_chapters = int(chapter_count or 0)
    db.commit()


def _build_text_zip_export(db, task_id: int, novel: Novel) -> str | None:
    text_rows = db.scalars(
        select(Chapter)
        .where(Chapter.novel_id == novel.id, Chapter.content_type == ContentType.NOVEL_TEXT)
        .order_by(Chapter.chapter_order.asc(), Chapter.id.asc())
    ).all()
    if not text_rows:
        return None

    slug = _slugify(novel.title)
    export_root = EXPORT_DIR / slug / f"task-{task_id}"
    chapters_dir = export_root / "chapters"
    chapters_dir.mkdir(parents=True, exist_ok=True)

    for idx, chapter in enumerate(text_rows, start=1):
        safe_title = _safe_filename(chapter.title)
        file_path = chapters_dir / f"{idx:04d}-{safe_title}.txt"
        file_path.write_text(chapter.content or "", encoding="utf-8")

    zip_path = export_root / f"{slug}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for txt in sorted(chapters_dir.glob("*.txt")):
            zf.write(txt, arcname=f"chapters/{txt.name}")

    return str(zip_path.relative_to(PROJECT_ROOT))


def _slugify(value: str) -> str:
    slug = re.sub(r"\s+", "-", value.strip().lower())
    slug = re.sub(r"[^a-z0-9\-\u4e00-\u9fff]", "", slug)
    return slug or "unknown"


def _safe_filename(value: str) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|]", "_", value).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = cleaned[:80]
    return cleaned or "chapter"


def _append_error(task: CrawlTask, message: str) -> None:
    max_len = 4000
    new_line = f"[{datetime.utcnow().isoformat()}] {message.strip()}"
    if task.error_log:
        merged = f"{task.error_log}\n{new_line}"
    else:
        merged = new_line
    task.error_log = merged[-max_len:]


def _make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        follow_redirects=True,
        timeout=20.0,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        },
    )


async def _fetch_html(client: httpx.AsyncClient, url: str) -> str:
    response = await client.get(url)
    response.raise_for_status()
    return response.text


generic_adapter = GenericAdapter()
