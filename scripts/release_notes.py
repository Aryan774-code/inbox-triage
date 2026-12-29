"""Helpers for the release workflow. They use only the standard library.

    python scripts/release_notes.py --check-tag v0.3.0   # exit 1 unless the tag is the version
    python scripts/release_notes.py v0.3.0               # print that version's changelog section
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_VERSION = re.compile(r'^__version__ = "([^"]+)"$', re.MULTILINE)


def package_version(root: Path = ROOT) -> str:
    """Read the version without importing the package."""
    text = (root / "src" / "inbox_triage" / "__init__.py").read_text(encoding="utf-8")
    found = _VERSION.search(text)
    if found is None:
        raise SystemExit("cannot find __version__ in src/inbox_triage/__init__.py")
    return found[1]


def check_tag(tag: str, version: str) -> str | None:
    """Return what is wrong with ``tag``, or ``None`` when it names ``version``."""
    if tag != f"v{version}":
        return f"tag {tag!r} does not match the package version: expected 'v{version}'"
    return None


def changelog_section(changelog: str, version: str) -> str | None:
    """Return the text under the ``## <version>`` heading, without the heading."""
    lines = changelog.splitlines()
    heading = re.compile(rf"^## \[?{re.escape(version)}\]?(?:\s|$)")
    start = next((i for i, line in enumerate(lines) if heading.match(line)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return "\n".join(lines[start + 1 : end]).strip() + "\n"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    version = package_version()
    if len(args) == 2 and args[0] == "--check-tag":
        problem = check_tag(args[1], version)
        if problem:
            print(f"error: {problem}", file=sys.stderr)
            return 1
        print(f"tag {args[1]} matches version {version}")
        return 0
    if len(args) != 1 or args[0].startswith("-"):
        print(__doc__, file=sys.stderr)
        return 2
    problem = check_tag(args[0], version)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 1
    section = changelog_section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version)
    if section is None:
        print(f"error: CHANGELOG.md has no section for {version}", file=sys.stderr)
        return 1
    sys.stdout.write(section)
    return 0


if __name__ == "__main__":
    sys.exit(main())
