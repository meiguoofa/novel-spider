from __future__ import annotations

from scraper.contracts import CandidateNovel, ScraperAdapter, TargetResolution
from scraper.mingxx import BASE_URL, crawl_mingxx, crawl_mingxx_target, resolve_target


class MingxxAdapter(ScraperAdapter):
    name = "mingxx"

    def supports_url(self, target_url: str) -> bool:
        return "mingxx.cc" in target_url

    async def resolve_target(self, target_url: str, max_pages: int = 4) -> TargetResolution:
        raw = await resolve_target(target_url, max_pages=max_pages)
        return TargetResolution(
            mode=raw.mode,
            normalized_url=raw.normalized_url,
            novel_title=raw.novel_title,
            candidates=[
                CandidateNovel(novel_title=item.novel_title, chapter_hits=item.chapter_hits, sample_url=item.sample_url)
                for item in (raw.candidates or [])
            ],
        )

    async def crawl_task(
        self,
        task_id: int,
        max_pages: int = 30,
        target_url: str | None = None,
        selected_novel: str | None = None,
    ) -> None:
        if target_url:
            await crawl_mingxx_target(
                task_id=task_id,
                target_url=target_url,
                novel_title=selected_novel,
                max_pages=max_pages,
            )
            return

        await crawl_mingxx(task_id=task_id, max_pages=max_pages)


mingxx_adapter = MingxxAdapter()
