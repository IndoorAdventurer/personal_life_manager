"""
Title search for the description editor's [[ link picker.

Matches boards and cards by title words (a card also by its board's title),
ignoring case and accents. Every query word must appear. Results are ranked by
match tier, then: cards on the current board first, open before done (a card
in its board's last column), most recently updated first.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from plm.models.project import Project


@dataclass
class LinkTarget:
    """One search result: what to show and the plm: link to insert."""

    title: str
    context: str  # board name for boards, "Board · Column" for cards
    link: str     # "plm:<project_id>" or "plm:<project_id>/<card_id>"
    done: bool


def _norm(text: str) -> str:
    """Lower-case, accent-free, single-spaced text."""
    folded = unicodedata.normalize("NFKD", text)
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    return " ".join(folded.casefold().split())


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text)


def _tier(query: str, qwords: list[str], title: str, board: str) -> int | None:
    """Match tier (lower is better), or None if not every query word appears.

    0 exact title, 1 title starts with query, 2 every query word starts a word,
    3 every query word appears anywhere. `board` is "" for boards.
    """
    haystack = f"{title} {board}"
    if not all(w in haystack for w in qwords):
        return None
    if title == query:
        return 0
    if title.startswith(query):
        return 1
    hwords = _words(haystack)
    if all(any(h.startswith(w) for h in hwords) for w in qwords):
        return 2
    return 3


def search_link_targets(
    projects: list[Project], query: str, current_project_id: str | None, limit: int = 10
) -> list[LinkTarget]:
    """Best-matching boards and cards for `query` across non-archived projects."""
    q = _norm(query)
    qwords = q.split()
    ranked: list[tuple[tuple[int, int, int, float], LinkTarget]] = []

    def add(tier: int | None, current: bool, done: bool, updated: datetime, target: LinkTarget):
        if tier is not None:
            key = (tier, 0 if current else 1, 1 if done else 0, -updated.timestamp())
            ranked.append((key, target))

    for project in projects:
        if project.archived:
            continue
        board = _norm(project.name)
        add(_tier(q, qwords, board, ""), False, False, project.updated_at,
            LinkTarget(project.name, "Board", f"plm:{project.id}", False))
        last_col = project.board.columns[-1].id if project.board.columns else None
        for col in project.board.columns:
            for card in col.cards:
                done = col.id == last_col
                add(_tier(q, qwords, _norm(card.name), board),
                    project.id == current_project_id, done, card.updated_at,
                    LinkTarget(card.name, f"{project.name} · {col.name}",
                               f"plm:{project.id}/{card.id}", done))

    ranked.sort(key=lambda r: r[0])
    return [t for _key, t in ranked[:limit]]
