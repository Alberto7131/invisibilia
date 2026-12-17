# Security policy

Invisibilia stores names, addresses and mailbox credentials, so security reports are taken
seriously and handled before anything else.

## Reporting a vulnerability

**Please do not open a public issue.** Use GitHub's private reporting instead:
[Report a vulnerability](https://github.com/ElarizT/invisibilia/security/advisories/new)
(the **Security** tab of the repository, then **Report a vulnerability**).

Please include what an attacker could do, how to reproduce it, and the version or commit.
You will get an acknowledgement, and a fix and advisory will be coordinated with you. Credit
is given in the advisory unless you prefer otherwise.

## Supported versions

Security fixes go into the latest release. Self-hosters should keep up with releases; the
Docker image is tagged `latest` and by version.

## Scope

In scope: anything that exposes stored personal data, the encryption key or mailbox
credentials; authentication or CSRF bypasses; anything that makes the dashboard contact a
third party; anything that makes it send email the user did not approve.

Out of scope: problems that need an attacker who already has the data directory and its key,
and deployments that ignore [docs/security.md](docs/security.md), such as exposing port 8480
to the internet without HTTPS.

The threat model and what is encrypted are described in [docs/security.md](docs/security.md).
