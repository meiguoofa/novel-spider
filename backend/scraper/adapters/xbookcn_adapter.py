from __future__ import annotations

import asyncio
import hashlib
import re
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Chapter, ContentType, CrawlTask, CrawlTaskStatus, Novel
from scraper.contracts import CandidateNovel, ScraperAdapter, TargetResolution

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXPORT_DIR = PROJECT_ROOT / "media" / "exports"

CHAPTER_LINK_PATTERN = re.compile(r"/\d{4}/\d{2}/[^/]+\.html$", re.IGNORECASE)
CHAPTER_NOISE_PATTERN = re.compile(r"/(list|site|contact|top[^/]*|all)\.html$", re.IGNORECASE)
CHAPTER_ORDER_PATTERN = re.compile(r"第\s*([0-9一二三四五六七八九十百千零两]+)\s*[章节回卷]")
DIGIT_PATTERN = re.compile(r"(\d{1,5})")


class XbookcnAdapter(ScraperAdapter):
    name = "xbookcn"

    def supports_url(self, target_url: str) -> bool:
        parsed = urlparse(target_url if "://" in target_url else f"https://{target_url}")
        host = parsed.netloc.lower()
        return host.endswith("xbookcn.net")

    async def resolve_target(self, target_url: str, max_pages: int = 4) -> TargetResolution:
        normalized = _normalize_target_url(target_url)
        parsed = urlparse(normalized)
        path = parsed.path or "/"

        if "/search/label/" in path:
            label = _decode_label_from_path(path)
            return TargetResolution(mode="direct", normalized_url=normalized, novel_title=label)

        if CHAPTER_LINK_PATTERN.search(path):
            return TargetResolution(mode="direct", normalized_url=normalized, novel_title=_guess_title_from_url(normalized))

        candidates = await _collect_label_candidates(normalized, max_pages=max_pages)
        if candidates:
            return TargetResolution(mode="select", normalized_url=normalized, candidates=candidates)

        return TargetResolution(mode="direct", normalized_url=normalized, novel_title=_guess_title_from_url(normalized))

    async def crawl_task(
        self,
        task_id: int,
        max_pages: int = 30,
        target_url: str | None = None,
        selected_novel: str | None = None,
    ) -> None:
        if not target_url:
            raise ValueError("target_url is required for xbookcn adapter")

        normalized = _normalize_target_url(target_url)
        parsed = urlparse(normalized)
        path = parsed.path or "/"

        listing_url = normalized
        novel_title_hint = (selected_novel or "").strip() or None

        async with _make_client() as client:
            if "/search/label/" in path:
                chapter_entries = await _collect_chapter_links_from_label(client, normalized, max_pages=max_pages)
                novel_title_hint = novel_title_hint or _decode_label_from_path(path)
            elif CHAPTER_LINK_PATTERN.search(path):
                chapter_entries = await _collect_chapter_chain_from_article(client, normalized, max_pages=max_pages)
            else:
                if selected_novel:
                    label_url = await _find_label_url_by_name(client, normalized, selected_novel)
                    if label_url:
                        listing_url = label_url
                        chapter_entries = await _collect_chapter_links_from_label(client, listing_url, max_pages=max_pages)
                    else:
                        chapter_entries = await _collect_chapter_links_from_landing(client, normalized, max_pages=max_pages)
                else:
                    chapter_entries = await _collect_chapter_links_from_landing(client, normalized, max_pages=max_pages)

        await _crawl_and_persist_xbookcn(
            task_id=task_id,
            listing_url=listing_url,
            chapter_entries=chapter_entries,
            novel_title_hint=novel_title_hint,
        )


async def _crawl_and_persist_xbookcn(
    task_id: int,
    listing_url: str,
    chapter_entries: list[tuple[str, str]],
    novel_title_hint: str | None,
) -> None:
    db = SessionLocal()

    try:
        task = db.get(CrawlTask, task_id)
        if task is None:
            return

        task.status = CrawlTaskStatus.RUNNING
        task.started_at = datetime.utcnow()
        task.completed_at = None
        task.error_log = None
        task.total_items = len(chapter_entries)
        task.success_count = 0
        task.fail_count = 0
        db.commit()

        if not chapter_entries:
            task.status = CrawlTaskStatus.FAILED
            task.completed_at = datetime.utcnow()
            _append_error(task, "No chapter links found for target")
            db.commit()
            return

        source_site = "xbookcn"
        touched_novel_id: int | None = None

        async with _make_client() as client:
            for idx, (chapter_url, anchor_text) in enumerate(chapter_entries, start=1):
                try:
                    html = await _fetch_html(client, chapter_url)
                    parsed = _parse_chapter(html, chapter_url, anchor_text)
                    novel_title = novel_title_hint or parsed["novel_title"] or _guess_title_from_url(listing_url)
                    touched_novel_id = _persist_text_chapter(
                        db=db,
                        source_site=source_site,
                        listing_url=listing_url,
                        novel_title=novel_title,
                        chapter_url=chapter_url,
                        chapter_title=parsed["title"],
                        chapter_text=parsed["content"],
                        chapter_order=parsed["chapter_order"],
                    )
                    task.success_count = idx - task.fail_count
                except Exception as exc:  # noqa: BLE001
                    task.fail_count += 1
                    _append_error(task, f"{chapter_url}: {exc}")
                finally:
                    db.commit()
                    await asyncio.sleep(0.15)

        if touched_novel_id:
            _refresh_total_chapters(db, touched_novel_id)
            novel = db.get(Novel, touched_novel_id)
            if novel is not None:
                _build_text_zip_export(db, task_id=task_id, novel=novel)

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


async def _collect_label_candidates(base_url: str, max_pages: int = 4) -> list[CandidateNovel]:
    seen: dict[str, str] = {}
    pages_to_visit = [base_url]
    visited: set[str] = set()
    page_budget = max(1, min(max_pages, 6))

    async with _make_client() as client:
        while pages_to_visit and len(visited) < page_budget:
            page_url = pages_to_visit.pop(0)
            if page_url in visited:
                continue
            visited.add(page_url)

            html = await _fetch_html(client, page_url)
            soup = BeautifulSoup(html, "lxml")
            for a in soup.select("a[href*='/search/label/']"):
                href = (a.get("href") or "").strip()
                text = a.get_text(strip=True)
                if not href:
                    continue
                full = _normalize_target_url_or_none(urljoin(page_url, href))
                if not full:
                    continue
                name = text or _decode_label_from_path(urlparse(full).path)
                if not name:
                    continue
                seen.setdefault(name, full)

            for a in soup.select("a[href]"):
                href = (a.get("href") or "").strip()
                if not href:
                    continue
                full = _normalize_target_url_or_none(urljoin(page_url, href))
                if not full:
                    continue
                parsed = urlparse(full)
                if not parsed.netloc.endswith("xbookcn.net"):
                    continue
                if full in visited or full in pages_to_visit:
                    continue
                if parsed.path in {"/", "/p/all.html", "/p/columnist.html"}:
                    pages_to_visit.append(full)

    items = sorted(seen.items(), key=lambda x: x[0])[:50]
    return [CandidateNovel(novel_title=name, chapter_hits=0, sample_url=url) for name, url in items]


async def _collect_chapter_links_from_label(
    client: httpx.AsyncClient,
    label_url: str,
    max_pages: int = 30,
) -> list[tuple[str, str]]:
    queue = [label_url]
    visited: set[str] = set()
    chapter_map: dict[str, str] = {}
    page_cap = max(1, min(max_pages, 120))

    while queue and len(visited) < page_cap:
        current = queue.pop(0)
        if current in visited:
            continue
        visited.add(current)

        html = await _fetch_html(client, current)
        soup = BeautifulSoup(html, "lxml")

        for a in soup.select("a[href]"):
            href = (a.get("href") or "").strip()
            if not href:
                continue
            full = _normalize_target_url_or_none(urljoin(current, href))
            if not full:
                continue
            path = urlparse(full).path
            if not CHAPTER_LINK_PATTERN.search(path):
                continue
            if CHAPTER_NOISE_PATTERN.search(path):
                continue
            text = a.get_text(strip=True)
            chapter_map.setdefault(full, text)

        pager = soup.select_one("#blog-pager-older-link a, a.blog-pager-older-link")
        if pager and pager.get("href"):
            next_page = _normalize_target_url_or_none(urljoin(current, str(pager.get("href")).strip()))
            if next_page and next_page not in visited:
                queue.append(next_page)

    ordered = sorted(chapter_map.items(), key=lambda item: (_extract_order(item[1], item[0]), item[0]))
    return ordered


async def _collect_chapter_chain_from_article(
    client: httpx.AsyncClient,
    article_url: str,
    max_pages: int = 30,
) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    visited: set[str] = set()
    current = article_url

    for _ in range(max(1, min(max_pages, 200))):
        if current in visited:
            break
        visited.add(current)

        html = await _fetch_html(client, current)
        soup = BeautifulSoup(html, "lxml")
        title = (soup.select_one("h3.post-title.entry-title") or soup.select_one("h3.post-title"))
        anchor_text = title.get_text(strip=True) if title else ""
        results.append((current, anchor_text))

        nxt = soup.select_one("#blog-pager-older-link a, a.blog-pager-older-link")
        if not nxt or not nxt.get("href"):
            break
        next_url = _normalize_target_url_or_none(urljoin(current, str(nxt.get("href")).strip()))
        if not next_url:
            break
        path = urlparse(next_url).path
        if not CHAPTER_LINK_PATTERN.search(path):
            break
        if CHAPTER_NOISE_PATTERN.search(path):
            break
        current = next_url

    return results


async def _collect_chapter_links_from_landing(
    client: httpx.AsyncClient,
    landing_url: str,
    max_pages: int = 30,
) -> list[tuple[str, str]]:
    html = await _fetch_html(client, landing_url)
    soup = BeautifulSoup(html, "lxml")

    label_url = None
    first_label = soup.select_one("a[href*='book.xbookcn.net/search/label/']") or soup.select_one("a[href*='blog.xbookcn.net/search/label/']")
    if first_label and first_label.get("href"):
        label_url = _normalize_target_url_or_none(urljoin(landing_url, str(first_label.get("href")).strip()))

    if label_url:
        return await _collect_chapter_links_from_label(client, label_url, max_pages=max_pages)

    chapter_map: dict[str, str] = {}
    for a in soup.select("a[href]"):
        href = (a.get("href") or "").strip()
        if not href:
            continue
        full = _normalize_target_url_or_none(urljoin(landing_url, href))
        if not full:
            continue
        path = urlparse(full).path
        if CHAPTER_LINK_PATTERN.search(path) and not CHAPTER_NOISE_PATTERN.search(path):
            chapter_map.setdefault(full, a.get_text(strip=True))

    return sorted(chapter_map.items(), key=lambda item: (_extract_order(item[1], item[0]), item[0]))[: max_pages * 10]


async def _find_label_url_by_name(client: httpx.AsyncClient, base_url: str, name: str) -> str | None:
    html = await _fetch_html(client, base_url)
    soup = BeautifulSoup(html, "lxml")
    target = name.strip()
    if not target:
        return None

    for a in soup.select("a[href*='/search/label/']"):
        text = a.get_text(strip=True)
        if target in text or text in target:
            href = (a.get("href") or "").strip()
            if href:
                return _normalize_target_url_or_none(urljoin(base_url, href))
    return None


def _parse_chapter(html: str, chapter_url: str, anchor_text: str) -> dict[str, str | int]:
    soup = BeautifulSoup(html, "lxml")

    title_node = soup.select_one("h3.post-title.entry-title") or soup.select_one("h3.post-title")
    title = title_node.get_text(strip=True) if title_node else ""
    if not title:
        og = soup.select_one("meta[property='og:title']")
        title = (og.get("content") or "").strip() if og else ""
    if not title:
        title = anchor_text or _guess_title_from_url(chapter_url)

    content_node = soup.select_one("div.post-body.entry-content") or soup.select_one(".post-body") or soup.select_one("article")
    if content_node is None:
        raise ValueError("content node not found")

    for tag in content_node.select("script, style, noscript, iframe"):
        tag.decompose()

    content_text = "\n".join(line.strip() for line in content_node.get_text("\n").splitlines() if line.strip())
    if len(content_text) < 60:
        raise ValueError("content too short")

    novel_title = ""
    tag_link = soup.select_one(".post-labels a[rel='tag']")
    if tag_link:
        novel_title = tag_link.get_text(strip=True)
    if not novel_title:
        novel_title = _derive_novel_title_from_title(title)

    chapter_order = _extract_order(title, chapter_url)

    return {
        "title": title[:255],
        "content": content_text,
        "novel_title": novel_title or "未命名小说",
        "chapter_order": chapter_order,
    }


def _persist_text_chapter(
    db,
    source_site: str,
    listing_url: str,
    novel_title: str,
    chapter_url: str,
    chapter_title: str,
    chapter_text: str,
    chapter_order: int,
) -> int:
    novel = db.scalar(select(Novel).where(Novel.source_site == source_site, Novel.source_url == listing_url))
    if novel is None:
        novel = Novel(
            title=novel_title,
            source_site=source_site,
            source_url=listing_url,
            category="长篇小说",
            description=chapter_text[:800] or None,
            status="ongoing",
            total_chapters=0,
        )
        db.add(novel)
        db.flush()

    chapter = db.scalar(select(Chapter).where(Chapter.source_url == chapter_url))
    if chapter is None:
        chapter = Chapter(
            novel_id=novel.id,
            title=chapter_title,
            content_type=ContentType.NOVEL_TEXT,
            source_url=chapter_url,
            source_id=_source_id(chapter_url),
            chapter_order=chapter_order,
        )
        db.add(chapter)

    chapter.novel_id = novel.id
    chapter.title = chapter_title
    chapter.content_type = ContentType.NOVEL_TEXT
    chapter.source_id = _source_id(chapter_url)
    chapter.content = chapter_text
    chapter.audio_url = None
    chapter.audio_local_path = None
    chapter.images = None
    chapter.image_local_paths = []
    chapter.external_links = None
    chapter.chapter_order = chapter_order
    chapter.word_count = len(chapter_text)
    chapter.crawled_at = datetime.utcnow()

    return novel.id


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


def _normalize_target_url(target_url: str) -> str:
    raw = target_url.strip()
    if not raw:
        raise ValueError("target_url is required")

    parsed = urlparse(raw)
    if not parsed.scheme:
        parsed = urlparse(f"https://{raw}")
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("target_url must be http(s)")
    if not parsed.netloc:
        raise ValueError("target_url host is missing")
    if not parsed.netloc.endswith("xbookcn.net"):
        raise ValueError("target_url must be xbookcn.net domain")

    return urlunparse((parsed.scheme, parsed.netloc, parsed.path or "/", "", parsed.query, ""))


def _normalize_target_url_or_none(target_url: str) -> str | None:
    try:
        return _normalize_target_url(target_url)
    except Exception:  # noqa: BLE001
        return None


def _decode_label_from_path(path: str) -> str:
    marker = "/search/label/"
    idx = path.find(marker)
    if idx == -1:
        return ""
    encoded = path[idx + len(marker):].strip("/")
    return unquote(encoded).strip()


def _derive_novel_title_from_title(title: str) -> str:
    clean = re.sub(r"\s+", " ", title).strip()
    m = CHAPTER_ORDER_PATTERN.search(clean)
    if not m:
        return clean
    base = clean[: m.start()].strip(" -_：:")
    return base or clean


def _guess_title_from_url(url: str) -> str:
    parsed = urlparse(url)
    tail = parsed.path.rstrip("/").split("/")[-1]
    if tail:
        tail = tail.replace(".html", "")
        return re.sub(r"[-_]+", " ", tail)
    return parsed.netloc


def _extract_order(text: str, url: str) -> int:
    m = CHAPTER_ORDER_PATTERN.search(text or "")
    if m:
        return _parse_chinese_number(m.group(1))

    for candidate in [text, url]:
        g = DIGIT_PATTERN.search(candidate or "")
        if g:
            try:
                return int(g.group(1))
            except ValueError:
                continue
    return 10**9


def _parse_chinese_number(value: str) -> int:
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


def _source_id(url: str) -> str:
    parsed = urlparse(url)
    tail = parsed.path.rstrip("/").split("/")[-1]
    if tail:
        return tail[:64]
    return hashlib.sha1(url.encode("utf-8", errors="ignore")).hexdigest()[:40]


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
        timeout=25.0,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        },
    )


async def _fetch_html(client: httpx.AsyncClient, url: str) -> str:
    response = await client.get(url)
    response.raise_for_status()
    return response.text


def _slugify(value: str) -> str:
    slug = re.sub(r"\s+", "-", value.strip().lower())
    slug = re.sub(r"[^a-z0-9\-\u4e00-\u9fff]", "", slug)
    return slug or "unknown"


def _safe_filename(value: str) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|]", "_", value).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = cleaned[:80]
    return cleaned or "chapter"


xbookcn_adapter = XbookcnAdapter()
