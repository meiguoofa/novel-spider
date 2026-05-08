from __future__ import annotations

import asyncio
import hashlib
import random
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse

import aiofiles
import httpx
from bs4 import BeautifulSoup, Tag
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
EXPORT_DIR = MEDIA_ROOT / "exports"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
]

CHAPTER_NUMBER_PATTERN = re.compile(r"第([0-9一二三四五六七八九十百千零两]+)[章节回集]")
POST_ID_PATTERN = re.compile(r"[?&]p=(\d+)")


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


@dataclass(slots=True)
class CandidateNovel:
    novel_title: str
    chapter_hits: int
    sample_url: str


@dataclass(slots=True)
class TargetResolution:
    mode: str
    normalized_url: str
    novel_title: Optional[str] = None
    candidates: Optional[list[CandidateNovel]] = None


def _make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        follow_redirects=True,
        timeout=30.0,
        headers={"User-Agent": random.choice(USER_AGENTS)},
    )


async def resolve_target(target_url: str, max_pages: int = 4) -> TargetResolution:
    normalized = _normalize_target_url(target_url)
    parsed = urlparse(normalized)
    query = parse_qs(parsed.query)

    if query.get("p"):
        parsed_post = await _parse_post(normalized)
        return TargetResolution(mode="direct", normalized_url=normalized, novel_title=parsed_post.novel_title)

    candidates = await _collect_novel_candidates(normalized, max_pages=max_pages)
    return TargetResolution(mode="select", normalized_url=normalized, candidates=candidates)


async def crawl_mingxx(task_id: int, max_pages: int = 1) -> None:
    """Legacy crawl mode: crawl list pages directly."""
    links = await _collect_listing_post_links(BASE_URL, max_pages=max_pages)
    await _crawl_and_persist(task_id=task_id, post_urls=links, task_label=f"listing:{BASE_URL}")


async def crawl_mingxx_target(
    task_id: int,
    target_url: str,
    novel_title: Optional[str] = None,
    max_pages: int = 30,
) -> None:
    resolution = await resolve_target(target_url=target_url, max_pages=min(max_pages, 8))

    chosen_title = novel_title.strip() if novel_title else resolution.novel_title
    if not chosen_title:
        raise ValueError("Target URL requires selected novel title")

    listing_source = BASE_URL if resolution.mode == "direct" else resolution.normalized_url
    post_urls = await _collect_post_links_for_novel(
        listing_url=listing_source,
        novel_title=chosen_title,
        max_pages=max_pages,
    )
    if not post_urls:
        raise ValueError(f"No chapters found for novel '{chosen_title}'")

    await _crawl_and_persist(task_id=task_id, post_urls=post_urls, task_label=f"novel:{chosen_title}")


async def _crawl_and_persist(task_id: int, post_urls: list[str], task_label: str) -> None:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)

    db = SessionLocal()
    touched_novel_titles: set[str] = set()

    try:
        task = db.get(CrawlTask, task_id)
        if task is None:
            return

        task.status = CrawlTaskStatus.RUNNING
        task.started_at = datetime.utcnow()
        task.completed_at = None
        task.error_log = None
        task.total_items = len(post_urls)
        task.success_count = 0
        task.fail_count = 0
        db.commit()

        async with _make_client() as client:
            for index, post_url in enumerate(post_urls, start=1):
                try:
                    parsed = await _parse_post(post_url, client=client)
                    await _persist_post(db, parsed, client)
                    touched_novel_titles.add(parsed.novel_title)
                    task.success_count = index - task.fail_count
                except Exception as post_error:  # noqa: BLE001
                    task.fail_count += 1
                    _append_error(task, f"{post_url}: {post_error}")
                finally:
                    db.commit()
                    await asyncio.sleep(random.uniform(0.5, 1.5))

        for title in touched_novel_titles:
            novel = db.scalar(select(Novel).where(Novel.source_site == SOURCE_SITE, Novel.title == title))
            if novel is None:
                continue
            _refresh_total_chapters(db, novel.id)
            _build_text_zip_export(db, task_id=task_id, novel=novel)

        task.status = CrawlTaskStatus.COMPLETED
        task.completed_at = datetime.utcnow()
        if task.total_items == 0:
            _append_error(task, f"No content collected for {task_label}")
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


async def _collect_novel_candidates(listing_url: str, max_pages: int = 4) -> list[CandidateNovel]:
    counts: dict[str, int] = {}
    samples: dict[str, str] = {}

    page_urls = await _compute_listing_pages(listing_url, max_pages=max_pages)
    async with _make_client() as client:
        for page_url in page_urls:
            html = await _fetch_html(client, page_url)
            soup = BeautifulSoup(html, "lxml")
            for post_title, post_url in _extract_listing_entries(soup, page_url):
                novel_title, chapter_order = _derive_novel_title_and_order(post_title)
                if chapter_order <= 0 and "前言" not in post_title:
                    continue
                counts[novel_title] = counts.get(novel_title, 0) + 1
                samples.setdefault(novel_title, post_url)

    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [
        CandidateNovel(novel_title=title, chapter_hits=hits, sample_url=samples[title])
        for title, hits in ordered[:50]
    ]


async def _collect_post_links_for_novel(listing_url: str, novel_title: str, max_pages: int = 30) -> list[str]:
    normalized_title = novel_title.strip()
    page_urls = await _compute_listing_pages(listing_url, max_pages=max_pages)
    matched: list[tuple[int, str]] = []
    seen: set[str] = set()

    async with _make_client() as client:
        for page_url in page_urls:
            html = await _fetch_html(client, page_url)
            soup = BeautifulSoup(html, "lxml")
            for post_title, post_url in _extract_listing_entries(soup, page_url):
                detected_title, chapter_order = _derive_novel_title_and_order(post_title)
                if detected_title != normalized_title:
                    continue
                if post_url in seen:
                    continue
                seen.add(post_url)
                matched.append((chapter_order, post_url))

    matched.sort(key=lambda item: (item[0], _extract_source_id(item[1])))
    return [url for _, url in matched]


async def _collect_listing_post_links(listing_url: str, max_pages: int = 1) -> list[str]:
    page_urls = await _compute_listing_pages(listing_url, max_pages=max_pages)
    links: list[str] = []
    seen: set[str] = set()

    async with _make_client() as client:
        for page_url in page_urls:
            html = await _fetch_html(client, page_url)
            soup = BeautifulSoup(html, "lxml")
            for _, post_url in _extract_listing_entries(soup, page_url):
                if post_url in seen:
                    continue
                seen.add(post_url)
                links.append(post_url)

    return links


async def _compute_listing_pages(listing_url: str, max_pages: int) -> list[str]:
    normalized = _normalize_target_url(listing_url)
    async with _make_client() as client:
        first_html = await _fetch_html(client, normalized)
    first_soup = BeautifulSoup(first_html, "lxml")

    max_found = _extract_max_page(first_soup)
    upper_bound = max(1, min(max_pages, max_found or max_pages))
    return [_set_page_num(normalized, page_no) for page_no in range(1, upper_bound + 1)]


async def _parse_post(post_url: str, client: Optional[httpx.AsyncClient] = None) -> ParsedPost:
    close_client = False
    if client is None:
        client = _make_client()
        close_client = True

    try:
        html = await _fetch_html(client, post_url)
    finally:
        if close_client:
            await client.aclose()

    soup = BeautifulSoup(html, "lxml")

    title = _text_of_first(soup, [".entry-title h1", "h1.entry-title", "h1"]) or "Untitled"
    category = _text_of_first(soup, [".entry-categories a", ".cat-links a", "a[rel='category tag']"]) or "未分类"
    content_node = soup.select_one(".yuki-entry-content") or soup.select_one(".entry-content") or soup.select_one("article") or soup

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
        if parsed.category:
            novel.category = parsed.category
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


def _build_text_zip_export(db: Session, task_id: int, novel: Novel) -> Optional[str]:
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


def _extract_listing_entries(soup: BeautifulSoup, base_url: str) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    seen: set[str] = set()

    for anchor in soup.select("h2.entry-title a, .entry-title a[href*='?p=']"):
        href = (anchor.get("href") or "").strip()
        title = anchor.get_text(strip=True)
        if not href or not title:
            continue
        full = urljoin(base_url, href)
        if full in seen:
            continue
        seen.add(full)
        entries.append((title, full))

    return entries


def _extract_max_page(soup: BeautifulSoup) -> int:
    max_page = 1
    for a in soup.select(".yuki-pagination a[href*='paged=']"):
        href = (a.get("href") or "").strip()
        page = _extract_paged_number(href)
        if page and page > max_page:
            max_page = page
    return max_page


def _extract_paged_number(url: str) -> Optional[int]:
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    if query.get("paged"):
        try:
            return int(query["paged"][0])
        except (TypeError, ValueError):
            return None
    return None


def _set_page_num(url: str, page_no: int) -> str:
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    query["paged"] = [str(page_no)]
    new_query = urlencode({k: v[0] for k, v in query.items()}, doseq=False)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, new_query, parsed.fragment))


def _normalize_target_url(target_url: str) -> str:
    raw = target_url.strip()
    if not raw:
        raise ValueError("target_url is required")
    parsed = urlparse(raw)
    if not parsed.scheme:
        parsed = urlparse(f"https://{raw}")

    if "mingxx.cc" not in parsed.netloc:
        raise ValueError("Only mingxx.cc target URL is supported in this MVP")

    path = parsed.path or "/go/"
    if not path.startswith("/go"):
        raise ValueError("Target URL must point to mingxx.cc/go")

    normalized = urlunparse((parsed.scheme or "https", parsed.netloc, path, "", parsed.query, ""))
    return normalized


async def _fetch_html(client: httpx.AsyncClient, url: str) -> str:
    response = await client.get(url)
    response.raise_for_status()
    return response.text


def _append_error(task: CrawlTask, message: str) -> None:
    max_len = 4000
    new_line = f"[{datetime.utcnow().isoformat()}] {message.strip()}"
    if task.error_log:
        merged = f"{task.error_log}\n{new_line}"
    else:
        merged = new_line
    task.error_log = merged[-max_len:]


def _extract_audio_url(content_node: Tag, base_url: str) -> Optional[str]:
    audio_source = content_node.select_one("audio source[src]")
    if audio_source and audio_source.get("src"):
        return urljoin(base_url, str(audio_source["src"]).strip())

    audio_tag = content_node.select_one("audio[src]")
    if audio_tag and audio_tag.get("src"):
        return urljoin(base_url, str(audio_tag["src"]).strip())

    mp3_link = content_node.select_one("a[href$='.mp3']")
    if mp3_link and mp3_link.get("href"):
        return urljoin(base_url, str(mp3_link["href"]).strip())

    return None


def _extract_image_urls(content_node: Tag, base_url: str) -> list[str]:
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


def _extract_external_links(content_node: Tag, base_url: str) -> list[str]:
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
        if "前言" in cleaned:
            base = re.sub(r"前言.*$", "", cleaned).strip(" -_：:【[]】")
            return (base or cleaned), 0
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

    if "十" in value:
        parts = value.split("十", 1)
        tens = mapping.get(parts[0], 1) if parts[0] else 1
        units = mapping.get(parts[1], 0) if parts[1] else 0
        return tens * 10 + units

    total = 0
    for ch in value:
        if ch not in mapping:
            return 0
        total = total * 10 + mapping[ch]
    return total


def _extract_source_id(post_url: str) -> str:
    match = POST_ID_PATTERN.search(post_url)
    if match:
        return match.group(1)

    parsed = urlparse(post_url)
    path = parsed.path.rstrip("/").split("/")
    tail = path[-1] if path else ""
    return tail or post_url


def _parse_published_at(soup: BeautifulSoup) -> Optional[datetime]:
    node = soup.select_one("time[datetime]")
    if node and node.get("datetime"):
        return _safe_parse_datetime(str(node["datetime"]))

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

    await asyncio.sleep(random.uniform(0.1, 0.3))
    return str(local_path.relative_to(PROJECT_ROOT))


def _slugify(value: str) -> str:
    slug = re.sub(r"\s+", "-", value.strip().lower())
    slug = re.sub(r"[^a-z0-9\-\u4e00-\u9fff]", "", slug)
    return slug or "unknown"


def _safe_filename(value: str) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|]", "_", value).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = cleaned[:80]
    return cleaned or "chapter"
