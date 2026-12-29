"""Write the labelled evaluation set: ``messages/*.eml`` and ``labels.csv``.

Every message is synthetic. The people and companies are invented and all
addresses use the reserved ``example.com``/``.org``/``.net`` domains. The label
of each message is what a person reading it would call it, written down before
the tool was run on it; it is not the tool's own answer.

Run ``python evalset/build.py`` to write the files again; a test checks that
the committed files match.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from emlwriter import CATEGORIES, render  # noqa: E402
from messages_spec import SPECS  # noqa: E402


def build(out: Path) -> int:
    """Write every message under ``out/messages`` and ``out/labels.csv``."""
    (out / "messages").mkdir(parents=True, exist_ok=True)
    rows = ["file,category,tags"]
    for number, spec in enumerate(SPECS, start=1):
        assert spec.category in CATEGORIES, spec.category
        name = f"msg-{number:03d}.eml"
        (out / "messages" / name).write_bytes(render(spec, number))
        rows.append(f"{name},{spec.category},{' '.join(spec.tags)}")
    (out / "labels.csv").write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
    return len(SPECS)


def main() -> int:
    count = build(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
    print(f"wrote {count} messages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
