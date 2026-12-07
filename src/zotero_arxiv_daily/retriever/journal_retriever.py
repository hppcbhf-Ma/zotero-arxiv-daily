"""Retrieve journal papers from Crossref, with online publication taking precedence."""
from datetime import date, timedelta
from time import sleep

import requests
from loguru import logger

from .base import BaseRetriever, register_retriever
from .chemrxiv_retriever import ChemrxivRetriever
from ..digest import JOURNALS, digest_window
from ..protocol import Paper


def _date(item, key):
    parts = (item.get(key) or {}).get("date-parts", [[]])[0]
    try:
        return date(*parts) if len(parts) == 3 else None
    except (ValueError, TypeError):
        return None


@register_retriever("journals")
class JournalRetriever(BaseRetriever):
    def _items(self, session, issn, date_kind, start, end):
        url = f"https://api.crossref.org/journals/{issn}/works"
        last_day = end - timedelta(days=1)
        filters = f"type:journal-article,from-{date_kind}-pub-date:{start},until-{date_kind}-pub-date:{last_day}"
        page_size = 200
        cursor = "*"
        while True:
            for attempt in range(4):
                try:
                    response = session.get(
                        url, params={"filter": filters, "rows": page_size, "cursor": cursor},
                        timeout=(10, 40),
                    )
                    response.raise_for_status()
                    page = response.json()["message"]
                    break
                except requests.RequestException:
                    if attempt == 3:
                        raise
                    sleep(2 ** (attempt + 1))
            items = page["items"]
            yield from items
            if len(items) < page_size:
                return
            next_cursor = page.get("next-cursor")
            if not next_cursor:
                raise RuntimeError(f"Crossref returned no pagination cursor for {issn}")
            cursor = next_cursor

    def _retrieve_raw_papers(self):
        start, end = digest_window()
        logger.info(f"Crossref journal window (UTC): {start} to {end} exclusive")
        records = []
        with requests.Session() as session:
            session.headers.update(ChemrxivRetriever.request_headers)
            for name, issn, impact_factor in JOURNALS:
                seen = set()
                for date_kind in ("online", "print"):
                    for item in self._items(session, issn, date_kind, start, end):
                        doi = (item.get("DOI") or "").casefold()
                        first_date = _date(item, "published-online") or _date(item, "published-print")
                        if not doi or doi in seen or first_date is None or not start <= first_date < end:
                            continue
                        seen.add(doi)
                        records.append((item, name, impact_factor))
        return records

    def retrieve_papers(self):
        # Conversion uses deposited metadata only, so no per-paper network delay.
        papers = []
        for record in self._retrieve_raw_papers():
            paper = self.convert_to_paper(record)
            if paper is not None:
                papers.append(paper)
        return papers

    def convert_to_paper(self, raw_paper):
        item, journal, impact_factor = raw_paper
        clean = ChemrxivRetriever._clean_text
        title = clean((item.get("title") or [""])[0])
        authors = [ChemrxivRetriever._author_name(a) for a in item.get("author", [])]
        authors = [a for a in authors if a]
        if not title or not authors or title.casefold().startswith(
            ("author correction:", "publisher correction:", "correction:", "erratum:", "retraction:")
        ):
            return None
        doi = item["DOI"].lower()
        return Paper(
            source=self.name,
            title=title,
            authors=authors,
            abstract=clean(item.get("abstract")),
            doi=doi,
            url=f"https://doi.org/{doi}",
            journal=journal,
            impact_factor=impact_factor,
        )
