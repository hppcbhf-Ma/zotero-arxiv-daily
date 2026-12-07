"""Date windows, deduplication, and ranking for the two-week digest."""
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from math import log1p
import os
import re
import unicodedata
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .protocol import Paper

PERIOD_DAYS = 14
MAX_PAPERS = 20
IMPACT_WEIGHT = 0.15
JIF_YEAR = 2025
DIGEST_CANDIDATE_LIMITS = {"arxiv": 300, "journals": 200}

_TOPICS = re.compile(
    r"\b(?:valley hall|topological photonic\w*|photonic topolog\w*|"
    r"non hermitian skin effect|quantum photonic\w*|quantum optic\w*|"
    r"photon blockade|cavity qed|cavity quantum electrodynamics|"
    r"heralded single photons?|two photon interference)\b"
)
_MOIRE_OR_FLAT_BAND = re.compile(r"\b(?:moire|flat bands?)\b")
_TOPOLOGY_OR_NON_HERMITIAN = re.compile(r"\b(?:topolog\w*|non hermitian)\b")
_PHOTONICS = re.compile(
    r"\b(?:photonics?|optical|waveguides?|metasurfaces?|microresonators?)\b"
)
_PAIR_GENERATION = re.compile(
    r"\b(?:spdc|(?:spontaneous )?parametric down conversion|"
    r"photon pairs?|entangled photons?|two photon entanglement|"
    r"spontaneous four wave mixing|sfwm|quantum squeezing)\b"
)
_INTEGRATED_PLATFORM = re.compile(
    r"\b(?:waveguides?|metasurfaces?|microresonators?|microcombs?|"
    r"microrings?|micro rings?|integrated photonics?|on chip|lithium niobate|"
    r"photonic crystals?)\b"
)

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


def deduplicate(papers: Sequence["Paper"]) -> list["Paper"]:
    """Prefer the published record, keeping the arXiv abstract/PDF when available."""
    ordered = sorted(papers, key=lambda paper: paper.journal is None)
    parents = list(range(len(ordered)))
    aliases: dict[tuple[str, str], int] = {}

    def root(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for index, paper in enumerate(ordered):
        doi = (paper.doi or "").strip().casefold()
        doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", doi)
        title = _title_key(paper.title)
        keys = [("doi", doi)] if doi else []
        if len(title) >= 18:
            keys.append(("title", title))
        for key in keys:
            candidate = root(index)
            match = root(aliases.setdefault(key, index))
            parents[max(candidate, match)] = min(candidate, match)

    kept = {}
    for index, paper in enumerate(ordered):
        original = kept.setdefault(root(index), paper)
        if original is not paper and original.journal and paper.source == "arxiv":
            if not (original.abstract or "").strip() and (paper.abstract or "").strip():
                original.abstract = paper.abstract
            original.pdf_url = original.pdf_url or paper.pdf_url
            original.arxiv_record = original.arxiv_record or paper.arxiv_record
    return list(kept.values())


def _topic_text(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold())
    unaccented = "".join(char for char in folded if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", unaccented).strip()


def _topic_score(text: str) -> int:
    score = len(set(_TOPICS.findall(text)))
    score += bool(_MOIRE_OR_FLAT_BAND.search(text) and _PHOTONICS.search(text))
    score += bool(_TOPOLOGY_OR_NON_HERMITIAN.search(text) and _PHOTONICS.search(text))
    score += bool(_PAIR_GENERATION.search(text) and _INTEGRATED_PLATFORM.search(text))
    return score


def preselect_papers(papers: Sequence["Paper"], overrides: Mapping[str, int]) -> list["Paper"]:
    """Rank keyword matches by source, favoring titles and complete topic phrases."""
    limits = DIGEST_CANDIDATE_LIMITS | dict(overrides)
    for source, limit in limits.items():
        if type(limit) is not int or limit < 1:
            raise ValueError(f"executor.digest_candidate_limits.{source} must be a positive integer")

    by_source = defaultdict(list)
    for paper in papers:
        title = _topic_text(paper.title)
        abstract = _topic_text(paper.abstract or "")
        score = 2 * _topic_score(title) + _topic_score(f"{title}. {abstract}")
        if score:
            by_source[paper.source].append((score, paper))

    selected = []
    for source, matches in by_source.items():
        matches.sort(key=lambda match: match[0], reverse=True)
        selected.extend(paper for _, paper in matches[:limits.get(source)])
    return selected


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
