# Measured quality

How often do the default rules put a message in the category a person would
choose? This page gives the numbers and says what they are worth.

## The data

[`evalset/`](../evalset) holds 108 labelled messages, 18 for each of the six
categories.

**The data is synthetic and was written alongside the tool.** Every person and
company is invented and every address uses a reserved `example.com`, `.org` or
`.net` domain. The same people who wrote the rules wrote the messages, so the
set shares their idea of what mail looks like. The numbers below show how the
rules behave on these 108 messages. They are not a measurement on a real
mailbox and will be lower on one.

The label of each message was written down before the tool was run on it, and
is what a person reading the message would call it. About half the messages are
hard cases, marked with a tag in [`evalset/labels.csv`](../evalset/labels.csv):

| Tag | What it covers |
| --- | --- |
| `forwarded` | A note on top of a forwarded message (Gmail, Outlook and Apple Mail styles, and one forwarded as an attachment) |
| `html-only` | No plain-text part, or a blank one |
| `non-ascii` | Non-ASCII names and subjects (RFC 2047 words in UTF-8 and Latin-1, and raw 8-bit bytes), Latin-1 and quoted-printable bodies |
| `looks-urgent` | Marketing and junk that shout "urgent", and a personal note that says "nothing urgent" |
| `looks-like-spam` | Genuine invoices and personal mail with capitals and "!!!" |
| `looks-like-invoice` | Junk and marketing that talk about invoices |
| `looks-like-action` | Bulk mail and chat that use request wording |
| `list-headers` | A receipt sent with a `List-Unsubscribe` header |
| `no-keyword-subject` | The subject gives the category away to a person but holds none of the rule words |
| `no-keyword` | Neither subject nor body holds a rule word |
| `reply-chain` | A reply with the earlier message quoted below |

## The result

Measured with version 0.3.0 and the default rules by `python evalset/score.py`:

Messages: 108. Correct category: 93 (86.1%).

| Category | Labelled | Predicted | Correct | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| urgent | 18 | 21 | 17 | 0.81 | 0.94 | 0.87 |
| action-needed | 18 | 20 | 17 | 0.85 | 0.94 | 0.90 |
| invoice | 18 | 17 | 17 | 1.00 | 0.94 | 0.97 |
| newsletter | 18 | 17 | 15 | 0.88 | 0.83 | 0.86 |
| spam-like | 18 | 16 | 14 | 0.88 | 0.78 | 0.82 |
| personal | 18 | 17 | 13 | 0.77 | 0.72 | 0.74 |

Confusion table (rows: the label; columns: what the tool said):

| Label | urgent | action-needed | invoice | newsletter | spam-like | personal |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| urgent | 17 | 0 | 0 | 0 | 0 | 1 |
| action-needed | 0 | 17 | 0 | 0 | 0 | 1 |
| invoice | 0 | 0 | 17 | 1 | 0 | 0 |
| newsletter | 2 | 0 | 0 | 15 | 1 | 0 |
| spam-like | 1 | 1 | 0 | 0 | 14 | 2 |
| personal | 1 | 2 | 0 | 1 | 1 | 13 |

Hard cases, by the tag in `labels.csv`:

| Tag | Correct | Messages |
| --- | ---: | ---: |
| forwarded | 6 | 7 |
| html-only | 11 | 11 |
| list-headers | 0 | 1 |
| looks-like-action | 2 | 3 |
| looks-like-invoice | 3 | 3 |
| looks-like-spam | 3 | 5 |
| looks-urgent | 1 | 6 |
| no-keyword | 1 | 6 |
| no-keyword-subject | 10 | 12 |
| non-ascii | 9 | 10 |
| reply-chain | 2 | 3 |

### Before and after

The set was first scored against version 0.2.0: 93 of 108 correct (86.1%). No
rule and no parser code was changed because of the set, so the number above is
the same. The fifteen misses were read one by one and none is a parsing fault:
all 108 messages are decoded to the subject, sender, body and attachment names
they were written with. Nothing was tuned to this set.

### What goes wrong

All fifteen misses are limits of keyword rules:

- **No rule word at all** (4 messages): "prod is down", an access review, an
  advert for pills and a "mailbox full" phishing mail fall through to
  `personal`.
- **A rule word used in another sense** (5): "nothing urgent" in a friend's
  note, "would you believe it?", "Congratulations!!!" from a friend, a privacy
  policy notice called "Critical update", and a newsletter about outages.
- **Phishing and sales mail that copy genuine wording** (2): "URGENT!!! ACCOUNT
  SUSPENDED" is filed as `urgent`, and a sales pitch that opens with "Would you
  like" as `action-needed`. `spam-like` is a label for obvious junk wording,
  not a spam filter.
- **Quoted and forwarded text counts** (2): a thank-you note is filed as
  `action-needed` because of a request in the quoted reply below it, and a
  newsletter forwarded by a friend is filed as `newsletter`. Rules read the
  whole body. Only action items and due dates leave quoted text out.
- **Header against content** (2): a payment receipt sent with a
  `List-Unsubscribe` header is filed as `newsletter`, and a marketing mail with
  "ACT NOW" and "!!!" ties between `newsletter` and `spam-like` and loses the
  tie.

## Run it yourself

```bash
python evalset/score.py            # the report above
python evalset/score.py --wrong    # also list every miss
python evalset/score.py --json     # the numbers as JSON
python evalset/build.py            # write the messages again from messages_spec.py
```

To measure your own rules, change `load_rules()` in `evalset/score.py` to
`load_rules(Path("my-rules.toml"))`. If you then change your rules until the
score rises, the score stops telling you how they do on mail they have not
seen.

A test compares this page and the README with a fresh run, so the numbers
cannot go stale.
