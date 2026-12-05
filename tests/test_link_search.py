"""Tests for the [[ link picker search (plm.web.link_search)."""

from __future__ import annotations

from datetime import datetime, timezone

from plm.models.card import KanbanCard
from plm.models.project import Project
from plm.web.link_search import search_link_targets


def _project(name: str, cards: dict[int, list[str]], archived: bool = False) -> Project:
    """A project with the named cards in the given column indexes."""
    p = Project(name=name, archived=archived)
    for col_index, names in cards.items():
        p.board.columns[col_index].cards.extend(KanbanCard(name=n) for n in names)
    return p


def _titles(results) -> list[str]:
    return [r.title for r in results]


def test_every_query_word_must_match() -> None:
    p = _project("Home", {0: ["Buy milk", "Buy bread"]})
    assert _titles(search_link_targets([p], "buy milk", None)) == ["Buy milk"]


def test_card_matches_on_board_title() -> None:
    p = _project("Groceries", {0: ["Buy milk"]})
    assert "Buy milk" in _titles(search_link_targets([p], "groc milk", None))


def test_case_and_accents_are_ignored() -> None:
    p = _project("Home", {0: ["Café visit"]})
    assert _titles(search_link_targets([p], "CAFE", None)) == ["Café visit"]


def test_tiers_exact_then_prefix_then_word_start_then_anywhere() -> None:
    p = _project("Home", {0: ["remilk", "milk run", "Buy milk", "milk"]})
    assert _titles(search_link_targets([p], "milk", None)) == [
        "milk", "milk run", "Buy milk", "remilk",
    ]


def test_current_board_then_open_then_recent() -> None:
    current = _project("Current", {0: ["task a"], 3: ["task b"]})
    other = _project("Other", {0: ["task c"]})
    old = datetime(2000, 1, 1, tzinfo=timezone.utc)
    current.board.columns[0].cards[0].updated_at = old
    titles = _titles(search_link_targets([other, current], "task", current.id))
    # Open card on the current board, then its done card, then the other board
    assert titles == ["task a", "task b", "task c"]


def test_boards_are_results_and_archived_projects_are_skipped() -> None:
    live = _project("Garden", {})
    gone = _project("Garden old", {}, archived=True)
    results = search_link_targets([live, gone], "garden", None)
    assert [(r.title, r.link) for r in results] == [("Garden", f"plm:{live.id}")]


def test_card_link_and_context() -> None:
    p = _project("Home", {0: ["Buy milk"]})
    r = search_link_targets([p], "milk", None)[0]
    assert r.link == f"plm:{p.id}/{p.board.columns[0].cards[0].id}"
    assert r.context == "Home · Todo"


def test_limit() -> None:
    p = _project("Home", {0: [f"item {i}" for i in range(20)]})
    assert len(search_link_targets([p], "item", None)) == 10
