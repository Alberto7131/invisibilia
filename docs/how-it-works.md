# How it works

## The life of a request

Each request is one profile asking one broker, and moves through these states:

| State | Meaning | What happens next |
| --- | --- | --- |
| Awaiting your approval | The letter is written | You approve or discard it in the Outbox |
| Queued to send | Approved | Sent when the daily limit and spacing allow |
| Sent, awaiting reply | Delivered; the legal clock is running | A reply, or a reminder when the deadline passes |
| Acknowledged | The broker confirmed receipt | Same as above |
| Needs your action | The broker asked for more information or pointed to a web form | You deal with it, then set the status |
| Removal confirmed | The broker says it deleted your data | Asked again after the repeat period |
| No data held | The broker says it has nothing on you | Asked again after the repeat period |
| Refused | The broker declined | You can escalate with the complaint draft, or start again |
| Undeliverable | The address bounced | Set a better address on the broker's page and start again |
| No response | Deadline and all reminders passed in silence | You can escalate with the complaint draft |

In "ask me before sending" mode (the default) every first letter, reminder and repeat
request waits in the Outbox. In "send without asking" mode they are queued directly.

## The loop

Every 30 seconds a background task (`engine.tick`) does five things, each of which looks at
the database and acts only on what is due:

1. **Read the inbox** (at most every five minutes, if IMAP is on).
2. **Write reminders** for requests whose deadline has passed.
3. **Start repeat requests** for resolved requests older than the repeat period.
4. **Send the digest**, if it is turned on and due (see below).
5. **Send** approved emails, within the daily limit and the minimum gap between sends.

`invisibilia tick` runs the same thing once, for people who prefer cron. Use one or the
other: set `INVISIBILIA_SCHEDULER=0` if you schedule `tick` yourself.

Each email is claimed in the database before it is handed to the mail server, so the
scheduler, the "Check now" button and a cron job can never send the same email twice. If
the mail server cannot be reached, sending backs off (5, 15, then 60 minutes) and the
dashboard shows the error.

## The digest

The digest is off by default. Set to daily or weekly, it is one email from your mailbox to
your own address, sent only when a request needs you: it needs your action, was refused,
bounced or got no response, has a reply worth checking, or has an email waiting for your
approval. It lists counts and broker names with their status, and nothing from your profile.

- It goes out only when something new needs you since the last digest. Requests that have not
  changed come back at most once a week, so an unanswered request does not fill your inbox.
- It counts towards the daily limit and the minimum gap, and waits while sending is backing
  off. It goes before the broker queue, so a long queue cannot hold it back for days.
- If the mail server refuses your own address, the dashboard says so and the digest waits for
  the next period, or until you save the mail settings. Emails to brokers keep going out.
- When it is due is measured from the last digest, not by the clock, because Invisibilia has
  no time zone setting.
- It is claimed before sending and marked as sent afterwards. If Invisibilia stops in
  between, the digest counts as sent: missing one reminder is better than getting it twice.
- The optional dashboard address is printed as given. Leave it empty when Invisibilia only
  listens on `localhost`.

## Deadlines

The response window comes from the law the letter cites: one month under GDPR and UK GDPR
(tracked as 30 days), 45 days under the CCPA and most US state laws, 90 in Iowa. Where no
specific law applies the letter asks for an answer within 30 or 45 days.

After the deadline a reminder goes out, with a 14-day grace period; then a second. After
that the request is marked "No response" and the page offers a complaint draft addressed to
the right regulator. All of these numbers are settings.

## Matching replies to requests

Incoming mail is matched in this order:

1. **Threading headers.** `In-Reply-To` / `References` pointing at an email we sent.
2. **The reference.** Every letter carries a code like `INV-7KQ2M9XA` and asks the broker to
   quote it. It is looked for in the subject, the body, and any attached original (which is
   how bounces are matched).
3. **The sender's domain**, when it belongs to a broker with a request outstanding. Public
   mail domains (gmail.com and so on) are never used for this. If several requests could
   match, the newest is chosen and flagged for you to check.

Mail that matches nothing is ignored and never stored. To keep that promise cheaply, only
headers are downloaded first; a full message is fetched only when its headers suggest it is
a reply to one of your requests.

## Reading what a reply means

Classification is local and rule-based (`classifier.py`): no reply is ever sent to an AI
service or anywhere else. It works on the new text of the reply only, with the quoted
original stripped, and produces one of:

| Detected | Effect |
| --- | --- |
| Confirms deletion | → Removal confirmed |
| Says it holds no data | → No data held |
| Asks for more information | → Needs your action |
| Asks you to use a web form | → Needs your action |
| Refuses | → Refused, flagged for review |
| Acknowledges receipt | → Acknowledged |
| Delivery failure | → Undeliverable |
| Unclear | Status unchanged, flagged for review |

Rules cannot understand every phrasing. Mixed signals ("we deleted X but cannot delete Y"),
refusals, autoresponders that sound like outcomes, and anything unrecognised are flagged
with a "check" mark so you can read the reply and set the status yourself. A later
auto-acknowledgement never downgrades a request that is already resolved.

## What is in a letter

- The legal basis and specific requests for the profile's place of residence.
- Only the identifying details you chose to disclose. Name and email addresses are always
  included; postal addresses and other names by default; phone numbers and date of birth
  only if you tick them.
- An instruction to use those details for the request only.
- The reference code.
- For a profile you manage for someone else: a line saying you are acting as their
  authorised agent.

Editing a profile rewrites every letter that has not been sent yet.
