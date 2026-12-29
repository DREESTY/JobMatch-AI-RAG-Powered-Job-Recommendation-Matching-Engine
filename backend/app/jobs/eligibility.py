"""Whether somebody who lives in India can take a job, as far as the listing says.

Nothing is assumed: a remote job without a stated region is "unknown", not worldwide.
"""

import re
from dataclasses import dataclass
from typing import Literal

from app.utils.places import WORLDWIDE, place_in_query

HOME = "India"

# worldwide   the source says that people anywhere can apply
# home        only people in India
# countries   a list of countries or a region
# unknown     remote, but the listing does not say from where
RemoteScope = Literal["worldwide", "home", "countries", "unknown"]

# "must be based in the United States", "candidates located in Canada only"
_RESTRICTION = re.compile(
    r"\b(?:(?:must|need to|required to|have to)\s+(?:currently\s+)?(?:be\s+)?"
    r"(?:based|located|live|reside|residing|living)|"
    r"(?:only\s+)?open\s+(?:only\s+)?to\s+(?:candidates|applicants|residents)"
    r"(?:\s+(?:based|located|living|residing))?|"
    r"(?:candidates|applicants)\s+must\s+(?:be\s+)?(?:based|located|live|reside)|"
    r"(?:authori[sz]ed|eligible|legally (?:authori[sz]ed|allowed|permitted))\s+to\s+work)"
    r"\s+(?:in|within|from|of)\s+(?:the\s+)?(?P<place>[^.;\n]{2,80})",
    re.I,
)


@dataclass(frozen=True)
class Eligibility:
    # None: the listing does not say.
    india: bool | None
    # Only for remote jobs.
    scope: RemoteScope | None = None


def assess(
    remote_status: str | None, countries: list[str], location: str | None, description: str
) -> Eligibility:
    if remote_status != "remote":
        # An office job is open to people in India if the office is there.
        return Eligibility(HOME in countries if countries else None)
    if countries:
        if countries == [HOME]:
            return Eligibility(True, "home")
        return Eligibility(HOME in countries, "countries")
    restricted_to = stated_restriction(description)
    if restricted_to is not None:
        return Eligibility(HOME in restricted_to, "countries")
    if location == WORLDWIDE:
        return Eligibility(True, "worldwide")
    return Eligibility(None, "unknown")


def stated_restriction(description: str) -> frozenset[str] | None:
    """Countries that the text limits candidates to. None if it names no known place."""
    for match in _RESTRICTION.finditer(description):
        if re.search(rf"\b{HOME}\b", match["place"], re.I):
            return frozenset({HOME})
        if found := place_in_query(match["place"]):
            return found[0].countries
    return None
