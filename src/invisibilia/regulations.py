"""Privacy laws the request letters rely on.

Each entry holds the wording a letter needs: the legal basis, the specific
requests, the response deadline and where to complain. The text is written
conservatively. It is not legal advice; see docs/legal.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field

EEA = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT",
    "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "IS", "LI", "NO",
}  # fmt: skip

COUNTRIES = {
    "AR": "Argentina", "AU": "Australia", "AT": "Austria", "BE": "Belgium", "BR": "Brazil",
    "BG": "Bulgaria", "CA": "Canada", "CL": "Chile", "CO": "Colombia", "HR": "Croatia",
    "CY": "Cyprus", "CZ": "Czechia", "DK": "Denmark", "EE": "Estonia", "FI": "Finland",
    "FR": "France", "DE": "Germany", "GR": "Greece", "HK": "Hong Kong", "HU": "Hungary",
    "IS": "Iceland", "IN": "India", "ID": "Indonesia", "IE": "Ireland", "IL": "Israel",
    "IT": "Italy", "JP": "Japan", "LV": "Latvia", "LI": "Liechtenstein", "LT": "Lithuania",
    "LU": "Luxembourg", "MY": "Malaysia", "MT": "Malta", "MX": "Mexico", "NL": "Netherlands",
    "NZ": "New Zealand", "NO": "Norway", "PH": "Philippines", "PL": "Poland", "PT": "Portugal",
    "RO": "Romania", "SG": "Singapore", "SK": "Slovakia", "SI": "Slovenia", "ZA": "South Africa",
    "KR": "South Korea", "ES": "Spain", "SE": "Sweden", "CH": "Switzerland", "TW": "Taiwan",
    "TH": "Thailand", "TR": "Türkiye", "UA": "Ukraine", "AE": "United Arab Emirates",
    "GB": "United Kingdom", "US": "United States", "ZZ": "Other country",
}  # fmt: skip

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip

# US states with a comprehensive consumer privacy law that grants a right to
# delete and to opt out of the sale of personal data: (law name, days to respond).
US_STATE_LAWS: dict[str, tuple[str, int]] = {
    "CO": ("Colorado Privacy Act", 45),
    "CT": ("Connecticut Data Privacy Act", 45),
    "DE": ("Delaware Personal Data Privacy Act", 45),
    "IN": ("Indiana Consumer Data Protection Act", 45),
    "IA": ("Iowa Consumer Data Protection Act", 90),
    "KY": ("Kentucky Consumer Data Protection Act", 45),
    "MD": ("Maryland Online Data Privacy Act", 45),
    "MN": ("Minnesota Consumer Data Privacy Act", 45),
    "MT": ("Montana Consumer Data Privacy Act", 45),
    "NE": ("Nebraska Data Privacy Act", 45),
    "NH": ("New Hampshire consumer data privacy law (RSA 507-H)", 45),
    "NJ": ("New Jersey Data Privacy Act", 45),
    "OR": ("Oregon Consumer Privacy Act", 45),
    "RI": ("Rhode Island Data Transparency and Privacy Protection Act", 45),
    "TN": ("Tennessee Information Protection Act", 45),
    "TX": ("Texas Data Privacy and Security Act", 45),
    "UT": ("Utah Consumer Privacy Act", 45),
    "VA": ("Virginia Consumer Data Protection Act", 45),
}


@dataclass(frozen=True)
class Regulation:
    id: str
    name: str
    short: str
    deadline_days: int
    basis: str
    requests: tuple[str, ...]
    deadline_text: str
    escalation_text: str
    authority: str
    binding: bool = True  # False where the letter asks rather than demands
    notes: tuple[str, ...] = field(default_factory=tuple)


_CONFIRM = (
    "Confirm to me in writing, at this email address, once this has been done. If you "
    "hold no personal data about me, please confirm that instead."
)

GDPR = Regulation(
    id="gdpr",
    name="General Data Protection Regulation (EU) 2016/679",
    short="GDPR",
    deadline_days=30,
    basis=(
        "I am writing to exercise my rights under the General Data Protection Regulation "
        "(Regulation (EU) 2016/679, “GDPR”)."
    ),
    requests=(
        "Erase all personal data you hold about me without undue delay (Article 17 GDPR). "
        "I withdraw any consent I may have given to its processing (Article 7(3)) and I "
        "object to any processing based on legitimate interests, including direct "
        "marketing and profiling (Article 21).",
        "Stop selling, sharing or otherwise disclosing my personal data to third parties.",
        "Inform each recipient to whom you have disclosed my personal data of this "
        "erasure (Article 19 GDPR).",
        _CONFIRM,
    ),
    deadline_text=(
        "Article 12(3) GDPR requires you to act on this request without undue delay and "
        "in any event within one month of receiving it."
    ),
    escalation_text=(
        "If I do not receive a satisfactory response within that period, I may lodge a "
        "complaint with the competent data protection authority (Article 77 GDPR)."
    ),
    authority="your national data protection authority",
)

UK_GDPR = Regulation(
    id="uk_gdpr",
    name="UK General Data Protection Regulation and Data Protection Act 2018",
    short="UK GDPR",
    deadline_days=30,
    basis=(
        "I am writing to exercise my rights under the UK General Data Protection "
        "Regulation (“UK GDPR”) and the Data Protection Act 2018."
    ),
    requests=(
        "Erase all personal data you hold about me without undue delay (Article 17 UK "
        "GDPR). I withdraw any consent I may have given to its processing (Article 7(3)) "
        "and I object to any processing based on legitimate interests, including direct "
        "marketing and profiling (Article 21).",
        "Stop selling, sharing or otherwise disclosing my personal data to third parties.",
        "Inform each recipient to whom you have disclosed my personal data of this "
        "erasure (Article 19 UK GDPR).",
        _CONFIRM,
    ),
    deadline_text=(
        "Article 12(3) UK GDPR requires you to act on this request without undue delay "
        "and in any event within one month of receiving it."
    ),
    escalation_text=(
        "If I do not receive a satisfactory response within that period, I may complain "
        "to the Information Commissioner’s Office."
    ),
    authority="the Information Commissioner’s Office (ICO)",
)

CCPA = Regulation(
    id="ccpa",
    name="California Consumer Privacy Act (as amended by the CPRA)",
    short="CCPA",
    deadline_days=45,
    basis=(
        "I am a California resident and I am writing to exercise my rights under the "
        "California Consumer Privacy Act, as amended by the California Privacy Rights Act "
        "(Cal. Civ. Code § 1798.100 et seq., “CCPA”)."
    ),
    requests=(
        "Delete all personal information you have collected about me, and notify your "
        "service providers, contractors and the third parties to whom you have sold or "
        "shared it to delete it as well (Cal. Civ. Code § 1798.105).",
        "Stop selling and sharing my personal information (Cal. Civ. Code § 1798.120).",
        "Limit the use and disclosure of my sensitive personal information "
        "(Cal. Civ. Code § 1798.121).",
        _CONFIRM,
    ),
    deadline_text=(
        "The CCPA requires you to respond within 45 days of receiving this request "
        "(Cal. Civ. Code § 1798.130(a)(2))."
    ),
    escalation_text=(
        "If I do not receive a satisfactory response within that period, I may file a "
        "complaint with the California Privacy Protection Agency and the California "
        "Attorney General."
    ),
    authority="the California Privacy Protection Agency",
)

PIPEDA = Regulation(
    id="pipeda",
    name="Personal Information Protection and Electronic Documents Act (Canada)",
    short="PIPEDA",
    deadline_days=30,
    basis=(
        "I am a resident of Canada and I am writing under the Personal Information "
        "Protection and Electronic Documents Act (“PIPEDA”)."
    ),
    requests=(
        "Treat this message as the withdrawal of any consent to the collection, use and "
        "disclosure of my personal information (PIPEDA, Schedule 1, Principle 4.3.8).",
        "Delete or anonymise the personal information you hold about me, since it is no "
        "longer required for any purpose I have consented to (Principle 4.5.3).",
        "Stop selling, sharing or otherwise disclosing my personal information to third parties.",
        _CONFIRM,
    ),
    deadline_text="Please respond within 30 days of receiving this request.",
    escalation_text=(
        "If I do not receive a satisfactory response, I may file a complaint with the "
        "Office of the Privacy Commissioner of Canada."
    ),
    authority="the Office of the Privacy Commissioner of Canada",
)

LGPD = Regulation(
    id="lgpd",
    name="Lei Geral de Proteção de Dados (Brazil, Law No. 13,709/2018)",
    short="LGPD",
    deadline_days=15,
    basis=(
        "I am writing to exercise my rights as a data subject under Brazil’s Lei Geral de "
        "Proteção de Dados (Law No. 13,709/2018, “LGPD”), Article 18."
    ),
    requests=(
        "Delete the personal data you process about me, and treat this message as the "
        "revocation of any consent I may have given (LGPD Article 18, items IV, VI and IX).",
        "Stop sharing my personal data with third parties and tell me which public and "
        "private entities you have shared it with (Article 18, item VII).",
        _CONFIRM,
    ),
    deadline_text="Please respond within 15 days of receiving this request.",
    escalation_text=(
        "If I do not receive a satisfactory response, I may petition the Autoridade "
        "Nacional de Proteção de Dados (ANPD)."
    ),
    authority="the Autoridade Nacional de Proteção de Dados (ANPD)",
)

GENERIC = Regulation(
    id="generic",
    name="General deletion request",
    short="General request",
    deadline_days=30,
    binding=False,
    basis=(
        "I am writing to ask you to remove my personal information from your databases "
        "and products, in line with the data protection law that applies to you and with "
        "your own privacy policy."
    ),
    requests=(
        "Delete all personal information you hold about me.",
        "Stop selling, sharing or otherwise disclosing my personal information to third parties.",
        _CONFIRM,
    ),
    deadline_text="Please respond within 30 days of receiving this request.",
    escalation_text=(
        "If I do not receive a response, I may raise the matter with the data protection "
        "or consumer protection authority responsible for my country."
    ),
    authority="your data protection or consumer protection authority",
)


def _us_state(code: str) -> Regulation:
    state = US_STATES[code]
    law, days = US_STATE_LAWS[code]
    return Regulation(
        id=f"us_{code.lower()}",
        name=law,
        short=law,
        deadline_days=days,
        basis=(
            f"I am a resident of {state} and I am writing to exercise my rights under the {law}."
        ),
        requests=(
            "Delete the personal data you hold about me, whether I provided it or you "
            "obtained it from another source.",
            "Opt me out of the sale of my personal data, of targeted advertising, and of "
            "profiling.",
            _CONFIRM,
        ),
        deadline_text=f"The law requires you to respond within {days} days of receiving this request.",
        escalation_text=(
            "If you decline to act on this request, please tell me why and how I can "
            f"appeal. I may also file a complaint with the Attorney General of {state}."
        ),
        authority=f"the Attorney General of {state}",
    )


def _us_generic(code: str | None) -> Regulation:
    state = US_STATES.get(code or "", "")
    where = f"a resident of {state}" if state else "a resident of the United States"
    return Regulation(
        id="us_generic",
        name="General deletion and opt-out request (United States)",
        short="General request (US)",
        deadline_days=45,
        binding=False,
        basis=(
            f"I am {where} and I am writing to ask you to delete my personal information "
            "and to stop selling or sharing it, as your privacy policy and the opt-out "
            "you offer to consumers provide for."
        ),
        requests=(
            "Delete all personal information you hold about me.",
            "Opt me out of the sale and sharing of my personal information and of "
            "targeted advertising.",
            _CONFIRM,
        ),
        deadline_text="Please respond within 45 days of receiving this request.",
        escalation_text=(
            "If I do not receive a response, I may raise the matter with my state "
            "Attorney General and the Federal Trade Commission."
        ),
        authority="your state Attorney General",
    )


def regulation_for(country: str | None, region: str | None = None) -> Regulation:
    """Pick the law that protects someone living in `country` (and US state `region`)."""
    country = (country or "").upper()
    region = (region or "").upper() or None
    if country in EEA:
        return GDPR
    if country == "GB":
        return UK_GDPR
    if country == "CA":
        return PIPEDA
    if country == "BR":
        return LGPD
    if country == "US":
        if region == "CA":
            return CCPA
        if region in US_STATE_LAWS:
            return _us_state(region)
        return _us_generic(region)
    return GENERIC


def regulation_by_id(reg_id: str) -> Regulation:
    """Resolve a stored regulation id back to its definition."""
    fixed = {r.id: r for r in (GDPR, UK_GDPR, CCPA, PIPEDA, LGPD, GENERIC)}
    if reg_id in fixed:
        return fixed[reg_id]
    if reg_id.startswith("us_") and reg_id[3:].upper() in US_STATE_LAWS:
        return _us_state(reg_id[3:].upper())
    if reg_id == "us_generic":
        return _us_generic(None)
    return GENERIC
