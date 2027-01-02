# Reference

Everything the tool accepts and produces. For a guided start see the
[tutorial](tutorial.md); for error messages see [troubleshooting](troubleshooting.md).

## Commands

| Command | What it does |
| --- | --- |
| `inbox-triage run <path>` | Read mail from `<path>`, triage it and write the digest |
| `inbox-triage --version` | Print the version |
| `inbox-triage --help`, `inbox-triage run --help` | Print the options |

`python -m inbox_triage` is the same program as `inbox-triage`.

### What `<path>` can be

A `.eml` file, an mbox file, a Maildir folder, or a directory. A directory is
searched recursively for `*.eml` files, mbox files (`.mbox`, `.mbx`, or no
extension and a first line that starts with `From `) and Maildir folders (any
directory with `cur` and `new` inside; `tmp` is not read). Symbolic links to
directories are not followed. Maildir folders are only read: no message is
moved from `new` to `cur` and no flag is changed.

## Options of `run`

| Option | Meaning |
| --- | --- |
| `--out PATH` | Markdown digest (default `digest.md`). Missing folders are created. With `--json -` no Markdown is written unless `--out` is given |
| `--json PATH` | JSON digest (default: `--out` with a `.json` suffix). `--json -` writes it to standard output and nothing else there; see [integration.md](integration.md) |
| `--no-json` | Skip the JSON file |
| `--html PATH` | Also write an HTML digest: one file, no scripts, nothing loaded from the network |
| `--rules FILE` | Use your own TOML rules instead of the built-in ones |
| `--date YYYY-MM-DD` | Only messages sent on that date, in each message's own time zone. Also the digest date unless `--digest-date` is given. Cannot be combined with `--since`/`--until` |
| `--digest-date YYYY-MM-DD` | The day the digest is written for. Due dates are overdue, due today or upcoming relative to it. Filters nothing. Default: `--date` if given, otherwise today |
| `--since WHEN` | Only messages sent at or after `WHEN`: `YYYY-MM-DD`, or `YYYY-MM-DDTHH:MM` with an optional offset such as `+01:00` |
| `--until WHEN` | Only messages sent up to `WHEN`. A plain date includes that whole day |
| `--tz ZONE` | Time zone of `--since`/`--until` values that carry no offset: `UTC` (the default), `local` (this computer's zone), or an offset. Write a negative offset as `--tz=-08:00` |
| `--max-message-bytes N` | Skip a message larger than `N` bytes without reading it (default 26214400, which is 25 MiB; `0` means no limit) |
| `--llm` | Classify with the Anthropic API (see [below](#the-optional-llm-classifier)) |
| `--llm-base-url URL` | With `--llm`, send the requests to this address instead of the Anthropic API. Default: `ANTHROPIC_BASE_URL` if set |
| `--quiet` | No output on success. Warnings and errors are still printed |
| `--help` | Print the options and stop |
| `--version` | Print the version and stop (before `run`) |

`--since` and `--until` compare exact moments, so a message sent at 23:30 in
`-05:00` is on the next day in UTC. A message without a `Date` header, or with
one that cannot be read, is left out whenever `--date`, `--since` or `--until`
is used. A `Date` without a zone counts as UTC.

The outputs must be different files, none may be a directory, and none may be
the input, the `--rules` file or a mail file: a name that ends in `.eml`, `.mbox` or
`.mbx`, an existing file that starts with `From ` (a mailbox without an extension), or
anything in the `cur`, `new` or `tmp` folder of a Maildir.

## Exit codes

| Code | Meaning |
| ---: | --- |
| 0 | Success: a digest was written and no message was skipped |
| 1 | Input error: no messages were found in `<path>`, none could be read, or none were left after `--date`/`--since`/`--until` |
| 2 | Bad usage, the command could not run: an unknown or badly formed option, options that cannot be combined, a path that does not exist, an invalid rules file, an output that cannot be written or that would overwrite mail or the rules file, or `--llm` without its key, package or a usable address |
| 3 | Partial result: a digest was written, but at least one message, file or folder was skipped. They are listed in it and warned about on stderr. Up to 0.3.0 this was 0 |

Errors go to stderr as one line starting with `inbox-triage: error:`. Warnings
start with `inbox-triage: warning:`.

## Environment variables

| Variable | Used for |
| --- | --- |
| `ANTHROPIC_API_KEY` | The key for `--llm`. Required with `--llm`, never read without it, never printed |
| `TRIAGE_MODEL` | The model for `--llm` (default `claude-sonnet-5-6`) |
| `ANTHROPIC_BASE_URL` | Where `--llm` sends its requests, when `--llm-base-url` is not given. Never read without `--llm` |

## The rules file

A TOML file with four parts: `[settings]`, `[category_priority]`, any number of
`[[rules]]` and any number of `[[sender_overrides]]`. A file passed with
`--rules` replaces the built-in rules completely, so start from a copy of
[`default_rules.toml`](../src/inbox_triage/default_rules.toml). The file is read
as UTF-8. An unknown table or key, a wrong type or an invalid regular
expression is an error (exit code 2) that names the rule and the key.

### How a message is scored

Each rule belongs to a category and has a `weight`. A rule matches when all of
its conditions hold; a matching rule adds its weight to its category. The
category with the highest total wins (ties are broken by `category_order`), and
a message that matches nothing gets `default_category`.

```
priority = base_priority
         + category_priority[winning category]
         + priority of each matched rule in that category
         + 5 per action item (max 15)
         + 10 if a due date falls within 2 days of the sent date
         + priority of the matching sender override (see below)
```

The total is limited to 0..100 once, after everything has been added, so a
score of 95 with bonuses of 25 and an override of -20 ends at 100. The two bonuses are skipped for `newsletter` and
`spam-like`. All of these numbers live in the rules file.

The deadline bonus looks only at due dates: dates that follow wording such as
"by" or "due", in the subject or in the part of the body the sender wrote. The two
are read apart: a subject that ends in "deadline" says nothing about a date at the
start of the body. A
date that is only mentioned ("thanks for your help today") or that sits in a
quoted reply earns nothing.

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
`from_contains`, `from_domain`, `has_header`, `header_contains`,
`subject_regex`, `text_regex`, `subject_all_caps`, `has_attachment`,
`attachment_name_contains`. Several conditions in one rule are AND-ed; a list
means "any of".

`header_contains` takes a table of header names and the text to look for, and
ignores case. Every header listed must contain its text (or any one of a list):

```toml
[[rules]]
name = "marked-important"
category = "urgent"
weight = 2
[rules.match]
header_contains = { Importance = "high" }      # or { X-Priority = ["1", "2"] }
```

The sender sets these headers, so treat them as a hint, like the subject. When
a header appears more than once, only its first value is checked.

### `[settings]`

| Key | Default | Meaning |
| --- | --- | --- |
| `default_category` | `"personal"` | Category of a message that matches no rule |
| `base_priority` | `30` | Starting priority of every message |
| `category_order` | `[]` | Which category wins a tie: the one listed first. Categories not listed come last, in the order the rules name them |
| `no_bonus_categories` | `[]` | Categories that get no action-item or deadline bonus and no due dates |
| `action_item_bonus` | `5` | Points for each action item |
| `action_item_bonus_cap` | `15` | Most points action items can add |
| `deadline_bonus` | `10` | Points when a due date is close to the sent date |
| `deadline_window_days` | `2` | How many days after sending still count as close |

All numbers are whole numbers. The defaults in this table apply when a key is
missing from your file; the built-in rules file sets `category_order` and
`no_bonus_categories` itself.

### `[category_priority]`

One whole number for each category, added to the priority of a message in that
category, for example `urgent = 45` or `newsletter = -15`. A category that is
not listed adds nothing.

### `[[rules]]`

| Key | Required | Meaning |
| --- | --- | --- |
| `name` | yes | Shown in the reasons. Must be unique |
| `category` | yes | The category this rule votes for. Any name defines a category |
| `weight` | no (1) | How much the rule adds to its category's score |
| `priority` | no (0) | Added to the priority when the rule's category wins |
| `match` | yes | The `[rules.match]` table: one or more of the conditions below, all of which must hold |

Conditions:

| Condition | Value | Holds when |
| --- | --- | --- |
| `subject_contains` | text or list | The subject contains any of the words or phrases, as whole words, ignoring case. A space also matches several spaces or one line break |
| `body_contains` | text or list | The same, in the body. Quoted replies are left out, except in a forward (see [Limits](#limits)) |
| `text_contains` | text or list | The same, in the subject or that part of the body |
| `from_contains` | text or list | The sender's name or address contains any of the texts |
| `from_domain` | text or list | The sender's domain is one of these or a subdomain of one. A sender without `@` never matches |
| `has_header` | text or list | Any of these headers is present |
| `header_contains` | table | Every header listed contains its text (or any one of a list), ignoring case. Only the first value of a repeated header is checked |
| `subject_regex` | text | The Python regular expression is found in the subject, ignoring case |
| `text_regex` | text | The same, in the subject or that part of the body. `^` is the start of the subject and `$` the end of the body; a match cannot run from the subject into the body |
| `subject_all_caps` | `true`/`false` | The subject has at least 8 letters and all are capitals (or, with `false`, not) |
| `has_attachment` | `true`/`false` | The message has an attachment (or has none) |
| `attachment_name_contains` | text or list | Any attachment file name contains any of the texts |

Mail programs wrap long lines, so a phrase may be cut by a line break. The
`..._contains` conditions allow for that. A regular expression matches exactly what
it says: between two words write `\s` (any one white-space character) instead of a
space, as the built-in rules do.

```toml
[[rules]]
name = "purchase-order"
category = "invoice"
[rules.match]
text_regex = '\bpurchase\sorder\b'   # "order" may stand on the next line
```

## Sender overrides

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
- A `From` without an `@`, such as `root` or `boss.example`, has no domain. It
  matches neither a domain override nor `from_domain`.
- **A `From` header can be forged.** This tool does not check SPF, DKIM or DMARC,
  so an override tells you who a message claims to be from, not who sent it. Do
  not treat a high priority as proof that a message is genuine.

Keys of `[[sender_overrides]]`: `name` (required, unique), `addresses` and/or
`domains` (at least one), `priority` (a whole number, may be negative) and
`category`. Either a non-zero `priority` or a `category` is required.

## Threads

Two messages share a thread when their `Message-ID`, `In-Reply-To` or
`References` headers connect them, also through a message that is not in the
input. Input order, duplicate ids and reference loops do not matter. Messages
with the same subject but no header link are not grouped. Threads do not change
any priority: each message is still scored on its own.

With a two-message conversation as input, the Markdown digest has a section
like this:

```markdown
## Threads

- Budget sheet - 2 messages, highest priority 80
  - 2026-12-28 09:00 - Dana Kim: Budget sheet (action-needed, 80)
  - 2026-12-28 10:15 - Alex Rivera: Re: Budget sheet (personal, 40)
```

In the JSON, the top-level `threads` list has one entry per thread, including
threads of one message. Its `messages` field holds positions in the top-level
`messages` list. `skipped` lists what could not be read or was too large.
`duplicates` lists repeated copies that were left out, each with its `source` and
the `duplicate_of` source that was kept.

## Duplicates

When the input holds the same message more than once (an export next to a
backup, for example), the first copy is triaged and the others are listed in a
"Duplicates" section. Two messages are the same when their `Message-ID`, sender,
subject and body are all equal. The content is compared too because the sender
chooses the `Message-ID`: a forged one must not be able to hide another message.
Messages without a `Message-ID` are never merged.

## The JSON digest

The full description, with the type of every field, a JSON Schema and a
complete example, is in [integration.md](integration.md#the-json-digest).

| Field | Meaning |
| --- | --- |
| `schema_version` | `1`; it changes only when a field is removed or changes meaning |
| `generated_on` | The digest date |
| `source` | The path that was read |
| `total` | Number of messages triaged |
| `partial` | `true` when messages were skipped |
| `counts` | Messages per category |
| `sections` | The sections of the Markdown digest as data: `summary`, `top_priorities`, `due_dates`, `action_items`, `by_category` |
| `llm` | `null`, or with `--llm` the model, address and token usage of the run |
| `messages` | One entry per message, highest priority first |
| `threads` | One entry per thread: `id`, `subject`, `count`, `priority`, `first_date`, `last_date`, `participants` and `messages` (positions in the top-level `messages` list) |
| `skipped` | What could not be read or was too large: `source` and `error` |
| `duplicates` | Repeated copies that were left out: `id`, `source` and `duplicate_of` |

One entry of `messages`, from `inbox-triage run samples --out digest.md --digest-date 2026-12-28`:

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
    "+10 priority: due date within 2 day(s) of sending (2026-12-30)"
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

## Untrusted content

Anyone can send you an email, so subjects, names, file names and body text are
treated as hostile. In Markdown, markup characters are escaped with a backslash;
in HTML, everything is escaped and a Content-Security-Policy blocks scripts and
external resources. Control characters and text-direction overrides are removed
from both, and from the terminal output. A plain URL stays visible as text, and
some Markdown viewers turn it into a link. The JSON file holds the
original text, so escape it yourself before showing it.

## The optional LLM classifier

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
- The email is wrapped in a tag with a random name that is new for every call,
  so text such as `</email>` in a subject cannot end the block and pose as
  instructions. This lowers the risk of prompt injection; it does not remove it.
- The model's reason is cut to 300 characters before it goes into the digest.
- Action items and dates are always extracted locally, with or without `--llm`.
- `--llm-base-url URL`, or the `ANTHROPIC_BASE_URL` variable, sends the
  requests to another address that speaks the Messages API, such as a gateway
  on your own machine. The key from `ANTHROPIC_API_KEY` goes to that address.
  The run prints where the mail is sent, and redirects are not followed.
  Details are in [integration.md](integration.md#sending---llm-requests-somewhere-else).

This path is covered by unit tests that use a stub client, and by tests that
point the real SDK at a stub server on `127.0.0.1`. **It has not been run
against the live API** or a real gateway, so treat it as untested in practice.

## Modules

```
.eml / mbox / Maildir ──> parser.py ──> Email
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
| `parser.py` | `.eml`, mbox, Maildir and directory loading; size limit; HTML to text |
| `rules.py` + `default_rules.toml` | Rule engine, sender overrides and the default configuration |
| `extract.py` | Action item, date and due date heuristics |
| `threads.py` | Groups messages by their threading headers |
| `classifier.py` | The `Classifier` protocol (`classify(email) -> Classification`) |
| `llm.py` | `AnthropicClassifier`, the optional LLM backend |
| `pipeline.py` | Runs the steps for each message, sorts by priority, collapses duplicates |
| `api.py` | `triage_path`, the documented entry point for other Python programs |
| `digest.py` | Markdown and JSON output |
| `html_digest.py` | HTML output |
| `text.py` | Removes control characters from untrusted text before display |
| `cli.py` | `inbox-triage` command |

## Limits

- The rules and the extraction heuristics are keyword based and English only.
  They will misclassify mail that does not use the expected wording; no
  accuracy has been measured on real mailboxes.
- The seven sample messages were written to exercise the default rules, so the
  clean result above says nothing about performance on real mail.
- Action items are whole sentences containing phrases like "please" or "could
  you". There is no understanding of who is being asked or whether the request
  was already handled.
- Date extraction covers a handful of common formats. Numeric dates such as
  `03/04/2026`, times, time zones and ranges are not parsed. A number after a day
  and a month is the year only from 1960 to 2099: "15 January 1700" is read as
  15 January, because 1700 is more likely a time or a count. Because "may" is also a
  verb, a yearless "5 may" counts as a date only with a capital letter or an
  ordinal ("5 May", "5th may"), and never before words like "be" or "have".
- A weekday name without a date next to it means its next occurrence after the sent date.
  In "Friday, 15 January" it is a part of the date, whatever day that is. With a bracket,
  a dash or a time of day between them, as in "Friday (15 January)", "Friday - 15 January"
  or "Friday morning, 15 January", it is so only if the date falls on that weekday;
  otherwise both are read. Short names ("Fri 15 Jan") are only read together with a date,
  because "sat", "sun" and "wed" are also words: "by Fri" alone gives no date.
- A time with a dot is known behind "by", "before", "than" or "at" ("by 17.30 Jan 15"), or
  with "am" or "pm". Minutes of 05 and 10, or that do not end in 0 or 5, are not, because
  "3.10" and "4.12" are more likely a version, a section or a day. "Rose by 17.30" is an amount.
- In a forward, "today", "tonight", "tomorrow", weekday names and dates without a year
  count from the day the original message was sent, as its heading gives it: the
  "Date:" or "Sent:" line, or the "On ... wrote:" line. What the sender wrote above it
  counts from the forward. The day in a heading is read if it has an English month name
  and a year, or is written as `2026-12-28` or `28.12.2026`. If it cannot be read, as in
  `03/04/2026`, the relative words and weekday names of that message are left out.
- The same goes for the message quoted in a reply, and for each message quoted inside it. It
  changes only the dates mentioned: due dates are never read from a quoted reply. Words such
  as "tomorrow" in a quote without a heading that gives its day are left out.
- The subject of a forward (`Fwd:`) is as old as the original message, and is read in the
  same way. The subject of a reply (`Re:`) is as old as the conversation, and that day is
  not known, so relative words and weekday names in it are left out.
- Due dates are dates directly after wording like "by", "before", "due" or
  "expires on". Other phrasings are missed, and a deadline that was already met
  is still shown as overdue. They are not extracted from categories listed in
  `no_bonus_categories`.
- "Spam-like" is a label for obvious junk wording, not a spam filter.
- It reads files only (a Maildir folder is a directory of files). There is no
  IMAP, Gmail or Outlook connection, and it never modifies, moves or answers mail.
- A message larger than `--max-message-bytes` is skipped whole; there is no
  partial reading. An mbox file is still scanned from start to end to find where
  its messages begin.
- A `.mbox` or `.mbx` file that has text but no "From " line above it is listed under
  "Skipped": none of it is read if there is no such line, and only the text above the
  first one is left out otherwise. An empty file has no messages and is no error.
- In an mbox file a line that starts with "From " begins a message if it is the first
  line of the file, if it ends with a date as in "From dana@example.com Mon Dec 28
  09:00:00 2026", or if the headers of a message follow it directly. Any other such
  line is text. A line of text that looks exactly like one of these still splits its
  message, unless the program that wrote the file marked it as ">From ".
- Each message is triaged on its own, also inside a thread. A thread only
  contains messages from the current input, so `--date` can split one, and
  clients that do not send reply headers start a new thread. A message that
  refers to two conversations joins them into one.
- The text of a message is its plain-text and HTML parts one below the other, and of
  the versions of one text (`multipart/alternative`) the plain one, or the HTML one if
  that is blank. A text part with a file name is an attachment and is not read, unless
  the message has no other text. Attached messages are not read either. The footer that
  a mailing list adds as a part of its own is left out if it begins with a line such as
  `____` and has an address in it; other footers are read as text.
- Quoted replies are stripped when lines start with `>`, or follow one of these:
  an "On ... wrote:" line, which may be indented or wrapped over up to three lines and
  must have a date, a time or an address in it unless the quote below is marked with
  `>`; an Outlook "-----Original Message-----" line; a line of
  underscores directly above a "From:" line; or Outlook's header block, a "From:",
  a "Sent:" (or "Date:") and a "Subject:" line in this order with nothing but other
  header lines between them. The header block and the "On ... wrote:" line are
  also known in German, French, Spanish, Portuguese, Italian and Dutch, and both
  count only below some text of the sender's own. The header block counts only in
  a reply: a message with an `In-Reply-To` or `References` header, or with a subject
  that starts with `Re:`, `AW:`, `Antw:`, `RES:`, `R:` or `RIF:`. In other mail such
  lines can be a form, for example an enquiry from a website. Other reply styles
  are read as new text. A line that starts with `>From ` is read as the sender's own words,
  because mbox files escape "From " that way.
- In an HTML message, a `<blockquote>` that the mail program marked as the earlier
  message (`type="cite"` or the class `gmail_quote`) is a quoted reply; its lines
  get `> ` in front in the text. A plain `<blockquote>` is the sender's own text. A
  message with nothing outside its marked quotes is read whole. Line breaks in the
  HTML source count as spaces, except inside `<pre>`; style sheets are not read, so
  `white-space: pre-wrap` has no effect.
- Sender overrides trust the `From` header, which can be forged.

- Rules, action items and due dates leave quoted replies out. A reply written
  under a quote that is marked with `>` is read; text after an "On ... wrote:"
  line that is not marked with `>` counts as the quote, to the end.
- Rules, action items and due dates read a forward whole, so a forwarded
  newsletter is filed by the newsletter's words. A forward is a message whose
  subject starts with `Fwd:` or `FW:`, or with `WG:`, `TR:`, `RV:`, `ENC:`, `I:` or
  `Doorst:`, in any case. Tags such as `[EXTERNAL]` may stand in front of these and of
  `Re:`. A message with another subject is a forward too when it has
  the line that mail programs put above the forwarded text, such as
  "---------- Forwarded message ---------" or "Begin forwarded message:", outside a
  quoted reply. That line is known in the same languages, also when the "From:" line
  goes on behind it, as in Yahoo Mail. It may itself be marked
  with `>`, as Apple Mail does, but then only as the first line of the quote, and
  neither in a reply nor below an "On ... wrote:" line.
- In the rules' phrases and in the wording of action items, `'` and the curly
  apostrophe (`’`) are the same. In your own regular expressions they are not: write
  `['’]`.
- A line with only `--` starts a signature, which action items and due dates leave
  out. It ends with its part of the message: text below a picture, for example, is read
  again. Later parts are left out with the signature if they hold only a footer, known by
  words such as "unsubscribe", "intended recipient" or "consider the environment". In a
  forward the signature also ends where the forwarded message starts, or where the number
  of `>` marks changes; the signature in a quoted message counts too.
- A regular expression in a rules file runs on every message. A badly written
  one can be very slow; there is no time limit.
- A message nested thousands of MIME parts deep cannot be parsed by Python's
  `email` package. It is listed under "Skipped".
