# The broker list

## Where it comes from

`src/invisibilia/data/brokers.ca-registry.json` is generated from the **California Data
Broker Registry**, published by the California Privacy Protection Agency (CalPrivacy) at
<https://cppa.ca.gov/data_broker_registry/>.

Under California's Delete Act, every business that sells personal information about people
it has no direct relationship with must register each January and file, among other things:

- a contact email address,
- the web page explaining how to exercise privacy rights,
- whether it collects certain sensitive categories (children's data, precise location,
  government ID numbers, biometrics, reproductive health data, and so on),
- whether it sold data to governments, law enforcement, foreign actors or AI developers,
- how many deletion requests it received and how quickly it answered.

Invisibilia uses the bundled file as-is. **No contact address is guessed, scraped or taken
from memory**; every address is the one the broker itself filed with the regulator. Rows
without a usable email address are skipped.

The bundled edition is the 2026 registry (brokers' activity in 2025), 625 entries, retrieved
on 4 December 2026. The response-time and request-count figures are self-reported by each
broker and are shown as such.

The registry is a public record. This project is not affiliated with or endorsed by the
California Privacy Protection Agency.

## Keeping it current

The registry is republished each year and corrected in between. To update your copy:

1. Download **Registration Information** (a CSV file) from the registry page.
2. Upload it under **Settings → Broker list**, or run
   `invisibilia registry import registry.csv`.

An update refreshes names, addresses and filings. It never touches your own choices:
brokers you switched off, replacement addresses and notes are kept. Brokers that have left
the registry stay in your list (their request history matters) but are marked as no longer
registered.

Maintainers regenerate the bundled file with:

```bash
invisibilia registry build registry.csv --edition 2027
```

## Brokers that are not in it

The registry only covers companies doing business in California. For anything else, use
**Brokers → Add a company** with the privacy contact address from that company's own privacy
policy. Double-check the address: your details go wherever you send them.

Contributions of other *official* registries are welcome (Vermont, Texas and Oregon run
their own). The bar for inclusion is the same: contact details must come from a public,
authoritative source that can be cited and re-imported, not from a hand-maintained list.

## When a listed address is wrong

Brokers occasionally file an address with a typo, or stop monitoring it. If a request
bounces:

1. Open the broker's page; it links to the privacy page the broker filed.
2. Find the current contact there and enter it under **Send to a different address**.
3. Start a new request from the bounced one.
