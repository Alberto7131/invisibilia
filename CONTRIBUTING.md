# Contributing

Thank you for helping. A few things specific to this project:

## Setting up

```bash
git clone https://github.com/ElarizT/invisibilia.git
cd invisibilia
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check src tests && ruff format --check src tests
```

To see the interface with data in it:

```bash
invisibilia --data-dir ./demo demo
invisibilia --data-dir ./demo serve
```

## Ground rules

- **Never commit real personal data**, real mailbox credentials, or a real `secret.key`.
  Tests and examples use `Alex Example`, `example.org` and `.example` domains.
- **Broker contact details come from authoritative sources only.** A wrong address sends
  someone's personal details to a stranger. See [docs/brokers.md](docs/brokers.md).
- **No third-party requests from the dashboard.** No CDNs, web fonts, analytics or update
  checks. The Content-Security-Policy enforces this; please do not loosen it.
- **Replies stay local.** Do not add features that send email content to an external
  service by default.
- **Legal wording needs a citation.** Changes to `regulations.py` or the letter templates
  should name the provision they rely on.
- **Nothing is sent in tests.** Use the fake transport in `tests/conftest.py` or the local
  SMTP/IMAP servers in `tests/test_mail.py`.

## Layout

```
src/invisibilia/
  models.py        database tables
  crypto.py        encryption at rest, password hashing
  registry.py      importing and syncing the broker list
  regulations.py   which law applies where, and its wording
  letters/         the email templates
  composer.py      profile + broker + law -> email text
  engine.py        the request lifecycle: send, match, follow up, repeat
  classifier.py    what a broker's reply means
  mailer.py        SMTP
  inbox.py         IMAP (read-only)
  guided.py        the checklist of manual steps
  web/             the dashboard (FastAPI + Jinja templates, no build step)
  cli.py           command line
```

## Changing the database

Bump `SCHEMA_VERSION` in `db.py` and add a migration step there, so existing data
directories upgrade in place.
