"""The documentation is tested: its examples run, and nothing is left out of it."""

from __future__ import annotations

import inspect
import json
import re
import shlex
import shutil
import sys
from pathlib import Path

import pytest

from inbox_triage import rules as rules_module
from inbox_triage.cli import build_parser, main

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evalset"))

import score  # noqa: E402

DOCUMENTS = ["README.md", "docs/tutorial.md", "docs/troubleshooting.md"]
_BLOCK = re.compile(r"^```(\w*)\n(.*?)^```$", re.MULTILINE | re.DOTALL)
_LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _blocks(name: str, language: str) -> list[str]:
    return [body for found, body in _BLOCK.findall(_read(name)) if found == language]


def _examples(name: str) -> list[tuple[str, list[str]]]:
    """Return ``(command, expected output lines)`` for every ``$ command`` in ``name``."""
    examples: list[tuple[str, list[str]]] = []
    for block in _blocks(name, "text"):
        for line in block.splitlines():
            if line.startswith("$ "):
                examples.append((line[2:], []))
            elif examples:
                examples[-1][1].append(line)
    return examples


def _matches(expected: list[str], actual: list[str]) -> bool:
    """Compare line by line; a ``...`` line stands for any number of lines."""
    if not expected:
        return not actual
    if expected[0] == "...":
        return any(_matches(expected[1:], actual[skip:]) for skip in range(len(actual) + 1))
    return bool(actual) and expected[0] == actual[0] and _matches(expected[1:], actual[1:])


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder like a fresh clone after step 4 of the tutorial."""
    shutil.copytree(ROOT / "samples", tmp_path / "samples")
    default = (ROOT / "src" / "inbox_triage" / "default_rules.toml").read_text(encoding="utf-8")
    (addition,) = _blocks("docs/tutorial.md", "toml")
    assert "priority = 30" in addition
    (tmp_path / "my-rules.toml").write_text(default + "\n" + addition, encoding="utf-8")
    (tmp_path / "typo-rules.toml").write_text(
        default + "\n" + addition.replace("priority = 30", "priorty = 30"), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _run(command: str) -> None:
    words = shlex.split(command)
    if words[:2] == ["python", "evalset/score.py"]:
        score.main(words[2:])
    elif words[0] == "inbox-triage":
        try:
            main(words[1:])
        except SystemExit:  # argparse refused an option
            pass
    else:
        raise AssertionError(f"the documentation runs a command the test does not know: {command}")


@pytest.mark.parametrize("name", DOCUMENTS)
def test_the_examples_give_the_output_that_is_shown(
    name: str, workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    examples = _examples(name)
    assert examples, f"{name} has no examples"
    for command, expected in examples:
        capsys.readouterr()
        _run(command)
        captured = capsys.readouterr()
        actual = (captured.err + captured.out).splitlines()
        assert _matches(expected, actual), f"{name}: $ {command}\n" + "\n".join(actual)


def test_the_digest_excerpts_are_real(workspace: Path) -> None:
    command = "run samples --out digest.md --digest-date 2026-12-28 --quiet"
    assert main(shlex.split(command)) == 0
    digest = (workspace / "digest.md").read_text(encoding="utf-8").splitlines()
    (excerpt,) = _blocks("README.md", "markdown")
    for line in excerpt.splitlines():
        assert not line or line in digest, line

    assert main(shlex.split("run samples/03-invoice.eml --out invoice.md --no-json --quiet "
                            "--digest-date 2026-12-28")) == 0  # fmt: skip
    invoice = (workspace / "invoice.md").read_text(encoding="utf-8")
    (shown,) = _blocks("docs/tutorial.md", "markdown")
    assert invoice.endswith(shown)

    (entry,) = _blocks("docs/reference.md", "json")
    messages = json.loads((workspace / "digest.json").read_text(encoding="utf-8"))["messages"]
    wanted = json.loads(entry)
    assert wanted in messages


def test_the_library_example_runs(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (example,) = _blocks("README.md", "python")
    exec(compile(example, "README.md", "exec"), {})
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 7 and lines[0].startswith("100 urgent ")


def test_every_rules_example_in_the_documentation_is_accepted() -> None:
    import tomllib

    for name in ("README.md", "docs/reference.md", "docs/tutorial.md"):
        for block in _blocks(name, "toml"):
            data = tomllib.loads(block)
            for rule in data.get("rules", []):
                rule.setdefault("match", {"has_attachment": True})
            rules_module.parse_rules(data)


# --- nothing is missing from the reference ---------------------------------------


def _options() -> list[str]:
    parser = build_parser()
    found: list[str] = []
    pending = [parser]
    while pending:
        current = pending.pop()
        for action in current._actions:
            found += [option for option in action.option_strings if option.startswith("--")]
            if getattr(action, "choices", None) and isinstance(action.choices, dict):
                found += list(action.choices)  # the sub-commands
                pending += list(action.choices.values())
    return sorted(set(found))


def test_every_command_and_option_is_in_the_reference() -> None:
    reference = _read("docs/reference.md")
    options = _options()
    assert "--out" in options and "run" in options
    for option in options:
        wanted = f"`{option}" if option.startswith("--") else f"`inbox-triage {option} "
        assert wanted in reference, f"{option} is not documented in docs/reference.md"


def test_every_rules_key_and_condition_is_in_the_reference() -> None:
    reference = _read("docs/reference.md")
    conditions = re.findall(r'key == "(\w+)"', inspect.getsource(rules_module._build_predicate))
    assert len(conditions) >= 12
    keys = {
        *conditions,
        *rules_module._SETTINGS_KEYS,
        *rules_module._RULE_KEYS,
        *rules_module._OVERRIDE_KEYS,
        *rules_module._TOP_LEVEL_KEYS,
    }
    for key in sorted(keys):
        assert f"`{key}`" in reference or f"`[{key}]`" in reference or f"`[[{key}]]`" in reference, key


def test_every_exit_code_is_in_the_reference() -> None:
    reference = _read("docs/reference.md")
    section = reference.split("## Exit codes", 1)[1].split("\n## ", 1)[0]
    assert re.findall(r"^\| (\d) \|", section, re.MULTILINE) == ["0", "1", "2", "3"]


# --- the README ------------------------------------------------------------------


def test_the_readme_links_to_the_documentation_and_stays_short() -> None:
    readme = _read("README.md")
    for target in (
        "docs/tutorial.md", "docs/reference.md", "docs/troubleshooting.md", "SECURITY.md",
        "CONTRIBUTING.md", "docs/integration.md",
    ):  # fmt: skip
        assert f"]({target})" in readme, target
    assert len(readme.splitlines()) <= 310
    assert "releases" in readme and "Do not run `pip install inbox-triage`" in readme


@pytest.mark.parametrize(
    "name",
    [
        *DOCUMENTS, "docs/reference.md", "docs/evaluation.md", "docs/integration.md",
        "SECURITY.md", "CONTRIBUTING.md",
    ],  # fmt: skip
)
def test_links_between_the_documents_point_at_files_that_exist(name: str) -> None:
    for target in _LINK.findall(_read(name)):
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        assert ((ROOT / name).parent / target).exists(), f"{name}: {target}"
