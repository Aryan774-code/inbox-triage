# Security

## Reporting a problem

Please report a vulnerability privately, not in a public issue. On the
repository page, open **Security**, then **Report a vulnerability** (GitHub's
private vulnerability reporting):
<https://github.com/Aryan774-code/inbox-triage/security/advisories/new>

Say what you did, what happened and what you expected, and attach a message
that shows the problem if you can. Use an invented message, not real mail. This
is a small project maintained in spare time, so there is no promised response
time. Only the latest release gets fixes.

## What the tool treats as hostile

Anyone can send you an email, so everything that comes from a message is
untrusted: headers, names, subjects, bodies and attachment names.

What it protects against:

- **A message that stops the run.** A file or message that cannot be parsed is
  skipped and listed in the digest. Property-based tests feed the parser random
  and malformed input to check this.
- **A message that fills memory.** A message over `--max-message-bytes` (25 MiB
  by default) is skipped without being read.
- **Markup injected into the digest.** In Markdown, markup characters are
  escaped. In HTML, every value is escaped, the page has no scripts and no
  links built from message content, and a Content-Security-Policy blocks
  scripts and anything loaded from the network. Control characters and
  text-direction overrides are removed from both, and from terminal output.
- **Overwriting mail.** The tool only reads its input. It refuses to write a
  digest over the input or over a mail file, mailboxes without a file extension
  and Maildir folders included, and never moves, deletes, flags or answers a
  message.
- **A forged `Message-ID` hiding another message.** Duplicates are merged only
  when the sender, subject and body are equal too.
- **A display name posing as an address.** Sender overrides and `from_domain`
  use the parsed address only.
- **Prompt injection with `--llm`**, in part: the message is wrapped in a tag
  with a random name and the model is told to treat it as data. This lowers
  the risk. It does not remove it.

What it does not protect against:

- **Forged senders.** There is no SPF, DKIM or DMARC check. A sender override
  tells you who a message claims to be from. A high priority is not proof that
  a message is genuine.
- **Spam and phishing.** `spam-like` is a label for obvious junk wording. A
  phishing mail that says "urgent" is filed as urgent.
- **Malicious attachments.** Attachments are never opened or scanned; only
  their names are listed.
- **The JSON digest.** It holds the original text, unescaped. Escape it
  yourself before you show it anywhere.
- **Links in the Markdown digest.** A plain URL stays visible as text, and some
  Markdown viewers make it clickable.
- **A hostile rules file.** The rules file is trusted input. A regular
  expression in it can be made to run for a very long time. Do not run rules
  from someone you do not trust.
- **Your privacy with `--llm`.** That option sends the sender, subject, date,
  attachment names and body of every message to the Anthropic API, or to the
  address given with `--llm-base-url` or `ANTHROPIC_BASE_URL`. It is off unless
  you ask for it. The run prints where the mail goes, redirects are not
  followed, and the key is never printed or written to a digest.
- **Confidentiality of the digest.** The digest files contain your mail in
  plain text and are written with your normal file permissions.

The tool has no network code outside `--llm`, has no runtime dependencies, and
never executes anything found in a message.
