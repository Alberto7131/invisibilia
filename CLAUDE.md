# Notes for AI coding agents

## Authorship

The maintainer, ElarizT, is the author of work done here on their behalf.

- Author every commit as `ElarizT <122027797+ElarizT@users.noreply.github.com>`
  (pass `--author` or set `user.name` / `user.email` in this clone). Use this GitHub
  no-reply address, never a personal email address.
- When opening a pull request, name `@ElarizT` as the author in the description and
  assign the pull request to them.
- Tool attribution goes in `Co-Authored-By` trailers, not in the author field.

## Project rules

- Invisibilia is MIT-licensed, and everything in the repository must be too, or be
  public-domain / public-record material with its source cited. Only add dependencies
  under a permissive OSI-approved licence (MIT, BSD, Apache-2.0, ISC, PSF) and list them
  in `THIRD_PARTY.md`.
- Follow the ground rules in `CONTRIBUTING.md`: no real personal data, no third-party
  requests from the dashboard, broker contacts from authoritative sources only.
- Before committing: `ruff check src tests && ruff format --check src tests && pytest`.
