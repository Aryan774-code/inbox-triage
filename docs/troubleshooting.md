# Troubleshooting

The messages a new user is most likely to see, and what to do about each. Every
error is one line on stderr that starts with `inbox-triage: error:`; the exit
codes are in the [reference](reference.md#exit-codes). The outputs below were
captured from the tool and are checked by a test.

## `inbox-triage: command not found`

The command is installed into the virtual environment. Activate it first
(`.venv\Scripts\activate` on Windows, `source .venv/bin/activate` elsewhere),
or run `python -m inbox_triage run ...`, which is the same program.

## "No such file or directory"

```text
$ inbox-triage run nowhere
inbox-triage: error: No such file or directory: nowhere
```

The path is read relative to the folder you are in. Check the spelling, or give
the full path. Put quotes around a path with spaces.

## "no messages found"

```text
$ inbox-triage run samples --date 2026-01-01
inbox-triage: error: no messages found in samples
```

Exit code 1. Either the folder holds no mail the tool recognises, or the date
options left nothing.

- A directory is searched for `*.eml` files, for mbox files named `.mbox` or
  `.mbx` (or with no extension and a first line starting with `From `), and for
  Maildir folders. A file with another extension, such as `.txt` or `.msg`, is
  not picked up from a directory: give its path directly, or rename it. Outlook
  `.msg` and `.pst` files are not supported; export to `.eml` or mbox first.
- With `--date`, `--since` or `--until`, a message without a readable `Date`
  header is always left out. Run once without them to see what is there.
- `--since` and `--until` are in UTC unless you pass `--tz local` or an offset.

## A date option is refused

```text
$ inbox-triage run samples --since yesterday
...
inbox-triage run: error: argument --since: 'yesterday' is not a date (YYYY-MM-DD) or a time (YYYY-MM-DDTHH:MM, optionally +HH:MM)
```

The `...` stands for the usage summary. Write dates as `2026-12-28` and times as `2026-12-28T09:00`. A negative time
zone offset must be attached with an equals sign, `--tz=-08:00`; written as
`--tz -08:00` it is taken for another option and you get "expected one
argument".

## "invalid rules file"

```text
$ inbox-triage run samples --rules typo-rules.toml
inbox-triage: error: invalid rules file: sender override 'family': unknown key 'priorty' (allowed: addresses, category, domains, name, priority)
```

The message names the rule and the key. Common causes:

- A misspelt key or table name. Since version 0.3.0 these are errors; before,
  they were ignored and the rule did less than you thought.
- `invalid TOML`: a missing quote or bracket. The line number is in the message.
- A regular expression that does not compile. In TOML, write regular
  expressions in single quotes (`'\bdue\b'`) so backslashes are kept.
- A file that holds only your additions. `--rules` replaces the built-in rules;
  it does not add to them. Start from a copy of `default_rules.toml`.

## Everything is `personal`, or the priorities look wrong

Open the digest and read the "Why" line of a message: it lists every rule that
matched and every bonus. "no rule matched; default category 'personal'" means
none of the rule words is in the message. The rules are English keywords; see
[evaluation.md](evaluation.md) for the kinds of mail they get wrong.

## "skipped" warnings

```text
$ inbox-triage run samples --out small.md --max-message-bytes 600 --digest-date 2026-12-28
inbox-triage: warning: skipped samples/02-review-request.eml: MessageTooLargeError: larger than the limit of 600 bytes
inbox-triage: warning: skipped samples/03-invoice.eml: MessageTooLargeError: larger than the limit of 600 bytes
inbox-triage: warning: skipped samples/04-newsletter.eml: MessageTooLargeError: larger than the limit of 600 bytes
Triaged 4 message(s) from samples
  100  urgent         URGENT: checkout API returning 500s in production
   70  action-needed  Action required: renew your VPN certificate
   40  personal       Dinner on Saturday?
    0  spam-like      CONGRATULATIONS!!! YOU HAVE WON $2,500,000
Wrote small.md and small.json
```

A file, folder or message that cannot be read is left out, listed under "Skipped" in
the digest, and the run goes on. The exit code is then 3, "partial result",
so that a script can tell; the digest is complete for every other message.

- `MessageTooLargeError`: the message is over `--max-message-bytes` (25 MiB by
  default). Raise the limit, or pass `0` for none.
- `PermissionError`: the file or folder is not readable by your user. The rest of the
  input is still read. If it is the folder you gave, there is nothing left to read:
  "no messages found", exit code 1.
- `MboxFormatError`: a `.mbox` or `.mbx` file has text that belongs to no message. In
  an mbox file a line starting with `From ` stands above each message. If the file is a
  single message, rename it to `.eml`.
- `RecursionError`: the message is nested too deeply for Python's `email`
  package. Such a message is almost certainly hostile.

## An output path is refused

```text
$ inbox-triage run samples --out digest.json
inbox-triage: error: two outputs would be written to digest.json; use different names
```

The JSON digest goes next to the Markdown one, with a `.json` suffix. Name the
Markdown file `digest.md`, or move the JSON with `--json`, or drop it with
`--no-json`. The tool also refuses to write over the input, over the rules file or over any `.eml`,
`.mbox` or `.mbx` file, and to write to a directory.

## Due dates say "overdue" on old mail

Due dates are compared with the digest date, which is today. For an archive,
pass the day you want to look from: `--digest-date 2026-12-28`.

## Strange characters in the terminal on Windows

Subjects are printed in the terminal's encoding, and a character it cannot show
becomes `?`. The digest files are always UTF-8 and hold the real text. Open
`digest.md` in an editor that reads UTF-8.

## `--llm` stops with an error

```text
$ inbox-triage run samples --llm
inbox-triage: error: ANTHROPIC_API_KEY is not set; cannot use the LLM classifier
```

Set the key in your environment and install the extra with
`pip install -e ".[llm]"`. Before you do, read
[what `--llm` sends and costs](reference.md#the-optional-llm-classifier). When
a call fails during a run, the rules classify that message and the digest says
so; the run does not stop.

## Tests fail on a fresh clone

Run `pip install -e ".[dev]"` inside the virtual environment first: the tests
need `pytest` and `hypothesis`. If a test in `tests/test_evalset.py` fails
after you edited a file under `evalset/`, run `python evalset/build.py` and
`python evalset/score.py`, and update the numbers in `docs/evaluation.md` and
`README.md`.
