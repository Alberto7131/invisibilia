# Contributing

Thank you for helping. Invisibilia is young, and contributions of every size matter.

## Ways to help

You do not need to write code for most of these:

| If you… | You can… |
| --- | --- |
| know a privacy law outside the US, EU, UK, Canada or Brazil | [cite it for the letters](https://github.com/ElarizT/invisibilia/issues/new?template=jurisdiction.yml) |
| got a broker reply that was sorted wrongly | [share it, redacted](https://github.com/ElarizT/invisibilia/issues/new?template=misclassified-reply.yml); it becomes a test case |
| found a broker address that bounces | [report the correct, sourced address](https://github.com/ElarizT/invisibilia/issues/new?template=broker.yml) |
| speak another language | help translate the letters (see the `translation` label) |
| run a home server platform (Unraid, YunoHost…) | package Invisibilia for it (see the `packaging` label) |
| set it up with a mail provider | write a short setup guide for that provider |
| write Python | pick an issue labelled [`good first issue`](https://github.com/ElarizT/invisibilia/issues?q=is%3Aopen+label%3A%22good+first+issue%22) or [`help wanted`](https://github.com/ElarizT/invisibilia/issues?q=is%3Aopen+label%3A%22help+wanted%22) |

Before starting on something big, say so on the issue (or open one), so work is not duplicated
and the approach can be agreed first. Questions go in
[Discussions](https://github.com/ElarizT/invisibilia/discussions). Report security problems
privately as described in [SECURITY.md](SECURITY.md).

## Your first pull request

1. Pick an open issue and comment that you are taking it. Each one says what is needed and when
   it is done.
2. Fork the repository, make the change on a branch, and run the checks under
   [Setting up](#setting-up).
3. Open the pull request. A draft is fine if you want early feedback.

On a first contribution GitHub may hold the automated checks until a maintainer approves them,
so "waiting for approval" does not mean something is wrong with your change.

## The fastest way to start

Open the repository in [GitHub Codespaces](https://codespaces.new/ElarizT/invisibilia) or any
dev-container editor. Dependencies install and a demo instance is created for you; run
`invisibilia --data-dir ./demo serve` and open port 8480.

## Setting up

```bash
git clone https://github.com/ElarizT/invisibilia.git
cd invisibilia
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check src tests && ruff format --check src tests
```

The Python 3.13 CI job prints coverage and requires at least 75% line coverage.
To run the same check locally:

```bash
pytest --cov=invisibilia --cov-report=term-missing --cov-fail-under=75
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

## Pull requests

- Keep them focused: one change per pull request is reviewed fastest.
- Add or update tests. For the classifier, a new case in `tests/test_classifier.py` is
  usually all a fix needs.
- Note user-facing changes under "Unreleased" in [CHANGELOG.md](CHANGELOG.md).
- Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Releasing (maintainers)

1. Set the version in `pyproject.toml` and `src/invisibilia/__init__.py`, and move
   the "Unreleased" changelog entries under it.
2. Tag and push: `git tag v0.2.0 && git push origin v0.2.0`.
3. The release workflow tests, builds, publishes the Docker image to
   `ghcr.io/elarizt/invisibilia` and the package to PyPI, and creates the GitHub release.
