# Changelog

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
