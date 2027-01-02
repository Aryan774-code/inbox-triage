# inbox-triage

Rule-based email triage for the command line. It reads `.eml` files, mbox
archives and Maildir folders, puts each message into a category, gives it a priority score, pulls
out action items and dates, groups replies into threads, and writes a digest as
Markdown, JSON and optionally HTML.

The default path is fully offline and deterministic: a small rule engine
configured in TOML, where every decision is explained by the names of the
rules that fired. An optional classifier that calls the Anthropic Messages API
sits behind the same interface and is off unless you ask for it.

## Why

Most of the work in clearing an inbox is sorting: what needs an answer today,
what is a bill, what is a newsletter. That sorting is mostly pattern matching,
so it fits plain rules that can be read, tested and changed, rather than a
model whose reasons you cannot inspect. An LLM is an opt-in alternative.

## What it does

- Parses `.eml` files, mbox archives (with or without a file extension), Maildir
  folders and directories of them with the standard library `email` and `mailbox`
  packages. HTML-only messages, and messages whose plain-text part is blank, are
  converted from HTML to text.
- Classifies each message as `urgent`, `action-needed`, `invoice`, `newsletter`,
  `spam-like` or `personal` (the categories come from the rules file, so you can
  define your own).
- Computes a priority from 0 to 100 and lists the reasons.
- Extracts action items (sentences that read like requests) and dates
  (`2026-12-30`, `5 January 2027`, `tomorrow`, `Wednesday`, ...), resolving
  relative dates against the date the message was sent (in a forward: the original).
- Marks deadlines ("by Friday", "due date: 15 January") as overdue, due today or
  upcoming, relative to the date of the digest.
- Groups messages into threads by their `Message-ID`, `In-Reply-To` and
  `References` headers.
- Adjusts priority or category for senders you list (a VIP list, for example).
- Writes `digest.md` and `digest.json`, and a self-contained HTML page with `--html`.
- Skips a file or message it cannot read, or one larger than
  `--max-message-bytes`, with a warning and a "Skipped" entry in the digest,
  instead of stopping.
- Counts a message once when the input holds several copies of it, and lists the
  copies under "Duplicates".

## Install

Requires Python 3.11 or newer. There are no runtime dependencies.

### Install a release

Download the wheel (`inbox_triage-<version>-py3-none-any.whl`) from the
[Releases page](https://github.com/Aryan774-code/inbox-triage/releases) and
install the file:

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows; on Linux/macOS: source .venv/bin/activate
pip install inbox_triage-0.4.4-py3-none-any.whl
```

**Do not run `pip install inbox-triage`.** This project is not published on
PyPI, so that name there, now or later, is not this tool.

### Install from a clone

```bash
git clone https://github.com/Aryan774-code/inbox-triage.git
cd inbox-triage
python -m venv .venv
.venv\Scripts\activate          # Windows; on Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"         # add ",llm" inside the brackets for the optional LLM backend
```

The clone also holds the sample messages, the evaluation set and the tests.

## Usage

```bash
inbox-triage run <path> --out digest.md
```

`<path>` is a `.eml` file, an mbox file, a Maildir folder, or a directory that
is searched for all three. Nothing is ever changed in the mail it reads.
`python -m inbox_triage` is the same command.

The options most people need:

| Option | Meaning |
| --- | --- |
| `--out PATH` | Markdown digest (default `digest.md`); the JSON digest is written next to it |
| `--html PATH` | Also write a self-contained HTML digest |
| `--rules FILE` | Use your own TOML rules |
| `--since WHEN`, `--until WHEN` | Only messages sent in that window |
| `--date YYYY-MM-DD` | Only messages sent on that date |
| `--digest-date YYYY-MM-DD` | The day due dates are compared with (default: today) |
| `--json -` | Write the JSON digest to standard output for another program |
| `--llm` | Classify with the Anthropic API instead of the rules (sends mail content to a third party) |

Every option, rule condition, setting, output field and exit code is in
[docs/reference.md](docs/reference.md).

## Example

The repository ships seven synthetic messages in [`samples/`](samples). All
senders are fictional and use reserved `example.com`/`.org`/`.net` domains.
This is the actual output of running the tool on them. `--digest-date` fixes the day
that due dates are compared with, so the result is the same whenever you run it:

```text
$ inbox-triage run samples --out digest.md --digest-date 2026-12-28
Triaged 7 message(s) from samples
  100  urgent         URGENT: checkout API returning 500s in production
   70  action-needed  Action required: renew your VPN certificate
   65  action-needed  Review needed: Q1 automation roadmap draft
   55  invoice        Invoice INV-2041 from Brightleaf Office Supplies
   40  personal       Dinner on Saturday?
   15  newsletter     Automation Weekly #212: scheduling agents, flaky cron jobs, and more
    0  spam-like      CONGRATULATIONS!!! YOU HAVE WON $2,500,000
Wrote digest.md and digest.json
```

Part of the resulting `digest.md`:

```markdown
# Inbox digest - 2026-12-28

Source: `samples` - 7 message(s)

## Top priorities

| Priority | Category | From | Subject |
| ---: | --- | --- | --- |
| 100 | urgent | Priya Nair | URGENT: checkout API returning 500s in production |
| 70 | action-needed | IT Helpdesk | Action required: renew your VPN certificate |
| 65 | action-needed | Tomas Lindqvist | Review needed: Q1 automation roadmap draft |

## Due dates

- 2026-12-28 (due today): URGENT: checkout API returning 500s in production _(Priya Nair)_
- 2026-12-30 (due in 2 day(s)): Action required: renew your VPN certificate _(IT Helpdesk)_

## Action items

- [ ] Please roll back yesterday's deploy immediately and confirm in the incident channel. _(Priya Nair: URGENT: checkout API returning 500s in production)_
- [ ] We need a status update for customers by 10:00 today. _(Priya Nair: URGENT: checkout API returning 500s in production)_
- [ ] You must complete the renewal by 30 December 2026. _(IT Helpdesk: Action required: renew your VPN certificate)_

#### Action required: renew your VPN certificate

- From: IT Helpdesk <helpdesk@it.example.com>
- Sent: 2026-12-28T07:30:00+00:00
- Priority: 70 (classified by rules)
- Why: action-subject (+3 action-needed); direct-request (+2 action-needed); +5 priority: 1 action item(s); +10 priority: due date within 2 day(s) of sending (2026-12-30)
- Due: 2026-12-30 (due in 2 day(s))
- Dates mentioned: 2026-12-30 ("2026-12-30")
- Action items:
  - You must complete the renewal by 30 December 2026.
```

The JSON digest holds the same information for programs; its fields are listed
in [docs/reference.md](docs/reference.md#the-json-digest).

## Documentation

- [docs/tutorial.md](docs/tutorial.md): a five-minute walk-through with the bundled samples.
- [docs/reference.md](docs/reference.md): every command, option, rule condition, setting and exit code.
- [docs/troubleshooting.md](docs/troubleshooting.md): the errors you are most likely to meet.
- [docs/integration.md](docs/integration.md): running the tool from another program: JSON, exit codes, Python.
- [docs/evaluation.md](docs/evaluation.md): how the numbers below were measured.
- [SECURITY.md](SECURITY.md): how to report a problem, and what the tool does and does not protect against.
- [CONTRIBUTING.md](CONTRIBUTING.md): set-up, the checks to run, and the rules for changes.
- [CHANGELOG.md](CHANGELOG.md): what changed in each version.

## How the rules work

Each rule belongs to a category and has a `weight`. A rule matches when all of
its conditions hold; a matching rule adds its weight to its category. The
category with the highest total wins, and a message that matches nothing gets
the default category. The priority is a base value plus points for the
category, the matched rules, action items, a near due date and a sender
override, limited to 0..100. Every decision is listed in the digest:

```toml
[[rules]]
name = "invoice-subject"
category = "invoice"
weight = 3
[rules.match]
subject_contains = ["invoice", "receipt", "payment due"]
```

The default rules, with comments, are in
[`src/inbox_triage/default_rules.toml`](src/inbox_triage/default_rules.toml).
Copy the file, edit it, and pass it with `--rules`. A misspelt key is an error,
not something that is quietly ignored.

## Measured quality

The default rules were scored on 108 labelled messages in [`evalset/`](evalset),
18 for each category, about half of them written as hard cases: forwarded
chains, HTML-only mail, non-ASCII headers, newsletters that look urgent and
invoices that look like spam.

**The data is synthetic and was written alongside the tool**, by the same
authors as the rules. The numbers show how the rules behave on these messages.
They are not a measurement on a real mailbox, and will be lower on one.

Messages: 108. Correct category: 94 (87.0%).

| Category | Labelled | Predicted | Correct | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| urgent | 18 | 21 | 17 | 0.81 | 0.94 | 0.87 |
| action-needed | 18 | 19 | 17 | 0.90 | 0.94 | 0.92 |
| invoice | 18 | 17 | 17 | 1.00 | 0.94 | 0.97 |
| newsletter | 18 | 17 | 15 | 0.88 | 0.83 | 0.86 |
| spam-like | 18 | 16 | 14 | 0.88 | 0.78 | 0.82 |
| personal | 18 | 18 | 14 | 0.78 | 0.78 | 0.78 |

Confusion table (rows: the label; columns: what the tool said):

| Label | urgent | action-needed | invoice | newsletter | spam-like | personal |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| urgent | 17 | 0 | 0 | 0 | 0 | 1 |
| action-needed | 0 | 17 | 0 | 0 | 0 | 1 |
| invoice | 0 | 0 | 17 | 1 | 0 | 0 |
| newsletter | 2 | 0 | 0 | 15 | 1 | 0 |
| spam-like | 1 | 1 | 0 | 0 | 14 | 2 |
| personal | 1 | 1 | 0 | 1 | 1 | 14 |

The score was 93 of 108 up to 0.3.0. For 0.4.0 the fifteen misses were read as
a set: one was a rule bug (rules read quoted earlier messages) and was fixed;
fourteen are judgement calls or limits of keyword rules and were left alone.
**The 94 is not independent of the set**: the fix came from reading it. See
[docs/evaluation.md](docs/evaluation.md); `python evalset/score.py` prints the table.

## Use from another program

```bash
inbox-triage run samples --json -      # the digest as JSON on standard output, nothing else
```

```python
from inbox_triage import triage_path

digest = triage_path("samples")             # the same dictionary; nothing is written
for m in digest["messages"]:
    print(m["priority"], m["category"], m["subject"])
```

The JSON shape, the exit codes and the function are written down in
[docs/integration.md](docs/integration.md). `--llm` requests can be sent to
another address, such as a local gateway, with `--llm-base-url` or `ANTHROPIC_BASE_URL`.

## Stability

The tool stays at 0.x. The command lines, JSON shapes and exit codes in
[docs/integration.md](docs/integration.md) will not change inside 0.4.x.
Everything else may: the Markdown and HTML digests, the default rules and their
scores, messages on standard error, and Python modules other than `triage_path`.

## Tests

```bash
python -m pytest                 # add --cov for a coverage report
ruff check .
mypy src
```

The suite runs offline: no test calls a live service, and the `--llm` tests use
a stub on `127.0.0.1`. It includes property-based tests, tests that run the
examples in the documentation, and one that scores the evaluation set. GitHub
Actions runs it on Python 3.11 to 3.14 on Linux and on one Windows job, with
ruff, mypy and a package build. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Limitations

- The rules and the extraction heuristics are keyword based and English only.
  They misclassify mail that does not use the expected wording; see
  [docs/evaluation.md](docs/evaluation.md) for examples. No accuracy has been
  measured on real mailboxes.
- Rules leave quoted replies out but read forwarded text, so a forwarded
  newsletter is filed as a newsletter. Quotes and forwards are recognised by the
  marks and headers of common mail programs; other styles are read as new text.
- Action items are whole sentences containing phrases like "please" or "could
  you". There is no understanding of who is being asked or whether the request
  was already handled.
- Date extraction covers a handful of common formats. Numeric dates such as
  `03/04/2026`, times and ranges are not parsed, and a weekday name always
  means its next occurrence after the sent date. In a forward, "tomorrow" and weekday
  names count from the day the original message was sent, and are left out if that day
  cannot be read.
- Due dates are dates directly after wording like "by", "before" or "due".
  Other phrasings are missed, and a deadline that was already met is still
  shown as overdue.
- "Spam-like" is a label for obvious junk wording, not a spam filter.
- It reads files only. There is no IMAP, Gmail or Outlook connection, and it
  never modifies, moves or answers mail.
- Sender overrides trust the `From` header, which can be forged.
- The `--llm` path is tested with a stub client and against a local stub server
  only. **It has not been run against the live API**, or against a real gateway.

More detail on each of these is in [docs/reference.md](docs/reference.md#limits).

## Roadmap

- IMAP source, so the tool can read a live mailbox (read-only).
- Triage a thread as a whole (for example, lower the priority once it is answered).
- More date formats.

## License

MIT, see [LICENSE](LICENSE).
