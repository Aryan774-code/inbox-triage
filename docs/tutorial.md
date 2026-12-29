# Tutorial: five minutes with the bundled samples

This walk-through uses only files that come with the repository. Every output
shown was captured from the tool, and a test runs these commands and compares
the result, so what you see here is what you get.

You need Python 3.11 or newer and a clone of the repository:

```bash
git clone https://github.com/Aryan774-code/inbox-triage.git
cd inbox-triage
python -m venv .venv
.venv\Scripts\activate          # Windows; on Linux/macOS: source .venv/bin/activate
pip install -e .
```

Run every command below from the `inbox-triage` folder.

## 1. Triage a folder

[`samples/`](../samples) holds seven invented messages. Triage them:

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

Each line is a priority from 0 to 100, a category and a subject. Two files were
written: `digest.md` to read and `digest.json` for programs.

`--digest-date 2026-12-28` is there only to make this tutorial repeatable. The
digest says "due today" or "overdue" relative to the digest date, which is
today unless you set it. The samples were sent around 28 December 2026.

## 2. Read one message's entry

Triage a single file to get a short digest:

```text
$ inbox-triage run samples/03-invoice.eml --out invoice.md --no-json --digest-date 2026-12-28
Triaged 1 message(s) from samples/03-invoice.eml
   55  invoice        Invoice INV-2041 from Brightleaf Office Supplies
Wrote invoice.md
```

The end of `invoice.md`:

```markdown
#### Invoice INV-2041 from Brightleaf Office Supplies

- From: Brightleaf Accounts <billing@brightleaf-supplies.example.com>
- Sent: 2026-12-28T06:05:00+00:00
- Priority: 55 (classified by rules)
- Why: invoice-subject (+3 invoice); invoice-amount (+2 invoice); invoice-attachment (+2 invoice); +5 priority: 1 action item(s)
- Due: 2027-01-15 (due in 18 day(s))
- Dates mentioned: 2027-01-15 ("15 January 2027")
- Attachments: invoice-INV-2041.pdf
- Action items:
  - Please pay by the due date to avoid a late fee.
```

The "Why" line is the whole explanation. Three rules voted for `invoice`, which
gives the category. The priority is 30 (base) + 20 (invoice) + 5 (one action
item) = 55. The due date was found because the message says "Due date: 15
January 2027".

## 3. Narrow it to a time window

```text
$ inbox-triage run samples --out today.md --since 2026-12-28 --digest-date 2026-12-28
Triaged 4 message(s) from samples
  100  urgent         URGENT: checkout API returning 500s in production
   70  action-needed  Action required: renew your VPN certificate
   55  invoice        Invoice INV-2041 from Brightleaf Office Supplies
   40  personal       Dinner on Saturday?
Wrote today.md and today.json
```

Three messages were sent before 28 December (UTC) and are left out. `--until`
closes the window at the other end, and `--tz` sets the zone both are read in.

## 4. Change the rules

The rules are a TOML file. Copy the built-in one:

```bash
cp src/inbox_triage/default_rules.toml my-rules.toml      # Windows: copy
```

Add this at the end of `my-rules.toml`, so that mail from one person always
rises:

```toml
[[sender_overrides]]
name = "family"
addresses = ["maya.okafor@example.com"]
priority = 30
```

Run again with your file:

```text
$ inbox-triage run samples --out digest.md --rules my-rules.toml --digest-date 2026-12-28
Triaged 7 message(s) from samples
  100  urgent         URGENT: checkout API returning 500s in production
   70  action-needed  Action required: renew your VPN certificate
   70  personal       Dinner on Saturday?
   65  action-needed  Review needed: Q1 automation roadmap draft
   55  invoice        Invoice INV-2041 from Brightleaf Office Supplies
   15  newsletter     Automation Weekly #212: scheduling agents, flaky cron jobs, and more
    0  spam-like      CONGRATULATIONS!!! YOU HAVE WON $2,500,000
Wrote digest.md and digest.json
```

"Dinner on Saturday?" went from 40 to 70, and the digest says why: `sender
override 'family' (address maya.okafor@example.com): +30 priority`.

A typing mistake in the file is reported, not ignored. With `priorty = 30` in
that table:

```text
$ inbox-triage run samples --rules typo-rules.toml
inbox-triage: error: invalid rules file: sender override 'family': unknown key 'priorty' (allowed: addresses, category, domains, name, priority)
```

## 5. Write an HTML page

```text
$ inbox-triage run samples --out digest.md --html digest.html --digest-date 2026-12-28 --quiet
```

`--quiet` prints nothing on success. `digest.html` is one file with no scripts
and no links to the network; open it in a browser.

## 6. See how good the rules are

The repository has 108 labelled messages in [`evalset/`](../evalset). Score the
default rules against them:

```text
$ python evalset/score.py
Messages: 108. Correct category: 94 (87.0%).

| Category | Labelled | Predicted | Correct | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| urgent | 18 | 21 | 17 | 0.81 | 0.94 | 0.87 |
...
```

These messages are synthetic and were written alongside the tool, so read the
numbers as a description of the rules, not a promise about your mailbox.
[evaluation.md](evaluation.md) explains what goes wrong and why.

## Where next

- Point the tool at your own export: an `.mbox` file, a Maildir folder or a
  folder of `.eml` files. It only reads.
- [reference.md](reference.md) lists every option, rule condition and setting.
- [troubleshooting.md](troubleshooting.md) covers the errors you may meet.
