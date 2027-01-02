# Changelog

## 0.4.7 - 2027-01-02

Four misreadings of dates and signatures are corrected, all marked **changes behaviour**.
The score on the evaluation set is unchanged (94 of 108), and no message in it or in the
samples gets another result.

### Fixed

- **Changes behaviour.** "By Friday (15 January 2027)", written on 6 January, was due on the
  8th, which could also raise the priority. So were "Friday - 15 January" and "Friday
  morning, 15 January". If the date falls on that weekday, it is the due date now and the
  weekday no longer counts as a day of its own. If it does not, both are read as before.
- **Changes behaviour.** "Due by Fri 15 Jan" and "due by 17.30 Jan 15" gave no due date, and
  the second one was listed as 30 January. Short weekday names are now read together with a
  date, never alone, and a time may be written with a dot after "by", "before", "than" or
  "at".
- **Changes behaviour.** When the first text part of a message ended with a signature, the
  parts below it, such as the text under a picture, gave no action items and no due dates. A
  signature now ends with its part. Footers in later parts are still left out with it.
- **Changes behaviour.** "Tomorrow" in the message quoted in a reply counted from the day of
  the reply. It now counts from the day in the heading of the quote, as it does in forwards
  since 0.4.5, also when quotes are nested. Without such a day it is left out of the dates
  mentioned. Due dates, priority and category do not change through this.

### Added

- `Email` has `part_lines`, the lines of `body` where its second and later parts start.
  `clean_body`, `extract_action_items` and `dated_texts` take it as an argument.

## 0.4.6 - 2027-01-02

Mail that could be missed without a word is now read or reported. The fixes marked
**changes behaviour** can change a digest or the exit code. The score on the evaluation
set is unchanged (94 of 108), and no message in it or in the samples gets another result.

### Fixed

- **Changes behaviour.** An mbox file that starts with a byte order mark, as some editors
  write it, lost its first message, or was not found if it had no file extension. It is
  read whole now.
- **Changes behaviour.** A `.mbox` or `.mbx` file without a "From " line above its text,
  such as a single message saved under that name, was passed over in silence. So was text
  above the first "From " line. Both are now listed under "Skipped" with a warning, and
  the exit code is 3, or 1 if no message is left. An empty file is still no error.
- **Changes behaviour.** In a forward from Yahoo Mail the heading goes on in one line
  ("----- Forwarded message ----- From: ... Sent: ..."). It did not end a signature above
  it, so the action items and due dates of the forwarded message were missed. It is also
  known as a forward now when the subject was edited, and an action item below it no
  longer begins with the heading.
- An input folder that may not be read ended the run with a Python traceback. It is now a
  warning and "no messages found", exit code 1.
- **Changes behaviour.** When only `cur` or only `new` of a Maildir folder could not be
  read, the messages in the other one were left out as well. They are read now, and the
  folder that could not be read is listed under "Skipped". From Python 3.14 on, a folder
  whose files may be listed but not opened was passed over in silence.

## 0.4.5 - 2027-01-02

Three misreadings of mail are corrected and one guard against overwriting files is
completed, all marked **changes behaviour**. The score on the evaluation set is unchanged
(94 of 108). In one of its messages, a reply with the subject "Re: Re: deploy tonight",
"tonight" is no longer listed under the dates; the samples get the same results.

### Fixed

- **Changes behaviour.** A line of text that starts with "From ", such as "From what I can
  see the contract is fine", split its message in two when the program that wrote the mbox
  file had not marked the line as ">From ". The second half had no sender, subject or date.
  Such a line now starts a message only if it is the first line of the file, if it ends
  with a date as separators do, or if the headers of a message follow it directly.
- **Changes behaviour.** "Tomorrow" or "Friday" in a forwarded message counted from the day
  it was forwarded. "By tomorrow", written on 7 December and forwarded on 28 December, was
  due on the 29th and could raise the priority. Such words, and dates without a year, now
  count from the day in the heading of the original message. If that day cannot be read,
  as in "03/04/2026", "tomorrow" and weekday names are left out. What you write above the
  forwarded message counts from your own mail, as before.
- **Changes behaviour.** The same goes for old subjects. "Fwd: Report due Friday" counts
  from the original message. In "Re: Report due Friday" the Friday is left out, because the
  subject is as old as the conversation: every answer moved the due date on.
- **Changes behaviour.** A time next to a month was read as the day: "by 17:30 Dec 28" was
  due on 30 December. It is the 28th now.
- **Changes behaviour.** A digest could replace a mailbox without a file extension, such as
  `Inbox`, a message in a Maildir folder, or the `--rules` file. The run now stops with an
  error and exit code 2, and nothing is written.

### Added

- `extract_dates` and `extract_due_dates` take `relative=False`, to skip words such as
  "tomorrow" and weekday names.

## 0.4.4 - 2027-01-02

Three misreadings of ordinary mail are corrected, all marked **changes behaviour**. The
score on the evaluation set is unchanged (94 of 108), and no message in it or in the
samples gets another result.

### Fixed

- **Changes behaviour.** Only one text part of a message was read, and it could be the
  wrong one. In a mail from Apple Mail with a picture in the middle, the text below the
  picture was ignored. Of an HTML mail from a mailing list only the list's footer was
  read, and of one with a `log.txt` only the log, so an urgent message was filed as
  `personal`. All text parts are read now, one below the other. A text with a file name
  is listed as an attachment, and the footer of a mailing list is left out. The `body`
  of such a message in the library, and the text sent with `--llm`, change with it.
- **Changes behaviour.** The quote in a reply was read as the sender's own words when the
  "On ... wrote:" line above it was indented, as Yahoo Mail does, or wrapped over two or
  three lines, and the quote had no `>` marks. "Works again, thanks." was then filed as
  `urgent`. The same holds for these lines in German, French, Spanish, Portuguese,
  Italian and Dutch. On the other hand, a line without a date, a time or an address, such
  as "On page 4 the author wrote:", no longer hides the text below it.
- **Changes behaviour.** The curly apostrophe that phones and word processors write was
  not understood: "Don’t forget to sign" was not an action item, and "You don’t need to do
  anything" was one. Phrases in a rules file now match both kinds as well. Your own
  regular expressions keep their meaning.

## 0.4.3 - 2027-01-02

Four misreadings of ordinary mail are corrected, all marked **changes behaviour**. The
score on the evaluation set is unchanged (94 of 108), and no message in it or in the
samples gets another result.

### Fixed

- **Changes behaviour.** A forward behind a tag, such as `[EXTERNAL] FW: Server down`,
  was taken for a reply when it had a `References` header, and the forwarded message
  was ignored. An urgent one was filed as `personal`. Tags in square brackets may now
  stand in front of `Fwd:` and the like, as they already could in front of `Re:`.
- **Changes behaviour.** Subject and body were read as one wrapped text, a mistake new
  in 0.4.2 for the built-in rules. "Urgent: stop payment of the invoice" above "No goods
  came" was read as "invoice no" and filed as `invoice`, not `urgent`. In the same way
  "Project deadline" above "Tomorrow I am away" made tomorrow a due date. A match can
  no longer run from the subject into the body, in `text_contains`, `text_regex`, due
  dates and dates. In your own `text_regex`, `^` is still the start of the subject and
  `$` the end of the body. Only a pattern that was meant to span both stops matching:
  write two conditions, `subject_regex` and `body_contains`, instead.
- **Changes behaviour.** A forward with an edited subject was ignored when the mail
  program marks the forwarded message with `>` or as an HTML quote, "Begin forwarded
  message:" included, as Apple Mail does. It is read whole now. A reply that quotes a
  forward is still a reply.
- **Changes behaviour.** The signature of a message quoted in a forward (`> --`) was
  read as text, so "Please think before you print" became an action item.
- An HTML message with thousands of quotes inside each other took very long to read:
  40,000 took 7 seconds. The time now grows evenly with the size of the message.

## 0.4.2 - 2027-01-01

Six misreadings of ordinary mail are corrected. All of them are marked **changes
behaviour**. The score on the evaluation set is unchanged (94 of 108), and no message
in it or in the samples gets another result.

### Fixed

- **Changes behaviour.** A rule missed its phrase when the mail wrapped the line in
  the middle of it. "As soon as / possible" was filed as `personal`, not `urgent`, and
  a wrapped "bank account / details" was not `spam-like`. A space in a phrase now also
  matches one line break, but not a blank line. The built-in regular expressions do
  the same. Patterns in your own rules file keep their meaning: to match a wrapped
  line, write `\s` between two words instead of a space. If you started from a copy
  of the default rules, take over the two changed `text_regex` lines.
- **Changes behaviour.** Line breaks in the source of an HTML message were read as
  line breaks in the text. An Outlook reply whose source wrapped inside the "Sent:" line
  was filed by the message it quoted again, and a table row could fall apart. They now
  count as spaces, as in a browser, except inside `<pre>`. Lists, tables, sections and
  other blocks start a new line.
- **Changes behaviour.** A forward with the sender's signature (`--`) above the
  forwarded message lost the action items and due dates of that message. The signature
  now ends where the forwarded message starts.
- **Changes behaviour.** A number after a day and a month was always read as the year.
  "By 15 January 1700 CET" was overdue by more than 300 years. Only 1960 to 2099 is a
  year now; any other number leaves a date without a year, such as "15 January".
- **Changes behaviour.** An enquiry from a website with "From:", "Date:" and "Subject:"
  lines was taken for a quoted message and ignored, a mistake new in 0.4.1. Such a block
  now starts a quote only in a reply.
- **Changes behaviour.** A forward whose subject was edited was taken for a reply, and
  the forwarded text was ignored. The line "---------- Forwarded message ---------" and
  its usual variants now mark a forward, unless they stand in a quoted reply.

### Changed

- The release workflow no longer fails when the release was already published by hand.
  It leaves that release as it is and adds only the files it lacks.

## 0.4.1 - 2027-01-01

Two changes to what the tool does for the same input are marked **changes
behaviour**. The score on the evaluation set is unchanged.

### Fixed

- **A reply is no longer filed by the message it quotes** in three common styles
  (**changes behaviour**). A "thanks" above an urgent message was filed as
  `urgent`, with the quoted requests as its action items. Now recognised:
  - Outlook's header block ("From:", "Sent:", "To:", "Subject:") without a line of
    underscores above it, as Outlook writes it in HTML mail;
  - a `<blockquote>` that the mail program marked as the earlier message, when no
    "On ... wrote:" line stands above it;
  - both the header block and the "On ... wrote:" line in German, French, Spanish,
    Portuguese, Italian and Dutch.
- **Action items and due dates of a forward include the forwarded message** in
  every style, as the rules already did (**changes behaviour**). They used to leave
  it out below "-----Original Message-----" and in lines marked with `>`.
- `WG:` was already known as a forward; so are `TR:`, `RV:`, `ENC:`, `I:` and
  `Doorst:` now.
- Text right before an HTML `<blockquote>` no longer runs into the quoted text.

## 0.4.0 - 2026-12-29

The tool can now be run by other programs: JSON on standard output with a
stated shape, documented exit codes and a Python entry point. `--llm` requests
can be sent to another address. A review of 0.3.0 and of the fifteen misfiled
messages of the evaluation set found three bugs. Changes to what the tool does
for the same input are marked **changes behaviour**.

### Added

- `--json -` writes the JSON digest to standard output and nothing else there:
  the summary, warnings and errors go to standard error, the text is ASCII
  only, and no file is written unless `--out` or `--html` is given.
- The JSON digest has a `schema_version` (1), a `partial` flag, a `sections`
  object (summary, top priorities, due dates, action items and messages by
  category, as positions in `messages`) and an `llm` entry (`null` without
  `--llm`). The fields that were there in 0.3.0 are unchanged.
- `docs/integration.md` and `docs/digest.schema.json`: the command line, every
  field, the exit codes and a complete real example. Tests validate real output
  against the schema and fail when a field is written that is not documented.
- `from inbox_triage import triage_path`: returns the same digest as a
  dictionary, writes nothing and prints nothing.
- `--llm-base-url URL` and the `ANTHROPIC_BASE_URL` variable send `--llm`
  requests to another address that speaks the Anthropic Messages API, such as
  a local gateway. The run prints where mail content is sent, warns about plain
  `http` to another machine, and never prints a password from the address.
  Tested with the real `anthropic` SDK against a stub server on `127.0.0.1`
  only; never against the live API or a real gateway.
- A "Stability" section in the README.

### Changed

- **Changes behaviour.** Exit code 3, "partial result": a run that wrote a
  digest but skipped at least one message (unreadable, or over
  `--max-message-bytes`) now ends with 3. It ended with 0 before. The digest is
  written exactly as before. A script that treats every non-zero code as a
  failure must allow 3.
- **Changes behaviour.** With `--llm`, redirects from the API address are no
  longer followed, so mail content cannot be passed on to an address that was
  not configured. A message whose request is redirected is classified by the
  rules.
- The `anthropic` package joins the `dev` extra so the tests can point the real
  SDK at a local stub. There are still no runtime dependencies, and `--llm`
  still needs the `llm` extra.

### Fixed

- **Changes behaviour.** Rules read quoted earlier messages, so a short reply
  was filed by the words of the message it answered: a thank-you note became
  `action-needed` because of a "could you" in the quote. `body_contains`,
  `text_contains` and `text_regex` now leave quoted replies out, as action
  items and due dates already did. A forward (`Fwd:`, `FW:`) is still read
  whole. Categories and priorities of replies can change.
- **Changes behaviour.** "You do not need to do anything." and "No need to
  reply!" were listed as action items and could earn the action-item bonus. A
  negated "need" is no longer a request.
- **Changes behaviour.** A reply written under the quote (bottom-posting) lost
  all of its own text for action items and due dates, because everything after
  an "On ... wrote:" line was dropped. When the quote is marked with `>`, the
  text below it is now read.

### Measured

- The evaluation set scores 94 of 108 (87.0%), up from 93. The one message
  gained is the quoted-reply fix above. **The number is not independent of the
  set**: the fix was found by reading its misfiled messages. The other fourteen
  misses are judgement calls or limits of keyword rules and were left alone; no
  keyword, weight or tie-break was changed. `docs/evaluation.md` says which is
  which.

## 0.3.0 - 2026-12-29

A review of 0.2.0, a measured score, property-based tests, documentation and a
release workflow. Two fixes change what the tool accepts; they are marked
**changes behaviour**.

### Fixed

- **Changes behaviour.** A misspelt table or key in a rules file (`[setings]`,
  `wieght = 9`) was ignored without a word, so the rule did less than its author
  thought. It is now an error that names the key and lists the allowed ones. A
  rules file that carries extra keys of your own will be refused until they are
  removed.
- **Changes behaviour.** `--until 20261228` (a date without dashes) meant
  midnight at the start of that day, while `--until 2026-12-28` meant the whole
  day. Every form of a plain date now means the whole day, for `--since` too.
- The README example could not be reproduced as written: its digest said "due
  today" because it was captured on 28 December, and the digest date is the day
  you run the tool. The example now passes `--digest-date`.

### Added

- `--digest-date YYYY-MM-DD`: the day due dates are compared with, without
  filtering any message (`--date` does both). Useful for archives and for
  repeatable output.
- `evalset/`: 108 synthetic labelled messages, 18 for each category, with a
  build script and `python evalset/score.py`. The default rules put 93 of them
  (86.1%) in the labelled category, before and after this version: no rule was
  changed to fit the set. Precision and recall per category and the confusion
  table are in the README and in `docs/evaluation.md`.
- Property-based tests with `hypothesis` for the parser, date extraction,
  priorities, rules files and the HTML digest. They found no bug.
- `docs/tutorial.md`, `docs/reference.md`, `docs/troubleshooting.md`,
  `docs/evaluation.md`, `SECURITY.md` and `CONTRIBUTING.md`. The examples in
  them are run by the tests, and a test fails when a command-line option, rule
  condition or setting is missing from the reference.
- A release workflow: pushing a tag `vX.Y.Z` that matches the version builds the
  wheel and the source archive and attaches them to a GitHub Release.

### Changed

- The README is shorter; the detail moved to `docs/reference.md`.
- The Limitations now say that rules read quoted replies and forwarded text.
- CI: the coverage floor applies on Linux only, the type check installs the
  `llm` extra, and the checkout and Python actions are at their current major
  versions.
- `hypothesis` joins the `dev` extra. There are still no runtime dependencies.

### Known limits found in the review, not changed

- A message nested thousands of MIME parts deep cannot be parsed by Python's
  `email` package. It is skipped and listed, like any unreadable message; a
  test now pins that.

## 0.2.0 - 2026-12-29

Some of the fixes below change priorities and digests for the same input. They
are marked **changes output**.

### Fixed

- **Changes output.** Priority was limited to 0..100 three times, so a negative
  sender override was taken off 100 instead of off the real total. It is now
  limited once, at the end: 95 + 25 - 20 gives 100, as the README formula says.
- **Changes output.** The deadline bonus counted any date in the message,
  including "today" in "thanks for your help today" and dates inside quoted
  replies. It now needs a due date ("by Friday", "due 5 January") in the subject
  or in the unquoted body. The reason reads "due date within ..." instead of
  "date within ...".
- **Changes output.** A `From` without an `@` (`From: boss.example`) matched
  domain sender overrides and the `from_domain` condition. It no longer does.
- **Changes output.** "5 may" in "the top 5 may be wrong" was read as 5 May. A
  yearless lower-case "may" now needs an ordinal ("5th may"), and "5 May be ..."
  is not a date.
- **Changes output.** The same message loaded twice was counted twice. Copies
  with the same `Message-ID`, sender, subject and body are collapsed and listed
  under "Duplicates" (`duplicates` in JSON).
- On Windows, an mbox or Maildir message stored with CRLF line endings could lose
  its headers.
- A blank plain-text part hid the HTML version of the message; the HTML part is
  now used.
- Lines that mbox files escape as `>From ...` were dropped as quoted text. The
  escaping is undone when an mbox is read, and such a line in any body is read
  as the sender's own words.
- Text under Outlook's "-----Original Message-----" line, or under a line of
  underscores followed by "From:", was treated as new text. It is now quoted.

### Security

- `--llm`: an email containing `</email>` could close the block that marks it as
  untrusted data. Each call now uses a tag with a random name, and the model's
  reason is cut to 300 characters.
- `--max-message-bytes N` (default 25 MiB; `0` for no limit): a larger message is
  listed under "Skipped" instead of being read into memory. Library callers get
  the same default from `load_path`, `load_eml` and `load_mbox`, which raise
  `MessageTooLargeError` when no `on_error` handler is given.

### Added

- Maildir folders (`cur` and `new`; read-only) and mbox files without an
  extension are found when a directory is scanned. A Maildir folder can also be
  given as the path.
- `--since` and `--until`, with `--tz` (`UTC` by default, `local`, or an offset)
  for values that carry no offset.
- `header_contains` rule condition, for example
  `header_contains = { Importance = "high" }`.
- `Classification.raw_priority`: the score before it is limited to 0..100.
- A `py.typed` marker, project URLs and Python version classifiers.

### Changed

- Symbolic links to directories are not followed when a directory is scanned.
- `/digest.html` is ignored by git, like the other generated digests.
- The version is defined once, in `inbox_triage/__init__.py`.
- CI also runs on Windows, and runs ruff, mypy, a coverage floor and a package
  build. Pushes are tested on `main` only; other branches through pull requests.

## 0.1.0 - 2026-12-28

The first version, and the review round that followed on the same day.

### Added

- The `inbox-triage run` command: reads `.eml` files, directories and mbox
  archives; classifies each message with TOML rules; scores priority from 0 to
  100; extracts action items and dates; writes Markdown and JSON digests.
- An optional classifier that calls the Anthropic Messages API (`--llm`), with
  the rule engine as fallback.
- Seven synthetic sample messages, an offline test suite and a GitHub Actions
  workflow.
- Threads: messages are grouped by `Message-ID`, `In-Reply-To` and `References`.
  JSON gains `threads` and, per message, `thread_id`; Markdown gains a "Threads" section.
- `[[sender_overrides]]` in the rules file: a priority adjustment and/or a fixed
  category by exact address or domain, explained in the reasons.
- `--html PATH`: a self-contained HTML digest without scripts or remote resources.
- Due dates (overdue, due today, upcoming) relative to the digest date: a "Due dates"
  section in Markdown and a `due` list per message in JSON.
- A file or message that cannot be read is skipped with a warning and listed in the
  digest (`skipped` in JSON) instead of stopping the run.
- Dates in ISO timestamps (`2026-12-30T10:00`) are recognised.

### Changed

- Exit code 2 when two outputs would be the same file (such as `--out x.json`), or
  when an output would overwrite a mail file.
- Rules files with wrongly typed settings or empty search terms are rejected. They
  were accepted before, with surprising results.
- When `From` lists several addresses, the first is the sender; it used to be empty.

### Fixed

- `From: a@x.example <b@y.example>` was read as `a@x.example` on some Python versions.
- Crashes on malformed address, date and `Message-ID` headers, on unusable charsets, on
  dates at the end of the calendar, and on a non-finite priority from the LLM.
- Email content could inject links, HTML, table cells and headings into the Markdown
  digest, and escape sequences into the terminal.
- Attachments were missed when nested, or when the message itself is the attachment;
  inline text parts were listed as attachments.
- HTML mail without `</head>` lost its body, and table cells ran together.
- UTF-8 bodies without a declared charset, and files starting with a byte order mark.
- "Tuesday, 5 January" also produced the next Tuesday; "30 Dec" read in early January
  resolved to the following December; "Feb 29" was missed before a leap year.
- The order of messages without a time zone depended on the computer's time zone.
- Tracebacks for unreadable or non-UTF-8 rules files, unwritable output paths, and
  terminals that cannot print a subject.
