from __future__ import annotations

import json
from pathlib import Path

import pytest

from inbox_triage.cli import main


def test_run_writes_markdown_and_json(
    samples_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "digest.md"
    assert main(["run", str(samples_dir), "--out", str(out)]) == 0

    stdout = capsys.readouterr().out
    assert "Triaged 7 message(s)" in stdout
    assert "urgent" in stdout

    assert out.read_text(encoding="utf-8").startswith("# Inbox digest - ")
    data = json.loads((tmp_path / "digest.json").read_text(encoding="utf-8"))
    assert data["total"] == 7
    assert data["messages"][0]["classified_by"] == "rules"


def test_single_file_no_json_quiet(
    samples_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "one.md"
    code = main(["run", str(samples_dir / "03-invoice.eml"), "--out", str(out), "--no-json", "--quiet"])
    assert code == 0
    assert capsys.readouterr().out == ""
    assert "### invoice (1)" in out.read_text(encoding="utf-8")
    assert not (tmp_path / "one.json").exists()


def test_date_filter(samples_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "d.md"
    json_path = tmp_path / "custom.json"
    args = ["run", str(samples_dir), "--out", str(out), "--json", str(json_path), "--date", "2026-12-27"]
    assert main(args) == 0
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert data["generated_on"] == "2026-12-27"
    assert sorted(m["category"] for m in data["messages"]) == ["action-needed", "spam-like"]


def test_custom_rules_file(samples_dir: Path, tmp_path: Path) -> None:
    rules = tmp_path / "rules.toml"
    rules.write_text(
        '[settings]\ndefault_category = "other"\n'
        '[[rules]]\nname = "ops"\ncategory = "ops"\n[rules.match]\nfrom_domain = ["ops.example.com"]\n',
        encoding="utf-8",
    )
    out = tmp_path / "digest.md"
    assert main(["run", str(samples_dir), "--out", str(out), "--rules", str(rules)]) == 0
    data = json.loads((tmp_path / "digest.json").read_text(encoding="utf-8"))
    assert data["counts"] == {"ops": 1, "other": 6}


@pytest.mark.parametrize(
    ("extra", "code", "message"),
    [
        ([], 2, "No such file or directory"),
        (["--rules", "missing-rules.toml"], 2, "rules file not found"),
    ],
)
def test_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str], code: int, message: str
) -> None:
    assert main(["run", str(tmp_path / "missing"), "--out", str(tmp_path / "o.md"), *extra]) == code
    assert message in capsys.readouterr().err


def test_empty_directory_is_an_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", str(tmp_path), "--out", str(tmp_path / "o.md")]) == 1
    assert "no messages found" in capsys.readouterr().err


def test_llm_flag_without_key_fails_before_any_request(
    samples_dir: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["run", str(samples_dir), "--out", str(tmp_path / "o.md"), "--llm"])
    assert code == 2
    assert "ANTHROPIC_API_KEY is not set" in capsys.readouterr().err
    assert not (tmp_path / "o.md").exists()
