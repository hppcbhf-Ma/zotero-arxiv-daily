"""Date windows, deduplication and ranking for the two-week digest."""
from datetime import date, datetime, timedelta, timezone
from math import log1p
import os
import unicodedata

PERIOD_DAYS = 14
MAX_PAPERS = 20
IMPACT_WEIGHT = 0.15
JIF_YEAR = 2025

# Name, Crossref ISSN, two-year Journal Impact Factor (2025 JCR data).
JOURNALS = (
    ("Nature", "0028-0836", 56.1),
    ("Science", "0036-8075", 47.3),
    ("Nature Photonics", "1749-4885", 38.1),
    ("Nature Communications", "2041-1723", 18.1),
    ("Optica", "2334-2536", 8.8),
    ("ACS Photonics", "2330-4022", 6.0),
    ("Physical Review Letters", "0031-9007", 9.4),
    ("Physical Review B", "2469-9950", 3.9),
    ("Physical Review A", "2469-9926", 3.0),
    ("Physical Review X", "2160-3308", 16.8),
    ("Light: Science & Applications", "2047-7538", 24.0),
    ("Laser & Photonics Reviews", "1863-8899", 9.7),
    ("Nano Letters", "1530-6984", 9.1),
    ("Science Advances", "2375-2548", 13.9),
)

def digest_window() -> tuple[date, date]:
    """The end is the first excluded UTC date."""
    cutoff = os.environ.get("DIGEST_END_DATE")
    end = date.fromisoformat(cutoff) if cutoff else datetime.now(timezone.utc).date()
    return end - timedelta(days=PERIOD_DAYS), end


def _title_key(title: str) -> str:
    folded = unicodedata.normalize("NFKD", title.casefold())
    return "".join(char for char in folded if char.isalnum())


def deduplicate(papers):
    """Prefer the published record, keeping the arXiv abstract/PDF when available."""
    kept = []
    by_doi = {}
    by_title = {}
    for paper in sorted(papers, key=lambda p: p.journal is None):
        doi = (paper.doi or "").strip().casefold()
        title = _title_key(paper.title)
        original = by_doi.get(doi) if doi else None
        if original is None and len(title) >= 18:
            original = by_title.get(title)
        if original is None:
            original = paper
            kept.append(paper)
        elif original.journal and paper.source == "arxiv":
            original.abstract = original.abstract or paper.abstract
            original.pdf_url = original.pdf_url or paper.pdf_url
            original.arxiv_record = paper.arxiv_record
        if doi:
            by_doi[doi] = original
        if len(title) >= 18:
            by_title[title] = original
    return kept


def combine_scores(papers):
    """Use the existing relevance scale (cosine × 10) and a bounded log-JIF."""
    jifs = [jif for _, _, jif in JOURNALS]
    low, high = log1p(min(jifs)), log1p(max(jifs))
    for paper in papers:
        relevance = min(1.0, max(0.0, float(paper.score or 0) / 10))
        impact = 0.5
        if paper.impact_factor is not None:
            impact = (log1p(paper.impact_factor) - low) / (high - low)
            impact = min(1.0, max(0.0, impact))
        paper.digest_score = 10 * ((1 - IMPACT_WEIGHT) * relevance + IMPACT_WEIGHT * impact)
    return sorted(papers, key=lambda p: (p.digest_score, p.score), reverse=True)
