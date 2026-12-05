"""
Card description rendering and line-level edits.

Descriptions are rendered with markdown-it (CommonMark + task lists). Every
top-level block and every list item is tagged with the source lines it came
from (`data-start` / `data-end`, end exclusive), and every task checkbox with
its line (`data-line`). The browser uses these to edit one block in place or
to toggle one checkbox; the edit functions below apply those changes to the
raw text.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import NamedTuple

from markdown_it import MarkdownIt
from markdown_it.token import Token
from markupsafe import Markup
from mdit_py_plugins.tasklists import tasklists_plugin

# html=False: raw HTML in a description is escaped, not passed through.
# markdown-it also rejects javascript:/vbscript:/data: link targets by default.
_md = MarkdownIt("commonmark", {"html": False}).use(tasklists_plugin)

# Resolves a plm: link target ("<project_id>" or "<project_id>/<card_id>") to
# (current title, URL), or None if it no longer exists
LinkResolver = Callable[[str], "tuple[str, str] | None"]

# A task-list line: list marker, then "[ ]" / "[x]" / "[X]" followed by whitespace
_TASK_RE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\]\s)")


def _lines(text: str) -> list[str]:
    """Split a description into lines, normalising browser CRLF line endings."""
    return text.replace("\r\n", "\n").split("\n") if text else []


def _join(lines: list[str]) -> str:
    """Join lines back into a description, dropping leading/trailing blank lines."""
    return "\n".join(lines).strip("\n")


def _trim(start: int, end: int, lines: list[str]) -> int:
    """Move `end` back past trailing blank lines (keeping at least one line)."""
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return end


def _nested_list_start(tokens: list[Token], i: int) -> int | None:
    """First line of the nested list inside the list item opened at tokens[i], if any."""
    level = tokens[i].level
    for tok in tokens[i + 1:]:
        if tok.type == "list_item_close" and tok.level == level:
            return None
        if tok.type in ("bullet_list_open", "ordered_list_open") and tok.level == level + 1:
            return tok.map[0] if tok.map else None
    return None


def _resolve_links(children: list[Token], resolve: LinkResolver | None) -> None:
    """Point plm: links at their page and show the target's current title.

    Links whose target is gone become a span with the stored label.
    """
    i = 0
    while i < len(children):
        tok = children[i]
        href = tok.attrGet("href") if tok.type == "link_open" else None
        if not (isinstance(href, str) and href.startswith("plm:")):
            i += 1
            continue
        close = next(
            j for j in range(i + 1, len(children))
            if children[j].type == "link_close" and children[j].level == tok.level
        )
        target = resolve(href[len("plm:"):]) if resolve else None
        if target is None:
            tok.tag = children[close].tag = "span"
            del tok.attrs["href"]
            tok.attrSet("class", "plm-link-missing")
            tok.attrSet("title", "Linked board or card no longer exists")
        else:
            title, url = target
            tok.attrSet("href", url)
            tok.attrSet("class", "plm-link")
            label = Token("text", "", 0)
            label.content = title
            children[i + 1:close] = [label]
            close = i + 2
        i = close + 1


def render_description(text: str, resolve: LinkResolver | None = None) -> Markup:
    """Render a description to HTML with source-line attributes.

    - data-block-start/-end: every top-level block (used to place new blocks)
    - data-start/-end: an editable unit — a top-level block other than a list,
      or a list item's own lines (without its nested list)
    - data-item-end: for list items, the end of the item including nested lists
    - data-line: a task checkbox's line

    plm: links are resolved with `resolve`; see _resolve_links.
    """
    lines = _lines(text)
    tokens = _md.parse("\n".join(lines))
    for i, tok in enumerate(tokens):
        if tok.map is None or tok.nesting == -1:
            continue
        start, end = tok.map
        if tok.level == 0:
            tok.attrSet("data-block-start", str(start))
            tok.attrSet("data-block-end", str(_trim(start, end, lines)))
            if tok.type not in ("bullet_list_open", "ordered_list_open"):
                tok.attrSet("data-start", str(start))
                tok.attrSet("data-end", str(_trim(start, end, lines)))
        if tok.type == "list_item_open":
            own_end = _nested_list_start(tokens, i) or end
            tok.attrSet("data-start", str(start))
            tok.attrSet("data-end", str(_trim(start, own_end, lines)))
            tok.attrSet("data-item-end", str(_trim(start, end, lines)))
        # Task items: the plugin puts the checkbox first in the inline children
        if tok.type == "inline" and tok.children:
            _resolve_links(tok.children, resolve)
            first = tok.children[0]
            if first.type == "html_inline" and "task-list-item-checkbox" in first.content:
                first.content = first.content.replace(
                    'disabled="disabled" ', f'data-line="{start}" '
                )
    return Markup(_md.renderer.render(tokens, _md.options, {}))


def toggle_task(text: str, line: int, expected: str) -> str:
    """Flip the checkbox on `line`. Raises ValueError if that line is no longer `expected`."""
    lines = _lines(text)
    if not 0 <= line < len(lines) or lines[line] != expected.replace("\r", ""):
        raise ValueError("The description changed in the meantime — please try again.")
    m = _TASK_RE.match(lines[line])
    if m is None:
        raise ValueError("That line is not a checklist item.")
    mark = " " if m.group(2) in "xX" else "x"
    lines[line] = m.group(1) + mark + m.group(3) + lines[line][m.end():]
    return _join(lines)


class LineEdit(NamedTuple):
    """Result of replace_lines: the new text, where the inserted lines now are
    ([start, end)), and how far lines after the replaced range moved."""

    text: str
    start: int
    end: int
    shift: int


def replace_lines(
    text: str, start: int, end: int, expected: str, new: str, as_block: bool = False
) -> LineEdit:
    """Replace lines [start, end) with `new`. Raises ValueError if they are no longer `expected`.

    as_block surrounds `new` with blank lines where its neighbours are not blank,
    so it becomes a separate block. Appending (start == end == number of lines)
    always does this.
    """
    lines = _lines(text)
    if not 0 <= start <= end <= len(lines) or "\n".join(lines[start:end]) != expected.replace(
        "\r\n", "\n"
    ):
        raise ValueError("The description changed in the meantime — please try again.")
    new_lines = _lines(new.rstrip())
    before: list[str] = []
    after: list[str] = []
    if new_lines and (as_block or start == end == len(lines)):
        if start > 0 and lines[start - 1].strip():
            before = [""]
        if end < len(lines) and lines[end].strip():
            after = [""]
    lines[start:end] = before + new_lines + after
    first = start + len(before)
    # Leading blank lines are dropped on join; count them to keep positions right
    lead = next((i for i, ln in enumerate(lines) if ln != ""), len(lines))
    first -= min(lead, first)
    shift = len(before) + len(new_lines) + len(after) - (end - start) - lead
    return LineEdit(_join(lines), first, first + len(new_lines), shift)
