"""Tests for card description rendering and line edits (plm.web.description)."""

from __future__ import annotations

import pytest

from plm.web.description import render_description, replace_lines, toggle_task

DESC = "Intro\n\n- [ ] one\n- [x] two\n  - [ ] nested\n\ntail"


def test_render_tags_blocks_and_items_with_source_lines() -> None:
    html = render_description(DESC)
    assert 'data-block-start="0" data-block-end="1" data-start="0" data-end="1">Intro' in html
    assert 'data-block-start="6" data-block-end="7" data-start="6" data-end="7">tail' in html


def test_render_list_item_unit_excludes_nested_items() -> None:
    html = render_description(DESC)
    # "two" edits only its own line; data-item-end covers its nested item
    assert 'data-start="3" data-end="4" data-item-end="5"' in html
    assert 'data-start="4" data-end="5" data-item-end="5"' in html


def test_render_lists_are_not_editable_units() -> None:
    html = render_description(DESC)
    assert '<ul class="contains-task-list" data-block-start="2" data-block-end="5">' in html


def test_render_checkboxes_carry_line_and_are_enabled() -> None:
    html = render_description(DESC)
    assert 'data-line="2" type="checkbox"' in html
    assert 'checked="checked" data-line="3"' in html
    assert "disabled" not in html


def test_render_escapes_raw_html_and_drops_javascript_links() -> None:
    html = render_description("<script>x</script>\n\n[l](javascript:alert(1))")
    assert "<script>" not in html
    assert 'href="javascript' not in html


def test_toggle_task_flips_both_ways() -> None:
    once = toggle_task(DESC, 2, "- [ ] one")
    assert "- [x] one" in once
    assert "- [ ] one" in toggle_task(once, 2, "- [x] one")


def test_toggle_task_rejects_stale_line() -> None:
    with pytest.raises(ValueError):
        toggle_task(DESC, 2, "- [ ] something else")


def test_toggle_task_rejects_non_task_line() -> None:
    with pytest.raises(ValueError):
        toggle_task(DESC, 0, "Intro")


def test_replace_lines_swaps_a_range() -> None:
    out = replace_lines(DESC, 6, 7, "tail", "new tail\nmore")
    assert out.text.endswith("\n\nnew tail\nmore")
    assert (out.start, out.end, out.shift) == (6, 8, 1)


def test_replace_lines_empty_text_removes_block() -> None:
    out = replace_lines(DESC, 0, 1, "Intro", "")
    # The blank line after "Intro" is now leading and dropped too
    assert out.text.startswith("- [ ] one")
    assert (out.start, out.end, out.shift) == (0, 0, -2)


def test_replace_lines_inserts_list_item() -> None:
    out = replace_lines(DESC, 5, 5, "", "- [ ] three")
    assert "  - [ ] nested\n- [ ] three\n\ntail" in out.text
    assert (out.start, out.end, out.shift) == (5, 6, 1)


def test_replace_lines_as_block_adds_blank_lines_around() -> None:
    out = replace_lines("a\nb", 1, 1, "", "x", as_block=True)
    assert out.text == "a\n\nx\n\nb"
    assert (out.start, out.end, out.shift) == (2, 3, 3)


def test_replace_lines_append_adds_separate_block() -> None:
    assert replace_lines("a", 1, 1, "", "b").text == "a\n\nb"
    assert replace_lines("", 0, 0, "", "b").text == "b"


def test_replace_lines_rejects_stale_range() -> None:
    with pytest.raises(ValueError):
        replace_lines(DESC, 0, 1, "Outro", "x")


def _resolver(target: str):
    return ("Live title", "/projects/p#card-c") if target == "p/c" else None


def test_render_plm_link_shows_live_title_and_page_url() -> None:
    html = render_description("see [old label](plm:p/c)", _resolver)
    assert '<a href="/projects/p#card-c" class="plm-link">Live title</a>' in html
    assert "old label" not in html


def test_render_missing_plm_link_keeps_label_without_href() -> None:
    html = render_description("[gone](plm:x/y)", _resolver)
    assert '<span class="plm-link-missing"' in html
    assert ">gone</span>" in html
    assert "href" not in html


def test_render_leaves_other_links_alone() -> None:
    html = render_description("[w](https://example.com)", _resolver)
    assert '<a href="https://example.com">w</a>' in html
