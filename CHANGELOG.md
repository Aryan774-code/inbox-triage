# Changelog

## Unreleased

### Added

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
