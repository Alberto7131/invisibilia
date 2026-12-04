# Laws and letters

**This is not legal advice.** The letters are written conservatively from the text of each
law, but they are templates. Laws change, and whether a particular broker is covered by a
particular law depends on facts this software cannot know.

## Which law is cited

The profile's country of residence (and, in the United States, state) selects the law:

| Residence | Law cited | Response window used |
| --- | --- | --- |
| EU / EEA | GDPR: Art. 17 (erasure), Art. 21 (objection), Art. 7(3) (withdrawal of consent), Art. 19 (notifying recipients) | 1 month (Art. 12(3)), tracked as 30 days |
| United Kingdom | UK GDPR, same articles, and the Data Protection Act 2018 | 1 month, tracked as 30 days |
| California | CCPA as amended by the CPRA: Cal. Civ. Code §§ 1798.105 (delete), 1798.120 (opt out of sale/sharing), 1798.121 (limit sensitive data) | 45 days (§ 1798.130(a)(2)) |
| Colorado, Connecticut, Delaware, Indiana, Kentucky, Maryland, Minnesota, Montana, Nebraska, New Hampshire, New Jersey, Oregon, Rhode Island, Tennessee, Texas, Utah, Virginia | That state's comprehensive consumer privacy act, cited by name: deletion, and opt-out of sale, targeted advertising and profiling | 45 days |
| Iowa | Iowa Consumer Data Protection Act | 90 days |
| Other US states | No statute cited. A request relying on the broker's own privacy policy and opt-out | 45 days requested |
| Canada | PIPEDA, Schedule 1: Principle 4.3.8 (withdrawing consent), 4.5.3 (deleting data no longer needed) | 30 days requested |
| Brazil | LGPD, Art. 18 | 15 days requested |
| Everywhere else | No statute cited. A general deletion request | 30 days requested |

Where no statute is cited the letter *asks* rather than demands, and says so. Many brokers
honour such requests anyway; some will not.

## Known limits

- **Extensions.** Most of these laws let a business extend its deadline (two further months
  under the GDPR, 45 more days under the CCPA and the state acts) if it tells you. Invisibilia
  does not model extensions. If a broker claims one, set the request to "Acknowledged"; the
  reminder that eventually follows is still appropriate.
- **Exemptions.** These laws have exceptions: data covered by the US Fair Credit Reporting
  Act, public records, data needed for legal obligations, small businesses below statutory
  thresholds, and more. A broker may lawfully refuse in part. The registry flags brokers that
  say they are FCRA-regulated.
- **Scope of the US state acts.** Each has its own applicability thresholds and details (for
  example, Utah's deletion right covers data you provided yourself). The letter states the
  request broadly and leaves the broker to say what it will not do.
- **Identity verification.** Brokers may need to verify who you are before acting. The
  letter asks them to request no more than necessary.
- **Agents.** When you act for someone else, a broker may ask for proof of authorisation or
  contact the person directly. Under the CCPA an authorised agent needs signed permission.
- **Language.** Letters are in English only.

## Complaints

When a request is refused or ignored, Invisibilia drafts a complaint and names the
authority. It does not send it: regulators have their own forms, and a complaint is a step
you should take deliberately.

| Law | Authority |
| --- | --- |
| GDPR | The data protection authority of the country you live in |
| UK GDPR | Information Commissioner's Office |
| CCPA | California Privacy Protection Agency; California Attorney General |
| US state acts | That state's Attorney General |
| PIPEDA | Office of the Privacy Commissioner of Canada |
| LGPD | Autoridade Nacional de Proteção de Dados |

## Improving the letters

The wording lives in `src/invisibilia/regulations.py` and `src/invisibilia/letters/`.
Corrections from people who practise in this area are very welcome; please cite the
provision you are relying on in the pull request.
