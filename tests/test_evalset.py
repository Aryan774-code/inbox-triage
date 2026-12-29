"""The labelled evaluation set: it is what its build script writes, and the
numbers in the documentation are the numbers the tool really gets."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EVALSET = ROOT / "evalset"
sys.path.insert(0, str(EVALSET))

import build  # noqa: E402
import score  # noqa: E402

_ADDRESS_DOMAIN = re.compile(rb"@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
_RESERVED = re.compile(rb"(?:^|\.)example\.(?:com|org|net)$")


def test_the_committed_files_are_what_the_build_script_writes(tmp_path: Path) -> None:
    count = build.build(tmp_path)
    committed = sorted(path.name for path in (EVALSET / "messages").glob("*.eml"))
    assert len(committed) == count
    for name in committed:
        assert (tmp_path / "messages" / name).read_bytes() == (
            EVALSET / "messages" / name
        ).read_bytes(), name
    assert (tmp_path / "labels.csv").read_bytes() == (EVALSET / "labels.csv").read_bytes()


def test_the_set_is_large_enough_and_covers_the_hard_cases() -> None:
    rows = score.read_labels()
    assert len(rows) >= 100
    for category in score.CATEGORIES:
        assert sum(row["category"] == category for row in rows) >= 15, category
    tags = {tag for row in rows for tag in row["tags"].split()}
    assert {"forwarded", "html-only", "non-ascii", "looks-urgent", "looks-like-spam"} <= tags


def test_every_address_in_the_set_uses_a_reserved_example_domain() -> None:
    for path in sorted((EVALSET / "messages").glob("*.eml")):
        raw = path.read_bytes()
        assert b"\r" not in raw, path.name
        for domain in _ADDRESS_DOMAIN.findall(raw):
            assert _RESERVED.search(domain), f"{path.name}: {domain!r}"


def test_every_message_gets_a_known_category_and_a_priority_in_range() -> None:
    predictions = score.predict()
    assert len(predictions) == len(score.read_labels())
    for row, category, priority in predictions:
        assert category in score.CATEGORIES, row["file"]
        assert 0 <= priority <= 100, row["file"]


def test_the_documented_numbers_are_the_measured_ones() -> None:
    report = score.render(score.score())
    evaluation = (ROOT / "docs" / "evaluation.md").read_text(encoding="utf-8")
    assert report in evaluation, "run `python evalset/score.py` and update docs/evaluation.md"
    summary = report.split("\nHard cases", 1)[0]
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert summary in readme, "update the measured numbers in README.md"


def test_the_score_script_prints_the_report(capsys: pytest.CaptureFixture[str]) -> None:
    assert score.main([]) == 0
    assert capsys.readouterr().out == score.render(score.score())
    assert score.main(["--json"]) == 0
    assert '"accuracy"' in capsys.readouterr().out
