"""The release workflow and the script it calls."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import textwrap
from datetime import date
from pathlib import Path

import pytest

import inbox_triage

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import release_notes  # noqa: E402

WORKFLOWS = ROOT / ".github" / "workflows"


def test_the_script_reads_the_version_without_importing_the_package() -> None:
    assert release_notes.package_version() == inbox_triage.__version__


def test_only_the_matching_tag_is_accepted() -> None:
    version = inbox_triage.__version__
    assert release_notes.check_tag(f"v{version}", version) is None
    for tag in (version, f"v{version}.1", f"V{version}", "v0.0.0", "", f"v{version}-rc1"):
        assert release_notes.check_tag(tag, version), tag


def test_the_changelog_has_a_dated_section_for_this_version() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    version = inbox_triage.__version__
    heading = re.search(rf"^## {re.escape(version)} - (\d{{4}}-\d{{2}}-\d{{2}})$", changelog, re.M)
    assert heading, "the newest version needs a '## X.Y.Z - YYYY-MM-DD' heading"
    date.fromisoformat(heading[1])
    assert changelog.index(heading[0]) < changelog.index("\n## ", changelog.index(heading[0]))
    notes = release_notes.changelog_section(changelog, version)
    assert notes and "### " in notes
    assert not notes.startswith("## ") and "\n## " not in notes  # one section only


def test_a_section_is_cut_at_the_next_version() -> None:
    text = "# Changelog\n\n## 0.3.0 - 2026-12-29\n\nNew.\n\n### Fixed\n\n- A\n\n## 0.2.0\n\nOld.\n"
    assert release_notes.changelog_section(text, "0.3.0") == "New.\n\n### Fixed\n\n- A\n"
    assert release_notes.changelog_section(text, "0.2.0") == "Old.\n"
    assert release_notes.changelog_section(text, "0.3") is None
    assert release_notes.changelog_section(text, "1.0.0") is None


def test_the_command_line_of_the_script(capsys: pytest.CaptureFixture[str]) -> None:
    tag = f"v{inbox_triage.__version__}"
    assert release_notes.main(["--check-tag", tag]) == 0
    assert release_notes.main(["--check-tag", "v0.0.1"]) == 1
    assert release_notes.main(["v0.0.1"]) == 1
    assert release_notes.main([]) == 2
    capsys.readouterr()
    assert release_notes.main([tag]) == 0
    assert "### " in capsys.readouterr().out


def test_the_release_workflow_does_what_the_documentation_says() -> None:
    workflow = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    assert re.search(r'tags: \["v\*"\]', workflow)
    assert "--check-tag" in workflow and "python -m build" in workflow
    assert "twine check dist/*" in workflow and "gh release create" in workflow
    assert workflow.index("--check-tag") < workflow.index("python -m build")
    # Write access for the one job only; the default for the file is read.
    top, jobs = workflow.split("\njobs:\n", 1)
    assert "contents: read" in top and "contents: write" not in top
    assert jobs.count("contents: write") == 1
    assert "pypi" not in workflow.lower().replace("nothing goes to pypi", "")


def test_the_tests_workflow_keeps_its_safeguards() -> None:
    workflow = (WORKFLOWS / "tests.yml").read_text(encoding="utf-8")
    assert "pytest-github-actions-annotate-failures" in workflow
    assert "--cov-fail-under" in workflow and "runner.os == 'Linux'" in workflow
    assert '".[dev,llm]"' in workflow
    assert "windows-latest" in workflow


def test_a_release_waits_for_the_tests() -> None:
    workflows = ROOT / ".github" / "workflows"
    release = (workflows / "release.yml").read_text(encoding="utf-8")
    tests = (workflows / "tests.yml").read_text(encoding="utf-8")
    assert "  workflow_call:" in tests
    assert "  tests:\n    uses: ./.github/workflows/tests.yml\n" in release
    assert "  release:\n    needs: tests " in release


# --- the last step never replaces a release -----------------------------------------

on_linux = pytest.mark.skipif(sys.platform == "win32", reason="the step runs on Linux, in bash")


GH = """#!/usr/bin/env bash
echo "$*" >> calls.txt
case "$*" in
  *isDraft*) [ -n "$DRAFT" ] || { echo "release not found" >&2; exit 1; }; echo "$DRAFT" ;;
  *assets*) [ -z "$ATTACHED" ] || printf '%s\\n' $ATTACHED ;;
  "release upload"*) exit "${UPLOAD_EXIT:-0}" ;;
esac
"""


def publish(tmp_path: Path, **state: str) -> tuple[int, list[str]]:
    """Run the last step of release.yml with a stand-in gh; return its exit code and changes."""
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    step = textwrap.dedent(release.rsplit("        run: |\n", 1)[1])
    (tmp_path / "step.sh").write_text(step, encoding="utf-8", newline="\n")
    (tmp_path / "bin").mkdir()
    gh = tmp_path / "bin" / "gh"
    gh.write_text(GH, encoding="utf-8", newline="\n")
    gh.chmod(0o755)
    (tmp_path / "dist").mkdir()
    for name in ("p-1.0.tar.gz", "p-1.0-py3-none-any.whl"):
        (tmp_path / "dist" / name).touch()
    path = str(tmp_path / "bin") + os.pathsep + os.environ["PATH"]
    env = {**os.environ, "PATH": path, "TAG": "v1.0", "DRAFT": "", "ATTACHED": "", **state}
    result = subprocess.run(["bash", "-e", "step.sh"], cwd=tmp_path, env=env, timeout=60, check=False)
    calls = (tmp_path / "calls.txt").read_text(encoding="utf-8").splitlines()
    return result.returncode, [call for call in calls if not call.startswith("release view")]


@on_linux
@pytest.mark.parametrize("draft", ["", "true"])
def test_a_tag_without_a_published_release_gets_one(tmp_path: Path, draft: str) -> None:
    code, changes = publish(tmp_path, DRAFT=draft)
    assert code == 0 and len(changes) == 1
    assert changes[0].startswith("release create v1.0 dist/p-1.0-py3-none-any.whl dist/p-1.0.tar.gz ")
    assert "--title inbox-triage v1.0 --notes-file" in changes[0]
    assert "--verify-tag" in changes[0] and "--notes-file release-notes.md" in changes[0]


@on_linux
def test_a_release_published_by_hand_is_left_as_it_is(tmp_path: Path) -> None:
    assert publish(tmp_path, DRAFT="false", ATTACHED="p-1.0-py3-none-any.whl p-1.0.tar.gz") == (0, [])


@on_linux
def test_only_the_files_a_release_lacks_are_added(tmp_path: Path) -> None:
    code, changes = publish(tmp_path, DRAFT="false", ATTACHED="p-1.0.tar.gz")
    assert (code, changes) == (0, ["release upload v1.0 dist/p-1.0-py3-none-any.whl"])


@on_linux
def test_a_failed_upload_fails_the_release(tmp_path: Path) -> None:
    code, changes = publish(tmp_path, DRAFT="false", UPLOAD_EXIT="1")
    assert code == 1 and len(changes) == 1
