# Security and privacy

Invisibilia holds exactly the kind of data it exists to protect: names, addresses, email
addresses, and the credentials of a mailbox. This page says what it does to protect them and
where the limits are.

## What is protected, and how

**Encryption at rest.** Profiles, the subject and body of every email, and all settings
(including mail passwords) are encrypted with Fernet (AES-128-CBC with HMAC-SHA256) before
they reach the database. The key is not in the database: it is either

- `secret.key` in the data directory, created on first run with mode `0600`, or
- derived from `INVISIBILIA_SECRET_KEY`, if you set it, so the key never touches the disk.

A copy of `invisibilia.db` on its own (a stray backup, a synced folder) is unreadable.
Someone who has both the database and the key can read everything. Back them up together
but store them thoughtfully, and prefer `INVISIBILIA_SECRET_KEY` from a secret manager if
your backups are not encrypted.

What is *not* encrypted: broker details (public), request metadata (which broker, status,
dates, reference codes), and the broker's email address on each message. An attacker with
only the database learns which companies were contacted and when, not who by.

**The dashboard password** is hashed with scrypt. After five wrong attempts, logins from
that address are refused for five minutes. There is no reset by email; run
`invisibilia reset-password` on the machine.

**The browser side.** Every form carries a CSRF token. Sessions are signed cookies,
`HttpOnly` and `SameSite=Lax`. Pages are served with a strict Content-Security-Policy (no
inline scripts or styles, nothing from other origins), `Referrer-Policy: no-referrer` so
broker sites you click through to do not see where you came from, and `no-store` caching.

**Outbound connections.** The application connects to the SMTP and IMAP servers you
configure, with TLS certificate verification, and to nothing else.

**Your mailbox.** IMAP is opened read-only and messages are fetched with `PEEK`. Nothing is
marked read, moved or deleted. Only messages matched to one of your requests are stored.

## Deployment

The default is the safe one: the dashboard listens on `127.0.0.1` and only programs on the
same machine can reach it.

If you want to reach it from other devices:

- Put it behind a reverse proxy that terminates **HTTPS**, and set
  `INVISIBILIA_SECURE_COOKIES=1`.
- Prefer a private network (a VPN such as WireGuard or Tailscale) over the public internet.
  There is a single password and no second factor.
- Do not expose port 8480 directly.

The Docker image runs as an unprivileged user and stores everything in the `/data` volume.

## Sending on someone else's behalf

A profile can be marked as "someone else's". You must confirm you have their written
authorisation, and each letter then says who is acting as agent. Deletion requests are
low-risk by nature, but they still disclose a person's details to hundreds of companies:
never add someone without their knowledge.

## What the brokers learn

Sending a deletion request necessarily tells the broker the details it should search for.
Invisibilia keeps that to a minimum:

- Only name and email addresses are mandatory. Everything else is opt-in or opt-out per
  profile.
- Every letter instructs the broker to use the details solely for the request.
- You choose which brokers to contact, and can switch any broker off permanently.

If a broker replies asking for government ID or similar, that is your decision; laws such as
the GDPR only allow them to ask for what is necessary to confirm identity.

## Reporting a vulnerability

Please report security problems privately through GitHub's "Report a vulnerability" button
on the repository rather than in a public issue.
