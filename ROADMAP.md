# Roadmap

What Invisibilia is working towards, roughly in order. Each item links to issues where you can
help; items marked **good first issue** need no deep knowledge of the code.

## Reach more people

- **More official broker registries.** Vermont, Texas and Oregon run their own. Contact
  details must come from an authoritative source (see [docs/brokers.md](docs/brokers.md)).
- **More laws cited by name.** Switzerland, South Africa and others get a generic letter today.
  You need sources, not code (see [docs/legal.md](docs/legal.md)).
- **Letters in other languages.** Brokers answer faster in their own language.
- **Official opt-out tools outside the US** in the checklist (`src/invisibilia/guided.py`).

## Get better answers

- **A smarter reply classifier**, trained on real (redacted) broker replies. Report a reply
  that was sorted wrongly and it becomes a test case.
- **Deadline extensions.** Track the extra time a broker claims, instead of reminding it too early.
- **Assisted web-form opt-outs** for the people-search sites that refuse email.

## Easier to run

- Published Docker images and PyPI packages for every release.
- Templates for Unraid, YunoHost, TrueNAS and similar home-server platforms.
- Setup guides for common mail providers.
- One mailbox per profile, for households.
- Signed authorisation letters for requests made on someone else's behalf.

## Not planned

- A hosted service. Invisibilia runs on your own machine and sends from your own mailbox.
- Sending reply content to external services (including AI APIs) by default.
- Scraping broker sites to find people's listings.

Have an idea that is not here? [Start a discussion](https://github.com/ElarizT/invisibilia/discussions).
