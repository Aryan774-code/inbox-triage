"""Allow ``python -m inbox_triage``."""

from inbox_triage.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
