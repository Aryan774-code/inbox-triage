# inbox-triage

Rule-based email triage for the command line. It reads `.eml` files or an mbox
archive, puts each message into a category, gives it a priority score, pulls
out action items and dates, groups replies into threads, and writes a digest as
Markdown, JSON and optionally HTML.

The default path is fully offline and deterministic: a small rule engine
configured in TOML, where every decision is explained by the names of the
rules that fired. An optional classifier that calls the Anthropic Messages API
sits behind the same interface and is off unless you ask for it.

## Why

Most of the work in clearing an inbox is sorting: what needs an answer today,
what is a bill, what is a newsletter. That sorting is mostly pattern matching,
so it is a good fit for plain rules that can be read, tested and changed,
rather than a model whose reasons you cannot inspect. This project is a small,
readable implementation of that idea, with an LLM as an opt-in alternative
instead of a requirement.

## What it does

- Parses `.eml` files, directories of them, and mbox archives with the standard
  library `email` and `mailbox` packages (HTML-only messages are converted to text).
- Classifies each message as `urgent`, `action-needed`, `invoice`, `newsletter`,
  `spam-like` or `personal` (the categories come from the rules file, so you can
  define your own).
- Computes a priority from 0 to 100 and lists the reasons.
- Extracts action items (sentences that read like requests) and dates
  (`2026-12-30`, `5 January 2027`, `tomorrow`, `Wednesday`, ...), resolving
  relative dates against the date the message was sent.
- Marks deadlines ("by Friday", "due date: 15 January") as overdue, due today or
  upcoming, relative to the date of the digest.
- Groups messages into threads by their `Message-ID`, `In-Reply-To` and
  `References` headers.
- Adjusts priority or category for senders you list (a VIP list, for example).
- Writes `digest.md` and `digest.json`, and a self-contained HTML page with `--html`.
- Skips a file or message it cannot read, with a warning and a "Skipped" entry in
  the digest, instead of stopping.

## Architecture

```
.eml / mbox ──> parser.py ──> Email
                                │
                 classifier.py  │   Classifier protocol
                 ├─ rules.py    │   RuleClassifier (default, offline, TOML rules)
                 └─ llm.py      │   AnthropicClassifier (optional, falls back to rules)
                                ▼
                 pipeline.py: classify + extract.py (action items, dates)
                              + priority bonus + sender override
                                │
                                ▼
                 digest.py (+ threads.py) ──> digest.md, digest.json
                 html_digest.py ──> digest.html (optional)
```

| Module | Responsibility |
| --- | --- |
| `models.py` | Dataclasses: `Email`, `Classification`, `DateMention`, `TriageResult` |
| `parser.py` | `.eml`, directory and mbox loading; HTML to text |
| `rules.py` + `default_rules.toml` | Rule engine, sender overrides and the default configuration |
| `extract.py` | Action item, date and due date heuristics |
| `threads.py` | Groups messages by their threading headers |
| `classifier.py` | The `Classifier` protocol (`classify(email) -> Classification`) |
| `llm.py` | `AnthropicClassifier`, the optional LLM backend |
| `pipeline.py` | Runs the steps for each message and sorts by priority |
| `digest.py` | Markdown and JSON output |
| `html_digest.py` | HTML output |
| `text.py` | Removes control characters from untrusted text before display |
| `cli.py` | `inbox-triage` command |

### How the rules work

Each rule belongs to a category and has a `weight`. A rule matches when all of
its conditions hold; a matching rule adds its weight to its category. The
category with the highest total wins (ties are broken by `category_order`), and
a message that matches nothing gets `default_category`.

```
priority = base_priority
         + category_priority[winning category]
         + priority of each matched rule in that category
         + 5 per action item (max 15)
         + 10 if a mentioned date falls within 2 days of the sent date
         + priority of the matching sender override (see below)
```

clamped to 0..100. The two bonuses are skipped for `newsletter` and
`spam-like`. All of these numbers live in the rules file.

A rule looks like this:

```toml
[[rules]]
name = "invoice-subject"
category = "invoice"
weight = 3
[rules.match]
subject_contains = ["invoice", "receipt", "payment due"]
```

Available conditions: `subject_contains`, `body_contains`, `text_contains`,
`from_contains`, `from_domain`, `has_header`, `subject_regex`, `text_regex`,
`subject_all_caps`, `has_attachment`, `attachment_name_contains`. Several
conditions in one rule are AND-ed; a list means "any of". The full default
configuration, with comments, is in
[`src/inbox_triage/default_rules.toml`](src/inbox_triage/default_rules.toml).
Copy it, edit it, and pass it with `--rules`.

### Sender overrides

Known senders get their own table, for example a VIP list:

```toml
[[sender_overrides]]
name = "vip"                       # shown in the reasons
addresses = ["dana@example.com"]   # and/or domains = ["example.com"]
priority = 20                      # added after everything else; may be negative
category = "urgent"                # optional: always use this category
```

The digest explains an override like any other rule, for example
`sender override 'vip' (address dana@example.com): +20 priority`. At most one
override applies to a message: an address match beats a domain match, and
otherwise the first one in the file wins. Overrides also apply with `--llm`.

- Only the parsed `From` address counts. `"dana@example.com" <x@evil.example>`
  is `x@evil.example`. If `From` lists several addresses, all must match.
- Domains must be equal: `example.com` matches neither `evil-example.com` nor
  `mail.example.com`. (The `from_domain` rule condition does include subdomains.)
- **A `From` header can be forged.** This tool does not check SPF, DKIM or DMARC,
  so an override tells you who a message claims to be from, not who sent it. Do
  not treat a high priority as proof that a message is genuine.

### How threads work

Two messages share a thread when their `Message-ID`, `In-Reply-To` or
`References` headers connect them, also through a message that is not in the
input. Input order, duplicate ids and reference loops do not matter. Messages
with the same subject but no header link are not grouped. Threads do not change
any priority: each message is still scored on its own.

## Install

Requires Python 3.11 or newer. There are no runtime dependencies.

```bash
git clone https://github.com/Aryan774-code/inbox-triage.git
cd inbox-triage
python -m venv .venv
.venv\Scripts\activate          # Windows; on Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"         # add ",llm" inside the brackets for the optional LLM backend
```

## Usage

```bash
inbox-triage run <path> --out digest.md
```

`<path>` is a `.eml` file, an mbox file, or a directory (searched recursively).

| Option | Meaning |
| --- | --- |
| `--out PATH` | Markdown digest (default `digest.md`) |
| `--json PATH` | JSON digest (default: `--out` with a `.json` suffix) |
| `--no-json` | Skip the JSON file |
| `--html PATH` | Also write an HTML digest: one file, no scripts, nothing loaded from the network |
| `--rules FILE` | Use your own TOML rules |
| `--date YYYY-MM-DD` | Only messages sent on that date, which is also used as the digest date |
| `--llm` | Classify with the Anthropic API (see below) |
| `--quiet` | No output on success |

### Example

The repository ships seven synthetic messages in [`samples/`](samples). All
senders are fictional and use reserved `example.com`/`.org`/`.net` domains.
This is the actual output of running the tool on them:

```text
$ inbox-triage run samples --out digest.md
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
- Why: action-subject (+3 action-needed); direct-request (+2 action-needed); +5 priority: 1 action item(s); +10 priority: date within 2 day(s) of sending (2026-12-30)
- Due: 2026-12-30 (due in 2 day(s))
- Dates mentioned: 2026-12-30 ("2026-12-30")
- Action items:
  - You must complete the renewal by 30 December 2026.
```

And one entry from `digest.json`:

```json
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
    "+10 priority: date within 2 day(s) of sending (2026-12-30)"
  ],
  "action_items": ["You must complete the renewal by 30 December 2026."],
  "dates": [{"text": "2026-12-30", "date": "2026-12-30"}],
  "attachments": [],
  "due": [{"text": "2026-12-30", "date": "2026-12-30", "status": "upcoming", "days": 2}],
  "thread_id": "<sample-0007@mail.example.com>"
}
```

(The JSON file is pretty-printed with one array element per line; the short
arrays above were joined by hand to save space.)

The samples contain no replies. With a two-message conversation as input, the
digest also has a section like this:

```markdown
## Threads

- Budget sheet - 2 messages, highest priority 80
  - 2026-12-28 09:00 - Dana Kim: Budget sheet (action-needed, 80)
  - 2026-12-28 10:15 - Alex Rivera: Re: Budget sheet (personal, 40)
```

In the JSON, the top-level `threads` list has one entry per thread, including
threads of one message. Its `messages` field holds positions in the top-level
`messages` list. `skipped` lists what could not be read.

### Untrusted content

Anyone can send you an email, so subjects, names, file names and body text are
treated as hostile. In Markdown, markup characters are escaped with a backslash;
in HTML, everything is escaped and a Content-Security-Policy blocks scripts and
external resources. Control characters and text-direction overrides are removed
from both, and from the terminal output. A plain URL stays visible as text, and
some Markdown viewers turn it into a link. The JSON file holds the
original text, so escape it yourself before showing it.

### Optional: classify with an LLM

```bash
pip install -e ".[llm]"
# set ANTHROPIC_API_KEY in your environment first
inbox-triage run samples --out digest.md --llm
```

With `--llm`, `AnthropicClassifier` sends each message (sender, subject, date,
attachment names and body) to the Anthropic Messages API through the official
`anthropic` SDK and asks for a category, a priority and a one-sentence reason
as JSON. Things to know before turning it on:

- **It sends your email content to a third-party API and costs money.** The
  token usage of the run is printed to stderr at the end.
- The model is read from `TRIAGE_MODEL` and defaults to `claude-sonnet-5-6`.
  The key is read from `ANTHROPIC_API_KEY`; the tool exits with an error if it
  is not set and never prints it.
- If a call fails, or the reply is not valid, the rule engine classifies that
  message instead and the digest says so. After three failures in a row the API
  is not called again for the rest of the run.
- Bodies longer than 20,000 characters are cut before sending; this is noted in
  the message's reasons.
- Action items and dates are always extracted locally, with or without `--llm`.

This path is covered by unit tests that use a stub client. **It has not been
run against the live API**, so treat it as untested in practice.

### Use as a library

```python
from pathlib import Path
from inbox_triage.parser import load_path
from inbox_triage.pipeline import triage
from inbox_triage.rules import RuleClassifier, load_rules

ruleset = load_rules()                      # or load_rules(Path("my-rules.toml"))
results = triage(load_path(Path("samples")), RuleClassifier(ruleset), ruleset)
for r in results:
    print(r.classification.priority, r.classification.category, r.email.subject)
```

Any object with a `classify(email) -> Classification` method satisfies the
`Classifier` protocol and can be passed to `triage`.

## Tests

```bash
python -m pytest
```

The suite (241 tests at the time of writing) runs offline in about a second. It
covers the parser (including mbox, HTML-only and malformed mail), every rule
condition, sender overrides, the default rules against the sample messages,
extraction, threads, the three digest formats with hostile content, the CLI, and
the Anthropic adapter with a stub client. A GitHub Actions workflow runs
the same command on push.

## Limitations

- The rules and the extraction heuristics are keyword based and English only.
  They will misclassify mail that does not use the expected wording; no
  accuracy has been measured on real mailboxes.
- The seven sample messages were written to exercise the default rules, so the
  clean result above says nothing about performance on real mail.
- Action items are whole sentences containing phrases like "please" or "could
  you". There is no understanding of who is being asked or whether the request
  was already handled.
- Date extraction covers a handful of common formats. Numeric dates such as
  `03/04/2026`, times, time zones and ranges are not parsed. A weekday name
  always means its next occurrence after the sent date.
- Due dates are dates directly after wording like "by", "before", "due" or
  "expires on". Other phrasings are missed, and a deadline that was already met
  is still shown as overdue. They are not extracted from categories listed in
  `no_bonus_categories`.
- "Spam-like" is a label for obvious junk wording, not a spam filter.
- It reads files only. There is no IMAP, Gmail or Outlook connection, and it
  never modifies, moves or answers mail.
- Each message is triaged on its own, also inside a thread. A thread only
  contains messages from the current input, so `--date` can split one, and
  clients that do not send reply headers start a new thread. A message that
  refers to two conversations joins them into one.
- Quoted replies are stripped only when lines start with `>` or follow an
  "On ... wrote:" line.
- Sender overrides trust the `From` header, which can be forged.

## Roadmap

- IMAP source, so the tool can read a live mailbox (read-only).
- Triage a thread as a whole (for example, lower the priority once it is answered).
- More date formats.
- A small labelled sample set to measure rule changes against.

## License

MIT, see [LICENSE](LICENSE).
