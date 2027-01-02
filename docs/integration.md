# Using inbox-triage from another program

This page is the contract for programs that run `inbox-triage` or import it.
What is written here (the command lines, the JSON shape and the exit codes)
will not change inside 0.4.x. Everything else may; see
[Stability](../README.md#stability).

## The command

```bash
inbox-triage run <path> --json -
```

`<path>` is a `.eml` file, an mbox file, a Maildir folder or a directory of
them. With `--json -`:

- **Standard output carries one JSON document, the digest, and nothing else.**
  It is ASCII only (other characters are written as `\uXXXX` escapes), so it
  reads the same whatever the console encoding is. It is pretty-printed and
  ends with a newline. On Windows the line endings may be CRLF, which JSON
  parsers ignore.
- The summary for people, warnings and errors go to standard error. `--quiet`
  drops the summary; warnings and errors are still printed.
- **No file is written** unless you also pass `--out FILE` (Markdown) or
  `--html FILE`.
- When the exit code is 1 or 2, standard output is empty.

The triage result and the digest are the same document: `messages` is the
triage result (one entry per message with its category, priority and reasons),
and `counts`, `sections` and `threads` are the digest built from it.

Every other option of `run` works as usual: `--rules`, `--date`, `--since`,
`--until`, `--tz`, `--digest-date`, `--max-message-bytes`. Pass
`--digest-date YYYY-MM-DD` when you need the same output on every run, because
due dates are "overdue" or "upcoming" relative to that day (default: today).

`inbox-triage run <path> --out digest.md` (without `--json -`) writes the same
JSON to `digest.json` next to the Markdown file, as UTF-8 with LF line endings
and non-ASCII characters written as themselves.

`python -m inbox_triage` is the same program. Start it with an argument list,
not a shell string, so that paths with spaces need no quoting:

```python
import json, subprocess, sys

done = subprocess.run(
    [sys.executable, "-m", "inbox_triage", "run", "samples", "--json", "-", "--quiet"],
    capture_output=True, check=False,
)
if done.returncode in (0, 3):          # 3: some messages were skipped
    digest = json.loads(done.stdout)
```

## Exit codes

| Code | Name | Meaning | Standard output with `--json -` |
| ---: | --- | --- | --- |
| 0 | success | Every message that was found was triaged | The digest |
| 1 | input error | There was nothing to triage: no message in `<path>`, none that could be read, or none left after `--date`/`--since`/`--until` | Empty |
| 2 | bad usage | The command could not run: an unknown or badly formed option, options that cannot be combined, a path that does not exist, an invalid rules file, an output that cannot be written or that would overwrite mail or the rules file, or `--llm` without its key, package or a usable address | Empty |
| 3 | partial result | A digest was produced, but at least one message, file or folder was skipped (unreadable, not an mbox file though its name says so, or larger than `--max-message-bytes`). `partial` is `true` and `skipped` says which and why | The digest |

Codes 0 and 3 are the only ones that come with a digest. Up to 0.3.0 a run that
skipped messages ended with 0.

A message that `--llm` could not classify is classified by the rules instead.
That is not a partial result; the count is in `llm.fallbacks`.

## The JSON digest

The machine-readable description is [`digest.schema.json`](digest.schema.json)
(JSON Schema). A test validates real output against it, and fails when the tool
writes a field the schema does not list.

`schema_version` is `1`. It goes up only when a field is removed, renamed or
changes meaning. New fields may be added without a new number, so ignore
fields you do not know.

| Field | Type | Meaning |
| --- | --- | --- |
| `schema_version` | integer | `1` |
| `generated_on` | string | The digest date, `YYYY-MM-DD` |
| `source` | string | The path that was read, with `/` separators |
| `total` | integer | Number of messages triaged (the length of `messages`) |
| `partial` | boolean | `true` when `skipped` is not empty |
| `counts` | object | Messages per category, in the order of each category's highest-priority message |
| `sections` | object | The sections of the Markdown digest as data, see below |
| `messages` | array | One entry per message, highest priority first |
| `threads` | array | One entry per thread, including threads of one message |
| `skipped` | array | What could not be read or was too large: `source`, `error` |
| `duplicates` | array | Repeated copies that were left out: `id`, `source`, `duplicate_of` |
| `llm` | object or null | `null` unless `--llm` was used: `model`, `base_url` (`null` for the default Anthropic address; never holds a password), `calls`, `input_tokens`, `output_tokens`, `fallbacks` |

One entry of `messages`:

| Field | Type | Meaning |
| --- | --- | --- |
| `id` | string | The `Message-ID`, or the source when there is none |
| `source` | string | The file, or `file#n` for a message in an mbox or Maildir |
| `subject`, `from`, `from_name` | string | As parsed; `from` is the address. Untrusted text, not escaped |
| `date` | string or null | The sent time in ISO 8601, or `null` when it is missing or unreadable |
| `category` | string | One of the categories of the rules file; with the built-in rules `urgent`, `action-needed`, `invoice`, `newsletter`, `spam-like` or `personal` |
| `priority` | integer | 0 to 100 |
| `classified_by` | string | `rules` or `llm` |
| `reasons` | array of strings | Why: the rules that matched, bonuses, overrides |
| `action_items` | array of strings | Sentences that read like requests |
| `dates` | array | Dates mentioned: `text`, `date` |
| `attachments` | array of strings | Attachment file names |
| `due` | array | Due dates: `text`, `date`, `status` (`overdue`, `today` or `upcoming`), `days` (from the digest date; negative when overdue) |
| `thread_id` | string | The `id` of the entry of `threads` this message belongs to |

`sections` (every `message` or `messages` value is a position in the top-level
`messages` array, counted from 0):

| Field | Meaning |
| --- | --- |
| `summary` | `category` and `count`, one entry per category, in the order of `counts` |
| `top_priorities` | The first five messages |
| `due_dates` | Every due date, earliest first: the fields of `due` plus `message` |
| `action_items` | Every action item: `text` and `message` |
| `by_category` | `category` and its `messages`, in the order of `counts` |

One entry of `threads`: `id`, `subject`, `count`, `priority` (the highest in the
thread), `first_date`, `last_date`, `participants` and `messages` (positions,
oldest first).

### A real example

The complete output of this command, run in a clone of the repository:

```text
inbox-triage run samples/07-vpn-certificate.eml --json - --digest-date 2026-12-28
```

```json
{
  "schema_version": 1,
  "generated_on": "2026-12-28",
  "source": "samples/07-vpn-certificate.eml",
  "total": 1,
  "partial": false,
  "counts": {
    "action-needed": 1
  },
  "sections": {
    "summary": [
      {
        "category": "action-needed",
        "count": 1
      }
    ],
    "top_priorities": [
      0
    ],
    "due_dates": [
      {
        "text": "2026-12-30",
        "date": "2026-12-30",
        "status": "upcoming",
        "days": 2,
        "message": 0
      }
    ],
    "action_items": [
      {
        "text": "You must complete the renewal by 30 December 2026.",
        "message": 0
      }
    ],
    "by_category": [
      {
        "category": "action-needed",
        "messages": [
          0
        ]
      }
    ]
  },
  "messages": [
    {
      "id": "<sample-0007@mail.example.com>",
      "source": "samples/07-vpn-certificate.eml",
      "subject": "Action required: renew your VPN certificate",
      "from": "helpdesk@it.example.com",
      "from_name": "IT Helpdesk",
      "date": "2026-12-28T07:30:00+00:00",
      "category": "action-needed",
      "priority": 70,
      "classified_by": "rules",
      "reasons": [
        "action-subject (+3 action-needed)",
        "direct-request (+2 action-needed)",
        "+5 priority: 1 action item(s)",
        "+10 priority: due date within 2 day(s) of sending (2026-12-30)"
      ],
      "action_items": [
        "You must complete the renewal by 30 December 2026."
      ],
      "dates": [
        {
          "text": "2026-12-30",
          "date": "2026-12-30"
        }
      ],
      "attachments": [],
      "due": [
        {
          "text": "2026-12-30",
          "date": "2026-12-30",
          "status": "upcoming",
          "days": 2
        }
      ],
      "thread_id": "<sample-0007@mail.example.com>"
    }
  ],
  "threads": [
    {
      "id": "<sample-0007@mail.example.com>",
      "subject": "Action required: renew your VPN certificate",
      "count": 1,
      "priority": 70,
      "first_date": "2026-12-28T07:30:00+00:00",
      "last_date": "2026-12-28T07:30:00+00:00",
      "participants": [
        "helpdesk@it.example.com"
      ],
      "messages": [
        0
      ]
    }
  ],
  "skipped": [],
  "duplicates": [],
  "llm": null
}
```

A test runs the command and compares its output with this block.

## From Python

```python
from datetime import date
from inbox_triage import triage_path

digest = triage_path("samples", digest_date=date(2026, 12, 28))
for message in digest["messages"]:
    print(message["priority"], message["category"], message["subject"])
```

`triage_path(path, *, rules=None, digest_date=None, max_message_bytes=26214400,
classifier=None)` returns the digest described above as a dictionary. It writes
no file and prints nothing.

- `path`: a string or `Path`.
- `rules`: a TOML rules file, or a `RuleSet` from `inbox_triage.rules.load_rules`.
  Default: the built-in rules.
- `digest_date`: a `datetime.date`. Default: today.
- `max_message_bytes`: larger messages are skipped; `None` or `0` for no limit.
- `classifier`: any object with `classify(email) -> Classification`, in place
  of the rule engine.

Where the command uses exit codes, the function does this:

| Situation | Command | `triage_path` |
| --- | --- | --- |
| The path does not exist | exit 2 | raises `FileNotFoundError` |
| The rules file is invalid | exit 2 | raises `inbox_triage.rules.RuleConfigError` (a `ValueError`) |
| Nothing to triage | exit 1 | returns a digest with `"total": 0` |
| Some messages were skipped | exit 3 | returns a digest with `"partial": true` |

`inbox_triage.SCHEMA_VERSION` is the number in `schema_version`. The other
modules (`parser`, `pipeline`, `rules`, `digest`) can be imported too, as the
README shows, but only `triage_path` and `SCHEMA_VERSION` are covered by the
promise at the top of this page.

## Sending `--llm` requests somewhere else

`--llm` asks Claude for the category through the official `anthropic` SDK. By
default the SDK talks to the Anthropic API. To send the requests to another
address that speaks the Anthropic Messages API (`POST <address>/v1/messages`),
such as a gateway on your own machine, use either of these:

```bash
inbox-triage run mail --llm --llm-base-url http://127.0.0.1:8080
ANTHROPIC_BASE_URL=http://127.0.0.1:8080 inbox-triage run mail --llm
```

- The option wins over the environment variable. Without either, nothing changes.
- The address must start with `http://` or `https://`. Anything else is exit
  code 2, and the error does not repeat the value.
- The key is still read from `ANTHROPIC_API_KEY` and is sent to that address,
  so use the key that address expects (a gateway's own key, for example). Which
  header carries it is decided by the `anthropic` package, not by this tool:
  version 2.25.0, the one the tests ran with, sends `Authorization: Bearer`.
  A gateway that reads only `x-api-key` will answer 401.
- Redirects are not followed, so a server at that address cannot pass the mail
  on to a third one through this tool.
- The run prints `inbox-triage: note: --llm sends mail content to <address>` on
  standard error, and a warning when the address is plain `http` to another
  machine. A user name or password in the address is never printed or written
  to the digest.

**This has been tested against a local stub server only**, with the real SDK. It
has not been run against the live Anthropic API or against any real gateway.
