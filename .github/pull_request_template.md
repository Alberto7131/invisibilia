<!-- Thanks for contributing! Small, focused pull requests are reviewed fastest. -->

## What this changes

<!-- And why. Link the issue it closes, e.g. "Closes #12". -->

## Checklist

- [ ] `pytest` and `ruff check src tests && ruff format --check src tests` pass
- [ ] No real personal data, mailbox credentials or `secret.key` (tests use `Alex Example` and `.example` domains)
- [ ] Legal wording changes cite the provision they rely on
- [ ] Broker contact details come from an authoritative source, linked here
- [ ] No new third-party requests from the dashboard, and the Content-Security-Policy is unchanged
- [ ] Database changes bump `SCHEMA_VERSION` and add a migration in `db.py`
- [ ] User-facing changes are noted under "Unreleased" in `CHANGELOG.md`
