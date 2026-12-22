# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## Unreleased

- Optional daily or weekly digest email, sent from your own mailbox to your own address, when
  requests need you (Settings, Sending rules). It lists broker names and statuses only, is
  never sent in demo mode, and counts towards the daily sending limit.
- `invisibilia demo` now prints the full command to start the demo, including `--data-dir`.

## 0.1.0

First public version.

- Deletion requests citing GDPR, UK GDPR, CCPA/CPRA, 18 other US state laws, PIPEDA and LGPD.
- The 2026 California Data Broker Registry bundled: 625 brokers with their filed privacy contacts.
- Sending through your own SMTP mailbox, with approval before each email.
- Read-only IMAP reply matching and classification.
- Follow-ups after missed deadlines, complaint drafts, and repeat requests every 90 days.
- Checklist of official opt-out tools, and several profiles per instance.
- Encryption at rest for profiles, emails and settings.
- Docker images (amd64 and arm64) on GitHub Container Registry and packages on PyPI.
- Contributor guides: issue forms, pull request template, code of conduct, security policy,
  roadmap, and a dev container for one-click setup.
