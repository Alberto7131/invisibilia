"""Opt-outs that cannot be done by email: a short checklist of official tools.

Each task links to an official or widely recognised service and says what to
do there. Invisibilia only tracks whether you have done it.
"""

from __future__ import annotations

from dataclasses import dataclass

from .regulations import EEA


@dataclass(frozen=True)
class GuidedTask:
    key: str
    title: str
    summary: str
    steps: tuple[str, ...]
    url: str = ""
    url_label: str = ""
    countries: tuple[str, ...] = ()  # empty = everywhere
    region: str = ""  # US state, if specific

    def applies(self, country: str, region: str) -> bool:
        if self.countries and country not in self.countries:
            return False
        return not self.region or self.region == region


TASKS: tuple[GuidedTask, ...] = (
    GuidedTask(
        key="ca-drop",
        title="Use California’s DROP to reach every registered data broker at once",
        summary=(
            "DROP (Delete Request and Opt-out Platform) is a free state service. One "
            "verified request tells every data broker registered in California to delete "
            "your data and stop selling it, and brokers must keep honouring it. It is the "
            "strongest single step for California residents; the emails Invisibilia sends "
            "add a written record of each request."
        ),
        steps=(
            "Open the DROP site and choose “Get started with DROP”.",
            "Confirm you are a California resident (directly, or with Login.gov).",
            "Create your profile. You choose how much information to give.",
            "Submit the request, then come back later to check its status.",
        ),
        url="https://privacy.ca.gov/drop/",
        url_label="privacy.ca.gov/drop",
        countries=("US",),
        region="CA",
    ),
    GuidedTask(
        key="search-yourself",
        title="Search for yourself and note where you appear",
        summary=(
            "People-search sites publish profiles that anyone can find. Seeing where you "
            "are listed tells you which removals matter most."
        ),
        steps=(
            "Search your full name in quotes, with your city, in a private browser window.",
            "Note every people-search site that shows a profile for you.",
            "Find that company under Brokers here. If it is listed, send it a request; "
            "its page also links to the company’s own opt-out form, which is often faster.",
            "If it is not listed, add it as a custom broker with its privacy contact address.",
        ),
    ),
    GuidedTask(
        key="gpc",
        title="Turn on Global Privacy Control in your browser",
        summary=(
            "Global Privacy Control is a browser signal that tells every site you visit "
            "not to sell or share your data. Several US state laws, including "
            "California’s, require businesses to honour it."
        ),
        steps=(
            "Check whether your browser supports it on the Global Privacy Control site.",
            "Enable it in your browser’s privacy settings, or install an extension that sends it.",
        ),
        url="https://globalprivacycontrol.org/",
        url_label="globalprivacycontrol.org",
    ),
    GuidedTask(
        key="ad-id",
        title="Remove the advertising ID from your phone",
        summary=(
            "Location-data brokers follow phones through their advertising ID. Removing "
            "it cuts off the main way apps link your movements to you."
        ),
        steps=(
            "iPhone: Settings → Privacy & Security → Tracking → turn off “Allow Apps to "
            "Request to Track”.",
            "Android: Settings → Privacy → Ads → “Delete advertising ID”.",
            "Review which apps have location access and set them to “While using” or “Never”.",
        ),
    ),
    GuidedTask(
        key="optoutprescreen",
        title="Stop pre-screened credit and insurance offers",
        summary=(
            "The US credit bureaus sell lists of people for “pre-approved” offers. "
            "OptOutPrescreen is the official way to opt out, for five years online or "
            "permanently by mail."
        ),
        steps=(
            "Open OptOutPrescreen and choose the electronic opt-out.",
            "Enter your details. The Social Security number and date of birth are optional.",
        ),
        url="https://www.optoutprescreen.com/",
        url_label="optoutprescreen.com",
        countries=("US",),
    ),
    GuidedTask(
        key="donotcall",
        title="Add your number to the National Do Not Call Registry",
        summary="The FTC’s registry tells legitimate telemarketers not to call you. It is free.",
        steps=(
            "Open the registry and choose “Register your phone”.",
            "Confirm through the email it sends you.",
        ),
        url="https://www.donotcall.gov/",
        url_label="donotcall.gov",
        countries=("US",),
    ),
    GuidedTask(
        key="dmachoice",
        title="Reduce marketing mail with DMAchoice",
        summary=(
            "DMAchoice is the US direct-marketing industry’s mail preference service. "
            "Registering removes you from many companies’ postal mailing lists. A small "
            "processing fee applies."
        ),
        steps=("Create an account and select the kinds of mail you want to stop.",),
        url="https://www.dmachoice.org/",
        url_label="dmachoice.org",
        countries=("US",),
    ),
    GuidedTask(
        key="ca-dncl",
        title="Register with Canada’s National Do Not Call List",
        summary="The CRTC’s list tells telemarketers not to call your numbers. It is free.",
        steps=("Open the list’s website and register each of your phone numbers.",),
        url="https://lnnte-dncl.gc.ca/",
        url_label="lnnte-dncl.gc.ca",
        countries=("CA",),
    ),
    GuidedTask(
        key="uk-tps",
        title="Register with the Telephone Preference Service",
        summary=(
            "The TPS is the UK’s official register for opting out of unsolicited sales "
            "and marketing calls. It is free."
        ),
        steps=("Open the TPS website and register your landline and mobile numbers.",),
        url="https://www.tpsonline.org.uk/",
        url_label="tpsonline.org.uk",
        countries=("GB",),
    ),
    GuidedTask(
        key="eu-dpa",
        title="Know your data protection authority",
        summary=(
            "If a broker ignores or refuses a GDPR request, you can complain to the data "
            "protection authority of the country you live in, free of charge. Invisibilia "
            "drafts the complaint text for any request that goes unanswered."
        ),
        steps=(
            "Find your national authority in the European Data Protection Board’s member list.",
            "Keep the request reference and dates; they are on each request’s page here.",
        ),
        url="https://www.edpb.europa.eu/about-edpb/about-edpb/members_en",
        url_label="edpb.europa.eu",
        countries=tuple(sorted(EEA)),
    ),
)

TASKS_BY_KEY = {task.key: task for task in TASKS}


def tasks_for(country: str, region: str) -> list[GuidedTask]:
    return [task for task in TASKS if task.applies(country or "", region or "")]
