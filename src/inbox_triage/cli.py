"""Command line interface: ``inbox-triage run <path> --out digest.md``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from inbox_triage import __version__
from inbox_triage.classifier import Classifier
from inbox_triage.digest import build_digest, write_digest
from inbox_triage.parser import load_path
from inbox_triage.pipeline import triage
from inbox_triage.rules import RuleClassifier, RuleConfigError, load_rules


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser."""
    parser = argparse.ArgumentParser(
        prog="inbox-triage",
        description="Classify email, score priority, extract action items and write a digest.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="triage a .eml file, a directory or an mbox")
    run.add_argument("path", type=Path, help=".eml file, mbox file, or directory to scan")
    run.add_argument("--out", type=Path, default=Path("digest.md"), help="Markdown digest path")
    run.add_argument(
        "--json",
        type=Path,
        default=None,
        dest="json_path",
        help="JSON digest path (default: same name as --out with a .json suffix)",
    )
    run.add_argument("--no-json", action="store_true", help="do not write the JSON digest")
    run.add_argument("--rules", type=Path, default=None, help="TOML rules file (default: built in)")
    run.add_argument(
        "--date",
        type=date.fromisoformat,
        default=None,
        metavar="YYYY-MM-DD",
        help="only include messages sent on this date",
    )
    run.add_argument(
        "--llm",
        action="store_true",
        help="classify with the Anthropic API instead of rules (needs the [llm] extra "
        "and ANTHROPIC_API_KEY; rules remain the fallback)",
    )
    run.add_argument("--quiet", action="store_true", help="print nothing on success")
    return parser


def _fail(message: str, code: int = 2) -> int:
    print(f"inbox-triage: error: {message}", file=sys.stderr)
    return code


def _run(args: argparse.Namespace) -> int:
    try:
        ruleset = load_rules(args.rules)
    except FileNotFoundError:
        return _fail(f"rules file not found: {args.rules}")
    except RuleConfigError as exc:
        return _fail(f"invalid rules file: {exc}")

    try:
        emails = load_path(args.path)
    except FileNotFoundError as exc:
        return _fail(str(exc))

    if args.date is not None:
        emails = [e for e in emails if e.date is not None and e.date.date() == args.date]
    if not emails:
        return _fail(f"no messages found in {args.path}", code=1)

    rule_classifier = RuleClassifier(ruleset)
    classifier: Classifier = rule_classifier
    llm_classifier = None
    if args.llm:
        from inbox_triage.llm import AnthropicClassifier, LLMConfigError

        try:
            llm_classifier = AnthropicClassifier(ruleset.categories, fallback=rule_classifier)
        except LLMConfigError as exc:
            return _fail(str(exc))
        classifier = llm_classifier

    results = triage(emails, classifier, ruleset)
    digest = build_digest(
        results, generated_on=args.date or date.today(), source=args.path.as_posix()
    )
    json_path = None if args.no_json else (args.json_path or args.out.with_suffix(".json"))
    write_digest(digest, args.out, json_path)

    if not args.quiet:
        print(f"Triaged {len(results)} message(s) from {args.path.as_posix()}")
        for result in results:
            c = result.classification
            print(f"  {c.priority:>3}  {c.category:<14} {result.email.subject}")
        print(f"Wrote {args.out.as_posix()}" + (f" and {json_path.as_posix()}" if json_path else ""))
    if llm_classifier is not None:
        usage = llm_classifier.usage
        print(
            f"LLM usage ({llm_classifier.model}): {usage.calls} call(s), "
            f"{usage.input_tokens} input tokens, {usage.output_tokens} output tokens",
            file=sys.stderr,
        )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``inbox-triage`` console script."""
    args = build_parser().parse_args(argv)
    if args.command == "run":
        return _run(args)
    return 2  # pragma: no cover - argparse rejects unknown commands
