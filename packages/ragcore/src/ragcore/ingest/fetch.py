"""arXiv fetcher.

Wraps the ``arxiv`` library with politeness, retry, and deterministic
``content_hash`` derivation so repeated runs are idempotent.
"""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import arxiv
import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from ragcore.logging import get_logger

log = get_logger(__name__)


@dataclass(slots=True)
class FetchedDocument:
    arxiv_id: str
    title: str
    authors: list[str]
    abstract: str
    published: datetime
    source_uri: str  # arxiv abs URL
    pdf_uri: str
    pdf_path: Path
    pdf_bytes: bytes
    content_hash: str  # sha256 of pdf bytes

    def metadata(self) -> dict[str, object]:
        return {
            "arxiv_id": self.arxiv_id,
            "abstract": self.abstract,
            "categories": [],  # filled by caller from arxiv result
            "pdf_uri": self.pdf_uri,
        }


class ArxivFetcher:
    """Fetch arXiv search results + their PDFs.

    Args:
        download_dir: where PDFs are cached. Repeated runs reuse the cache.
        page_size:    arxiv API page size; the arxiv lib paginates internally.
        delay_sec:    politeness sleep between API calls (arxiv asks for >= 3s).
    """

    def __init__(
        self,
        *,
        download_dir: Path = Path("data/raw/arxiv"),
        page_size: int = 100,
        delay_sec: float = 3.0,
    ) -> None:
        self.download_dir = download_dir
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self._client = arxiv.Client(page_size=page_size, delay_seconds=delay_sec, num_retries=3)

    async def search(
        self, *, query: str, max_results: int
    ) -> AsyncIterator[FetchedDocument]:
        """Yield ``FetchedDocument`` objects, downloading each PDF lazily."""
        search = arxiv.Search(
            query=query,
            max_results=max_results,
            sort_by=arxiv.SortCriterion.SubmittedDate,
            sort_order=arxiv.SortOrder.Descending,
        )
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as http:
            for result in self._client.results(search):
                try:
                    doc = await self._fetch_one(result, http)
                except Exception as e:
                    log.warning("arxiv.fetch_failed", arxiv_id=result.entry_id, error=str(e))
                    continue
                yield doc

    async def _fetch_one(
        self, result: arxiv.Result, http: httpx.AsyncClient
    ) -> FetchedDocument:
        arxiv_id = result.get_short_id()
        pdf_path = self.download_dir / f"{arxiv_id.replace('/', '_')}.pdf"
        if pdf_path.exists():
            pdf_bytes = pdf_path.read_bytes()
        else:
            pdf_bytes = await self._download(result.pdf_url, http)
            pdf_path.write_bytes(pdf_bytes)
        return FetchedDocument(
            arxiv_id=arxiv_id,
            title=result.title.strip(),
            authors=[a.name for a in result.authors],
            abstract=result.summary.strip(),
            published=result.published,
            source_uri=result.entry_id,
            pdf_uri=result.pdf_url,
            pdf_path=pdf_path,
            pdf_bytes=pdf_bytes,
            content_hash=hashlib.sha256(pdf_bytes).hexdigest(),
        )

    async def _download(self, url: str, http: httpx.AsyncClient) -> bytes:
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=2, min=2, max=20),
            retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
            reraise=True,
        ):
            with attempt:
                resp = await http.get(url)
                resp.raise_for_status()
                return resp.content
        raise RuntimeError("unreachable")
