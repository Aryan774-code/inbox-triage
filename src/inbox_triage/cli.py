"""Command line interface: ``inbox-triage run <path> --out digest.md``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any

from inbox_triage import __version__
from inbox_triage.classifier import Classifier
from inbox_triage.digest import build_digest, render_json, write_digest
from inbox_triage.models import Email
from inbox_triage.parser import DEFAULT_MAX_MESSAGE_BYTES, is_stored_mail, load_path
from inbox_triage.pipeline import collapse_duplicates, triage
from inbox_triage.rules import RuleClassifier, RuleConfigError, load_rules
from inbox_triage.text import clean_inline

_MAIL_SUFFIXES = {".eml", ".mbox", ".mbx"}
_STDOUT = Path("-")

# Exit codes. They are part of the documented contract (docs/integration.md).
EXIT_OK = 0
EXIT_NO_MESSAGES = 1  # input error: nothing to triage
EXIT_USAGE = 2
EXIT_PARTIAL = 3  # a digest was produced, but at least one message was skipped


def _size(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        number = -1
    if number < 0:
        raise argparse.ArgumentTypeError(f"{value!r} is not a whole number of bytes (0: no limit)")
    return number


def _moment(value: str) -> datetime | date:
    """Parse ``2026-12-28`` or ``2026-12-28T09:00[+01:00]``."""
    try:
        # A date in any ISO form ("20261228" too) is a whole day, not midnight.
        return date.fromisoformat(value)
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{value!r} is not a date (YYYY-MM-DD) or a time (YYYY-MM-DDTHH:MM, optionally +HH:MM)"
        ) from None


def _zone(value: str) -> tzinfo | None:
    """Parse ``UTC``, ``local`` or an offset such as ``+05:30``. ``None`` means local."""
    name = value.strip().lower()
    if name in ("utc", "z"):
        return timezone.utc
    if name == "local":
        return None
    try:
        offset = datetime.strptime(value.strip(), "%z").utcoffset()
    except ValueError:
        offset = None
    if offset is None:
        raise argparse.ArgumentTypeError(
            f"{value!r} is not a time zone: use UTC, local, or an offset such as +05:30"
        )
    return timezone(offset)


def _as_instant(moment: datetime | date, zone: tzinfo | None, end_of_day: bool) -> datetime:
    """Turn a ``--since``/``--until`` value into an exact time.

    A value without an offset is read in ``zone``. A plain date means the start
    of that day, or with ``end_of_day`` the start of the next one.
    """
    if isinstance(moment, datetime):
        value = moment
    else:
        value = datetime.combine(moment + timedelta(days=1 if end_of_day else 0), time.min)
    if value.tzinfo is None:
        value = value.replace(tzinfo=zone) if zone is not None else value.astimezone()
    return value


def _in_window(
    email: Email,
    since: datetime | date | None,
    until: datetime | date | None,
    zone: tzinfo | None,
) -> bool:
    if email.date is None:
        return False
    sent = email.date if email.date.tzinfo else email.date.replace(tzinfo=timezone.utc)
    if since is not None and sent < _as_instant(since, zone, end_of_day=False):
        return False
    if until is not None:
        limit = _as_instant(until, zone, end_of_day=True)
        # A plain date includes the whole day; a time is included itself.
        if sent > limit or (not isinstance(until, datetime) and sent == limit):
            return False
    return True


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser."""
    parser = argparse.ArgumentParser(
        prog="inbox-triage",
        description="Classify email, score priority, extract action items and write a digest.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="triage a .eml file, a directory or an mbox")
    run.add_argument(
        "path", type=Path, help=".eml file, mbox file, Maildir folder, or directory to scan"
    )
    run.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Markdown digest path (default: digest.md; with '--json -' no Markdown "
        "is written unless --out is given)",
    )
    run.add_argument(
        "--json",
        type=Path,
        default=None,
        dest="json_path",
        help="JSON digest path (default: same name as --out with a .json suffix). "
        "'-' writes the JSON to standard output and nothing else there",
    )
    run.add_argument("--no-json", action="store_true", help="do not write the JSON digest")
    run.add_argument(
        "--html",
        type=Path,
        default=None,
        dest="html_path",
        metavar="PATH",
        help="also write a self-contained HTML digest",
    )
    run.add_argument("--rules", type=Path, default=None, help="TOML rules file (default: built in)")
    run.add_argument(
        "--date",
        type=date.fromisoformat,
        default=None,
        metavar="YYYY-MM-DD",
        help="only include messages sent on this date (in each message's own time zone)",
    )
    run.add_argument(
        "--digest-date",
        type=date.fromisoformat,
        default=None,
        metavar="YYYY-MM-DD",
        help="the day the digest is written for: due dates are overdue or upcoming "
        "relative to it (default: --date if given, otherwise today)",
    )
    run.add_argument(
        "--since",
        type=_moment,
        default=None,
        metavar="WHEN",
        help="only include messages sent at or after WHEN: YYYY-MM-DD or YYYY-MM-DDTHH:MM, "
        "optionally with an offset such as +01:00 (without one, --tz applies)",
    )
    run.add_argument(
        "--until",
        type=_moment,
        default=None,
        metavar="WHEN",
        help="only include messages sent up to WHEN; a plain date includes that whole day",
    )
    run.add_argument(
        "--tz",
        type=_zone,
        default=timezone.utc,
        metavar="ZONE",
        help="time zone of --since/--until values that have no offset: UTC (default), "
        "local, or an offset such as +05:30 (write a negative one as --tz=-08:00)",
    )
    run.add_argument(
        "--max-message-bytes",
        type=_size,
        default=DEFAULT_MAX_MESSAGE_BYTES,
        metavar="N",
        help="skip messages larger than N bytes instead of reading them "
        f"(default {DEFAULT_MAX_MESSAGE_BYTES}; 0: no limit)",
    )
    run.add_argument(
        "--llm",
        action="store_true",
        help="classify with the Anthropic API instead of rules (needs the [llm] extra "
        "and ANTHROPIC_API_KEY; rules remain the fallback)",
    )
    run.add_argument(
        "--llm-base-url",
        default=None,
        metavar="URL",
        help="with --llm, send requests to this address instead of the Anthropic API, "
        "for example a local gateway (default: ANTHROPIC_BASE_URL if set)",
    )
    run.add_argument("--quiet", action="store_true", help="print nothing on success")
    return parser


def _fail(message: str, code: int = 2) -> int:
    print(f"inbox-triage: error: {message}", file=sys.stderr)
    return code


def _say(text: str) -> None:
    """Print a line that may contain characters the terminal cannot encode."""
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, "replace").decode(encoding))


def _same_file(first: Path, second: Path) -> bool:
    """Compare by the file itself: names can differ in case, or be links."""
    try:
        return first.samefile(second)
    except OSError:  # one of them does not exist
        return first.resolve() == second.resolve()


def _check_outputs(source: Path, rules: Path | None, outputs: list[Path]) -> str | None:
    """Return why ``outputs`` cannot be written, or ``None`` when they can."""
    seen: set[Path] = set()
    for output in outputs:
        resolved = output.resolve()
        if resolved in seen:
            return f"two outputs would be written to {output.as_posix()}; use different names"
        seen.add(resolved)
        if output.is_dir():
            return f"output path is a directory: {output.as_posix()}"
        if rules is not None and _same_file(output, rules):
            return f"refusing to write a digest over the rules file: {output.as_posix()}"
        if (
            _same_file(output, source)
            or output.suffix.lower() in _MAIL_SUFFIXES
            or is_stored_mail(resolved)
        ):
            return f"refusing to write a digest over a mail file: {output.as_posix()}"
    return None


def _note(text: str) -> None:
    """Print a progress line to standard error, whatever its encoding is."""
    encoding = sys.stderr.encoding or "utf-8"
    print(text.encode(encoding, "replace").decode(encoding), file=sys.stderr)


def _run(args: argparse.Namespace) -> int:
    if args.date is not None and (args.since is not None or args.until is not None):
        return _fail("--date cannot be combined with --since or --until")
    to_stdout = args.json_path == _STDOUT
    if to_stdout and args.no_json:
        return _fail("--no-json cannot be combined with '--json -'")
    if args.llm_base_url is not None and not args.llm:
        return _fail("--llm-base-url needs --llm")
    out_path: Path | None = args.out
    if out_path is None and not to_stdout:
        out_path = Path("digest.md")
    if out_path is not None and out_path.is_dir():
        # checked first: "." has no name to derive the JSON path from
        return _fail(f"output path is a directory: {out_path.as_posix()}")
    json_path: Path | None = None
    if not args.no_json and not to_stdout:
        json_path = args.json_path
        if json_path is None and out_path is not None:
            json_path = out_path.with_suffix(".json")
    outputs = [path for path in (out_path, json_path, args.html_path) if path is not None]
    problem = _check_outputs(args.path, args.rules, outputs)
    if problem:
        return _fail(problem)

    try:
        ruleset = load_rules(args.rules)
    except FileNotFoundError:
        return _fail(f"rules file not found: {args.rules}")
    except OSError as exc:
        return _fail(f"cannot read rules file: {exc}")
    except RuleConfigError as exc:
        return _fail(f"invalid rules file: {exc}")

    skipped: list[tuple[str, str]] = []

    def on_error(source: str, exc: Exception) -> None:
        error = clean_inline(f"{type(exc).__name__}: {exc}")
        skipped.append((source, error))
        print(f"inbox-triage: warning: skipped {clean_inline(source)}: {error}", file=sys.stderr)

    try:
        emails = load_path(args.path, on_error, args.max_message_bytes)
    except FileNotFoundError as exc:
        return _fail(str(exc))

    if args.date is not None:
        emails = [e for e in emails if e.date is not None and e.date.date() == args.date]
    if args.since is not None or args.until is not None:
        try:
            emails = [e for e in emails if _in_window(e, args.since, args.until, args.tz)]
        except (OverflowError, OSError, ValueError) as exc:
            return _fail(f"cannot use --since/--until: {exc}")
    if not emails:
        return _fail(f"no messages found in {args.path}", code=EXIT_NO_MESSAGES)
    emails, duplicates = collapse_duplicates(emails)

    rule_classifier = RuleClassifier(ruleset)
    classifier: Classifier = rule_classifier
    llm_classifier = None
    if args.llm:
        from inbox_triage.llm import (
            AnthropicClassifier,
            LLMConfigError,
            describe_base_url,
            is_plain_http_to_another_machine,
        )

        try:
            llm_classifier = AnthropicClassifier(
                ruleset.categories, fallback=rule_classifier, base_url=args.llm_base_url
            )
        except LLMConfigError as exc:
            return _fail(str(exc))
        classifier = llm_classifier
        if llm_classifier.base_url is not None:
            address = describe_base_url(llm_classifier.base_url)
            print(f"inbox-triage: note: --llm sends mail content to {address}", file=sys.stderr)
            if is_plain_http_to_another_machine(llm_classifier.base_url):
                print(
                    "inbox-triage: warning: that address uses plain http to another "
                    "machine: the mail and the key travel unencrypted",
                    file=sys.stderr,
                )

    results = triage(emails, classifier, ruleset, on_error)
    digest = build_digest(
        results,
        generated_on=args.digest_date or args.date or date.today(),
        source=args.path.as_posix(),
        skipped=skipped,
        duplicates=duplicates,
        llm=_llm_report(llm_classifier),
    )
    try:
        write_digest(digest, out_path, json_path, args.html_path)
    except OSError as exc:
        return _fail(f"cannot write the digest: {exc}")

    # With "--json -" standard output carries the JSON and nothing else.
    say = _note if to_stdout else _say
    if not args.quiet:
        say(f"Triaged {len(results)} message(s) from {args.path.as_posix()}")
        for result in results:
            c = result.classification
            say(f"  {c.priority:>3}  {c.category:<14} {clean_inline(result.email.subject)}")
        if duplicates:
            say(f"Left out {len(duplicates)} duplicate message(s), listed in the digest")
        names = [path.as_posix() for path in outputs]
        if names:
            say("Wrote " + " and ".join(filter(None, [", ".join(names[:-1]), names[-1]])))
    if llm_classifier is not None:
        usage = llm_classifier.usage
        print(
            f"LLM usage ({llm_classifier.model}): {usage.calls} call(s), "
            f"{usage.input_tokens} input tokens, {usage.output_tokens} output tokens",
            file=sys.stderr,
        )
    if to_stdout:
        # ASCII only, so the bytes are the same whatever the console encoding is.
        sys.stdout.write(render_json(digest, ascii_only=True))
        sys.stdout.flush()
    return EXIT_PARTIAL if skipped else EXIT_OK


def _llm_report(classifier: Any) -> dict[str, Any] | None:
    """Describe the LLM classifier of a run for the digest; never the key."""
    if classifier is None:
        return None
    from inbox_triage.llm import describe_base_url

    usage = classifier.usage
    return {
        "model": classifier.model,
        "base_url": describe_base_url(classifier.base_url) if classifier.base_url else None,
        "calls": usage.calls,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "fallbacks": usage.fallbacks,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``inbox-triage`` console script."""
    args = build_parser().parse_args(argv)
    if args.command == "run":
        return _run(args)
    return 2  # pragma: no cover - argparse rejects unknown commands
