# Contributing

Thanks for looking. This is a small project; small, focused changes are the
easiest to review.

## Set-up

You need Python 3.11 or newer.

```bash
git clone https://github.com/Aryan774-code/inbox-triage.git
cd inbox-triage
python -m venv .venv
.venv\Scripts\activate          # Windows; on Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
```

## The checks to run

All four must pass before a change is merged. GitHub Actions runs the same on
Python 3.11 to 3.14 on Linux and on Windows.

```bash
python -m pytest --cov           # the suite, offline; coverage must stay at 96% or more
ruff check .
mypy src
python -m build                  # the wheel and the source archive
```

The property-based tests try new examples on each local run. Three profiles
exist, chosen with the `HYPOTHESIS_PROFILE` environment variable: `dev` (the
default), `ci` (always the same 200 examples, used on GitHub) and `thorough`
(3000 examples, for a long search before a release).

## Rules for changes

- **Every fix needs a test, and the test must fail before the fix.** Write the
  test, run it against the unfixed code, see it fail, then fix. Say in the pull
  request that you did.
- **A bug found by a property-based test** becomes an ordinary test with the
  failing input written out, so it is checked on every run.
- **No new runtime dependencies.** The tool runs on the standard library.
- **No test may touch the network** or a real mailbox. The `--llm` tests use a
  stub client.
- **All mail in the repository is synthetic**: invented people and companies on
  `example.com`, `example.org` or `example.net`. Never commit real mail, not
  even your own.
- **Think about Windows**: give `encoding=` to every `open`, `read_text` and
  `write_text`; compare paths with `as_posix()`; remember that files may have
  `\r\n` line endings. `.gitattributes` keeps the mail fixtures at `\n`.
- **Document what users will notice**: the README or `docs/`, and a line in
  `CHANGELOG.md`. A new command-line option must be in `docs/reference.md`;
  a test fails if it is missing.
- **Do not tune the rules to the evaluation set.** If you change the default
  rules, report the score before and after (`python evalset/score.py`), and
  update `docs/evaluation.md` and the README. New evaluation messages go in
  `evalset/messages_spec.py`, labelled before you run the tool on them; then
  run `python evalset/build.py`.

## Out of scope

These have been decided against for now: connecting to a live mailbox;
sending, moving or deleting mail; real spam filtering; rules for languages
other than English.

## Releases

A maintainer sets the version in `src/inbox_triage/__init__.py`, closes the
changelog section with the date, and pushes a tag `vX.Y.Z` that matches. The
release workflow runs the whole test workflow on the tag, stops if anything
fails, and then builds the wheel and the source archive and attaches them to a
GitHub Release. If that release was already published by hand, the workflow
leaves it as it is and only adds the files it lacks. Nothing is published to PyPI.

## Security problems

Do not open a public issue; see [SECURITY.md](SECURITY.md).
