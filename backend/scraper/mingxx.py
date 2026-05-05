from __future__ import annotations

import asyncio
import hashlib
import random
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urljoin, urlparse

import aiofiles
import httpx
from bs4 import BeautifulSoup
from playwright.async_api import Browser, BrowserContext, async_playwright
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Chapter, ContentType, CrawlTask, CrawlTaskStatus, Novel

SOURCE_SITE = "mingxx"
BASE_URL = "https://mingxx.cc/go/"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
MEDIA_ROOT = PROJECT_ROOT / "media"
AUDIO_DIR = MEDIA_ROOT / "audio"
IMAGE_DIR = MEDIA_ROOT / "images"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
]

CHAPTER_NUMBER_PATTERN = re.compile(r"第([0-9一二三四五六七八九十百千零两]+)[章节回集]")


@dataclass(slots=True)
class ParsedPost:
    source_url: str
    source_id: str
    post_title: str
    novel_title: str
    chapter_order: int
    category: str
    content_type: ContentType
    content: Optional[str]
    audio_url: Optional[str]
    images: list[str]
    external_links: list[str]
    cover_image: Optional[str]
    published_at: Optional[datetime]


async def crawl_mingxx(task_id: int, max_pages: int = 1) -> None:
    """Run mingxx crawl task and persist results into the database."""
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)

    db = SessionLocal()
    touched_novel_ids: set[int] = set()

    try:
        task = db.get(CrawlTask, task_id)
        if task is None:
            return

        task.status = CrawlTaskStatus.RUNNING
        task.started_at = datetime.utcnow()
        task.error_log = None
        db.commit()

        async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as http_client:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=True)
                context = await _new_context(browser)
                try:
                    posts = await _collect_post_links(context, max_pages=max_pages)
                    task.total_items = len(posts)
                    db.commit()

                    for index, post_url in enumerate(posts, start=1):
                        try:
                            parsed = await _parse_post(context, post_url)
                            await _persist_post(db, parsed, http_client)
                            novel = db.scalar(
                                select(Novel).where(Novel.source_site == SOURCE_SITE, Novel.title == parsed.novel_title)
                            )
                            if novel:
                                touched_novel_ids.add(novel.id)
                            task.success_count = index - task.fail_count
                        except Exception as post_error:  # noqa: BLE001
                            task.fail_count += 1
                            _append_error(task, f"{post_url}: {post_error}")
                        finally:
                            db.commit()
                            await asyncio.sleep(random.uniform(1.0, 3.0))
                finally:
                    await context.close()
                    await browser.close()

        for novel_id in touched_novel_ids:
            _refresh_total_chapters(db, novel_id)

        task.status = CrawlTaskStatus.COMPLETED
        task.completed_at = datetime.utcnow()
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


async def _new_context(browser: Browser) -> BrowserContext:
    ua = random.choice(USER_AGENTS)
    return await browser.new_context(user_agent=ua, viewport={"width": 1366, "height": 768})


async def _collect_post_links(context: BrowserContext, max_pages: int) -> list[str]:
    links: list[str] = []
    seen: set[str] = set()
    page = await context.new_page()

    try:
        for page_no in range(1, max_pages + 1):
            page_url = BASE_URL if page_no == 1 else f"{BASE_URL}page/{page_no}/"
            await page.goto(page_url, wait_until="domcontentloaded", timeout=60000)
            html = await page.content()
            soup = BeautifulSoup(html, "lxml")

            for anchor in soup.select("h2.entry-title a, article h2 a, article a[href*='?p=']"):
                href = (anchor.get("href") or "").strip()
                if not href:
                    continue
                full = urljoin(BASE_URL, href)
                if full in seen:
                    continue
                seen.add(full)
                links.append(full)

            await asyncio.sleep(random.uniform(1.0, 2.0))
    finally:
        await page.close()

    return links


async def _parse_post(context: BrowserContext, post_url: str) -> ParsedPost:
    page = await context.new_page()
    try:
        await page.goto(post_url, wait_until="domcontentloaded", timeout=60000)
        html = await page.content()
    finally:
        await page.close()

    soup = BeautifulSoup(html, "lxml")

    title = _text_of_first(soup, ["h1.entry-title", "h1", ".post-title"]) or "Untitled"
    category = _text_of_first(soup, [".cat-links a", ".entry-categories a", "a[rel='category tag']"]) or "未分类"
    content_node = soup.select_one(".entry-content") or soup.select_one("article") or soup

    content_text = "\n".join(line.strip() for line in content_node.get_text("\n").splitlines() if line.strip())

    audio_url = _extract_audio_url(content_node, post_url)
    image_urls = _extract_image_urls(content_node, post_url)
    external_links = _extract_external_links(content_node, post_url)
    content_type = _detect_content_type(category, content_text, audio_url, image_urls, external_links)

    novel_title, chapter_order = _derive_novel_title_and_order(title)
    source_id = _extract_source_id(post_url)
    published_at = _parse_published_at(soup)

    return ParsedPost(
        source_url=post_url,
        source_id=source_id,
        post_title=title,
        novel_title=novel_title,
        chapter_order=chapter_order,
        category=category,
        content_type=content_type,
        content=content_text if content_type == ContentType.NOVEL_TEXT else None,
        audio_url=audio_url,
        images=image_urls,
        external_links=external_links,
        cover_image=image_urls[0] if image_urls else None,
        published_at=published_at,
    )


async def _persist_post(db: Session, parsed: ParsedPost, http_client: httpx.AsyncClient) -> None:
    novel = db.scalar(select(Novel).where(Novel.source_site == SOURCE_SITE, Novel.title == parsed.novel_title))
    if novel is None:
        novel = Novel(
            title=parsed.novel_title,
            source_site=SOURCE_SITE,
            source_url=f"{BASE_URL}?series={_slugify(parsed.novel_title)}",
            category=parsed.category,
            cover_image=parsed.cover_image,
            description=(parsed.content or "")[:800] or None,
            status="ongoing",
            total_chapters=0,
        )
        db.add(novel)
        db.flush()
    else:
        if parsed.cover_image and not novel.cover_image:
            novel.cover_image = parsed.cover_image
        novel.category = parsed.category or novel.category
        novel.updated_at = datetime.utcnow()

    chapter = db.scalar(select(Chapter).where(Chapter.source_url == parsed.source_url))
    if chapter is None:
        chapter = Chapter(
            novel_id=novel.id,
            title=parsed.post_title,
            content_type=parsed.content_type,
            source_url=parsed.source_url,
            source_id=parsed.source_id,
            chapter_order=parsed.chapter_order,
        )
        db.add(chapter)

    audio_local_path: Optional[str] = None
    if parsed.audio_url:
        audio_local_path = await _download_file(http_client, parsed.audio_url, AUDIO_DIR)

    image_local_paths: list[str] = []
    for image_url in parsed.images:
        local = await _download_file(http_client, image_url, IMAGE_DIR)
        if local:
            image_local_paths.append(local)

    chapter.novel_id = novel.id
    chapter.title = parsed.post_title
    chapter.content_type = parsed.content_type
    chapter.source_id = parsed.source_id
    chapter.content = parsed.content if parsed.content_type == ContentType.NOVEL_TEXT else None
    chapter.audio_url = parsed.audio_url
    chapter.audio_local_path = audio_local_path
    chapter.images = parsed.images or None
    chapter.image_local_paths = image_local_paths
    chapter.external_links = parsed.external_links or None
    chapter.chapter_order = parsed.chapter_order
    chapter.word_count = len(parsed.content) if parsed.content else None
    chapter.published_at = parsed.published_at
    chapter.crawled_at = datetime.utcnow()


def _refresh_total_chapters(db: Session, novel_id: int) -> None:
    novel = db.get(Novel, novel_id)
    if novel is None:
        return
    chapter_count = db.scalar(select(func.count(Chapter.id)).where(Chapter.novel_id == novel_id))
    novel.total_chapters = int(chapter_count or 0)
    db.commit()


def _append_error(task: CrawlTask, message: str) -> None:
    max_len = 4000
    new_line = f"[{datetime.utcnow().isoformat()}] {message.strip()}"
    if task.error_log:
        merged = f"{task.error_log}\n{new_line}"
    else:
        merged = new_line
    task.error_log = merged[-max_len:]


def _extract_audio_url(content_node: BeautifulSoup, base_url: str) -> Optional[str]:
    audio_source = content_node.select_one("audio source[src]")
    if audio_source and audio_source.get("src"):
        return urljoin(base_url, audio_source["src"].strip())

    audio_tag = content_node.select_one("audio[src]")
    if audio_tag and audio_tag.get("src"):
        return urljoin(base_url, audio_tag["src"].strip())

    mp3_link = content_node.select_one("a[href$='.mp3']")
    if mp3_link and mp3_link.get("href"):
        return urljoin(base_url, mp3_link["href"].strip())

    return None


def _extract_image_urls(content_node: BeautifulSoup, base_url: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()

    for img in content_node.select("img"):
        candidate = (img.get("data-src") or img.get("src") or "").strip()
        if not candidate:
            continue
        full = urljoin(base_url, candidate)
        if full in seen:
            continue
        seen.add(full)
        urls.append(full)

    return urls


def _extract_external_links(content_node: BeautifulSoup, base_url: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()

    for a in content_node.select("a[href]"):
        href = (a.get("href") or "").strip()
        if not href:
            continue
        full = urljoin(base_url, href)
        parsed = urlparse(full)
        if parsed.scheme not in {"http", "https"}:
            continue
        if parsed.netloc.endswith("mingxx.cc"):
            continue
        if full in seen:
            continue
        seen.add(full)
        urls.append(full)

    return urls


def _detect_content_type(
    category: str,
    content_text: str,
    audio_url: Optional[str],
    images: list[str],
    external_links: list[str],
) -> ContentType:
    category_text = (category or "").lower()

    if audio_url or "有声" in category_text:
        return ContentType.AUDIO
    if images and ("图" in category or "美" in category or len(images) >= 3):
        return ContentType.IMAGE_SET
    if external_links and not content_text:
        return ContentType.EXTERNAL_LINK
    return ContentType.NOVEL_TEXT


def _derive_novel_title_and_order(post_title: str) -> tuple[str, int]:
    cleaned = re.sub(r"\s+", " ", post_title).strip()
    match = CHAPTER_NUMBER_PATTERN.search(cleaned)
    if not match:
        return cleaned, 0

    prefix = cleaned[: match.start()].strip(" -_：:【[]】")
    chapter_number_raw = match.group(1)
    chapter_order = _parse_chapter_number(chapter_number_raw)
    return (prefix or cleaned), chapter_order


def _parse_chapter_number(value: str) -> int:
    if value.isdigit():
        return int(value)

    mapping = {
        "零": 0,
        "一": 1,
        "二": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
    }

    if value == "十":
        return 10

    total = 0
    if "十" in value:
        parts = value.split("十", 1)
        tens = mapping.get(parts[0], 1) if parts[0] else 1
        units = mapping.get(parts[1], 0) if parts[1] else 0
        total = tens * 10 + units
        return total

    for ch in value:
        if ch in mapping:
            total = total * 10 + mapping[ch]
        else:
            return 0
    return total


def _extract_source_id(post_url: str) -> str:
    parsed = urlparse(post_url)
    qs = parse_qs(parsed.query)
    if "p" in qs and qs["p"]:
        return qs["p"][0]

    path = parsed.path.rstrip("/").split("/")
    tail = path[-1] if path else ""
    return tail or post_url


def _parse_published_at(soup: BeautifulSoup) -> Optional[datetime]:
    node = soup.select_one("time[datetime]")
    if node and node.get("datetime"):
        return _safe_parse_datetime(node["datetime"])

    text = _text_of_first(soup, ["time", ".post-date", ".entry-date"])
    if text:
        return _safe_parse_datetime(text)

    return None


def _safe_parse_datetime(value: str) -> Optional[datetime]:
    raw = value.strip().replace("Z", "+00:00")
    for candidate in [raw, raw.replace("/", "-")]:
        try:
            return datetime.fromisoformat(candidate)
        except ValueError:
            continue

    match = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", raw)
    if match:
        year, month, day = map(int, match.groups())
        try:
            return datetime(year=year, month=month, day=day)
        except ValueError:
            return None

    return None


def _text_of_first(soup: BeautifulSoup, selectors: list[str]) -> Optional[str]:
    for selector in selectors:
        node = soup.select_one(selector)
        if node:
            text = node.get_text(strip=True)
            if text:
                return text
    return None


async def _download_file(client: httpx.AsyncClient, media_url: str, target_dir: Path) -> Optional[str]:
    parsed = urlparse(media_url)
    ext = Path(parsed.path).suffix.lower() or ".bin"
    name_seed = media_url.encode("utf-8", errors="ignore")
    filename = f"{hashlib.sha256(name_seed).hexdigest()[:24]}{ext}"
    local_path = target_dir / filename

    if local_path.exists():
        return str(local_path.relative_to(PROJECT_ROOT))

    response = await client.get(media_url)
    response.raise_for_status()

    async with aiofiles.open(local_path, "wb") as f:
        await f.write(response.content)

    await asyncio.sleep(random.uniform(0.2, 0.6))
    return str(local_path.relative_to(PROJECT_ROOT))


def _slugify(value: str) -> str:
    slug = re.sub(r"\s+", "-", value.strip().lower())
    slug = re.sub(r"[^a-z0-9\-\u4e00-\u9fff]", "", slug)
    return slug or "unknown"
