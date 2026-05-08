from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(slots=True)
class CandidateNovel:
    novel_title: str
    chapter_hits: int
    sample_url: str


@dataclass(slots=True)
class TargetResolution:
    mode: str
    normalized_url: str
    novel_title: str | None = None
    candidates: list[CandidateNovel] = field(default_factory=list)


class ScraperAdapter(Protocol):
    name: str

    def supports_url(self, target_url: str) -> bool: ...

    async def resolve_target(self, target_url: str, max_pages: int = 4) -> TargetResolution: ...

    async def crawl_task(
        self,
        task_id: int,
        max_pages: int = 30,
        target_url: str | None = None,
        selected_novel: str | None = None,
    ) -> None: ...
