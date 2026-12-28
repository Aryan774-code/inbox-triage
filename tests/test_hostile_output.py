"""Email content must not be able to change the structure of a digest."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

import pytest

from inbox_triage.digest import build_digest, render_markdown, write_digest
from inbox_triage.html_digest import render_html
from inbox_triage.parser import load_path
from inbox_triage.pipeline import triage
from inbox_triage.rules import RuleClassifier, load_rules

from .conftest import make_email

RULESET = load_rules()
TODAY = date(2026, 12, 28)

HOSTILE = [
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    "\"><svg/onload=alert(1)>' onmouseover='x",
    "</title></style></article></body><h1>x</h1>",
    "<!-- comment",
    "[click](javascript:alert(1)) ![pixel](http://evil.example/p.png)",
    "a | b \\| c \\\\| d",
    "first\n\n# second\r\n- third",
    "`code` **bold** _it_ ~~gone~~ &lt;b&gt;",
    "\x1b[31mred\x07 \u202egpj.exe\u2028next",
]


def digest_for(text: str) -> dict:
    """A two-message thread with ``text`` in every field a sender controls."""
    emails = [
        make_email(
            subject=text,
            sender_name=text,
            sender=text,
            body=f"Please open {text} by 30\nDecember",
            attachments=(text,),
            headers=headers,
        )
        for headers in ({"Message-ID": "<a>"}, {"Message-ID": "<b>", "In-Reply-To": "<a>"})
    ]
    return build_digest(triage(emails, RuleClassifier(RULESET), RULESET), TODAY, "mail", [(text, text)])


class Page(HTMLParser):
    """Collects tags and text, and checks that tags nest correctly."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.tags: Counter[str] = Counter()
        self.attributes: set[str] = set()
        self.open: list[str] = []
        self.shown = ""
        self.feed(page)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags[tag] += 1
        self.attributes |= {name for name, _ in attrs}
        if tag != "meta":
            self.open.append(tag)

    def handle_endtag(self, tag: str) -> None:
        assert self.open.pop() == tag

    def handle_comment(self, data: str) -> None:
        raise AssertionError("comment in output")

    def handle_data(self, data: str) -> None:
        self.shown += data


@pytest.mark.parametrize("text", HOSTILE)
def test_html_structure_does_not_depend_on_content(text: str) -> None:
    page = Page(render_html(digest_for(text)))
    assert page.open == []
    assert page.tags == Page(render_html(digest_for("harmless"))).tags
    assert not {name for name in page.attributes if name.startswith("on")}
    assert "src" not in page.attributes and "style" not in page.attributes


def test_html_shows_the_original_text() -> None:
    page = Page(render_html(digest_for("<b>5 & 6</b> \"q\" &amp;")))
    assert "<b>5 & 6</b> \"q\" &amp;" in page.shown


def test_html_is_self_contained(samples_dir: Path) -> None:
    results = triage(load_path(samples_dir), RuleClassifier(RULESET), RULESET)
    html = render_html(build_digest(results, TODAY, "samples"))
    assert html.startswith("<!DOCTYPE html>")
    assert "Content-Security-Policy" in html and "default-src 'none'" in html
    assert not re.search(r"<(script|link|img|iframe|form|object)\b|url\(|@import", html)
    assert set(re.findall(r'href="(.)', html)) == {"#"}
    targets = set(re.findall(r'href="#(\w+)"', html))
    assert targets <= set(re.findall(r'id="(\w+)"', html))
    assert "2026-12-30 (due in 2 day(s))" in html


def test_empty_html_digest() -> None:
    html = render_html(build_digest([], TODAY, "empty"))
    assert "No messages found." in html
    Page(html)


@pytest.mark.parametrize("text", HOSTILE)
def test_markdown_structure_does_not_depend_on_content(text: str) -> None:
    def shape(markdown: str) -> list[str]:
        """Every line reduced to its block marker and its number of table cells."""
        lines = []
        for line in markdown.splitlines():
            marker = re.match(r"\s*(#+ |- \[ \] |- |\| |$)", line)
            unescaped_pipes = re.sub(r"\\.", "", line).count("|")
            lines.append(f"{marker[0] if marker else '?'}{unescaped_pipes}")
        return lines

    markdown = render_markdown(digest_for(text))
    assert shape(markdown) == shape(render_markdown(digest_for("harmless")))
    # Outside the tool's own markup, nothing special is left unescaped.
    literal = re.sub(r"\\.|`mail`|_\(|\)_", "", markdown)
    assert not re.search(r"[<>`*\[\]~]", literal.replace("- [ ] ", ""))
    assert not re.search(r"[\x00-\x09\x0b-\x1f\u2028\u202e]", markdown)


@pytest.mark.parametrize(
    ("item", "expected"),
    [("# Please x", r"\# Please x"), ("- Please x", r"\- Please x"), ("1. Please x", r"1\. Please x")],
)
def test_markdown_item_cannot_start_a_block(item: str, expected: str) -> None:
    digest = digest_for("x")
    digest["messages"][0]["action_items"] = [item]
    assert f"\n  - {expected}\n" in render_markdown(digest)


def test_ordinary_text_is_not_cluttered_with_escapes() -> None:
    results = triage(
        [make_email(subject="R&D #212: Q1 (draft) - 50%, v1.2")], RuleClassifier(RULESET), RULESET
    )
    markdown = render_markdown(build_digest(results, TODAY, "x"))
    assert "#### R&D #212: Q1 (draft) - 50%, v1.2\n" in markdown
    assert "- From: Sam <sam@example.com>\n" in markdown


def test_undecodable_source_name_can_be_written(tmp_path: Path) -> None:
    digest = build_digest([], TODAY, "bad-\udcff-name")
    write_digest(digest, tmp_path / "d.md", tmp_path / "d.json", tmp_path / "d.html")
    assert (tmp_path / "d.html").read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
    assert "bad-" in (tmp_path / "d.json").read_text(encoding="utf-8")
