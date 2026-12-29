"""Countries, regions and large cities, for normalising and searching job locations.

Only unambiguous names are listed. A place that is not recognised keeps the text of the
source and gets no country, instead of a guess.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

WORLDWIDE = "Worldwide"

# Canonical name -> (ISO code, other spellings).
_COUNTRIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "Argentina": ("AR", ()),
    "Australia": ("AU", ()),
    "Austria": ("AT", ("österreich",)),
    "Bangladesh": ("BD", ()),
    "Belgium": ("BE", ("belgien", "belgië", "belgique")),
    "Brazil": ("BR", ("brasil",)),
    "Bulgaria": ("BG", ()),
    "Canada": ("CA", ()),
    "Chile": ("CL", ()),
    "China": ("CN", ()),
    "Colombia": ("CO", ()),
    "Costa Rica": ("CR", ()),
    "Croatia": ("HR", ()),
    "Cyprus": ("CY", ()),
    "Czechia": ("CZ", ("czech republic",)),
    "Denmark": ("DK", ("danmark",)),
    "Egypt": ("EG", ()),
    "Estonia": ("EE", ()),
    "Finland": ("FI", ("suomi",)),
    "France": ("FR", ("frankreich",)),
    "Germany": ("DE", ("deutschland",)),
    "Ghana": ("GH", ()),
    "Greece": ("GR", ()),
    "Hong Kong": ("HK", ()),
    "Hungary": ("HU", ()),
    "Iceland": ("IS", ()),
    "India": ("IN", ()),
    "Indonesia": ("ID", ()),
    "Ireland": ("IE", ()),
    "Israel": ("IL", ()),
    "Italy": ("IT", ("italia", "italien")),
    "Japan": ("JP", ()),
    "Kenya": ("KE", ()),
    "Latvia": ("LV", ()),
    "Lithuania": ("LT", ()),
    "Luxembourg": ("LU", ("luxemburg",)),
    "Malaysia": ("MY", ()),
    "Malta": ("MT", ()),
    "Mexico": ("MX", ("méxico",)),
    "Morocco": ("MA", ()),
    "Nepal": ("NP", ()),
    "Netherlands": ("NL", ("the netherlands", "nederland", "niederlande", "holland")),
    "New Zealand": ("NZ", ()),
    "Nigeria": ("NG", ()),
    "Norway": ("NO", ("norge",)),
    "Pakistan": ("PK", ()),
    "Peru": ("PE", ()),
    "Philippines": ("PH", ("the philippines",)),
    "Poland": ("PL", ("polska",)),
    "Portugal": ("PT", ()),
    "Romania": ("RO", ()),
    "Saudi Arabia": ("SA", ()),
    "Serbia": ("RS", ()),
    "Singapore": ("SG", ()),
    "Slovakia": ("SK", ()),
    "Slovenia": ("SI", ()),
    "South Africa": ("ZA", ()),
    "South Korea": ("KR", ("korea",)),
    "Spain": ("ES", ("españa", "spanien")),
    "Sri Lanka": ("LK", ()),
    "Sweden": ("SE", ("sverige",)),
    "Switzerland": ("CH", ("schweiz", "suisse", "svizzera")),
    "Taiwan": ("TW", ()),
    "Thailand": ("TH", ()),
    "Turkey": ("TR", ("türkiye",)),
    "Ukraine": ("UA", ()),
    "United Arab Emirates": ("AE", ("uae",)),
    "United Kingdom": ("GB", ("uk", "u.k.", "great britain", "england", "scotland", "wales")),
    "United States": ("US", ("usa", "u.s.", "u.s.a.", "united states of america", "us")),
    "Vietnam": ("VN", ()),
}  # fmt: skip

_EUROPE = frozenset({
    "Austria", "Belgium", "Bulgaria", "Croatia", "Cyprus", "Czechia", "Denmark", "Estonia",
    "Finland", "France", "Germany", "Greece", "Hungary", "Iceland", "Ireland", "Italy", "Latvia",
    "Lithuania", "Luxembourg", "Malta", "Netherlands", "Norway", "Poland", "Portugal", "Romania",
    "Serbia", "Slovakia", "Slovenia", "Spain", "Sweden", "Switzerland", "Ukraine",
    "United Kingdom",
})  # fmt: skip
_ASIA_PACIFIC = frozenset({
    "Australia", "Bangladesh", "China", "Hong Kong", "India", "Indonesia", "Japan", "Malaysia",
    "Nepal", "New Zealand", "Pakistan", "Philippines", "Singapore", "South Korea", "Sri Lanka",
    "Taiwan", "Thailand", "Vietnam",
})  # fmt: skip

# Region -> (other spellings, countries).
_REGIONS: dict[str, tuple[tuple[str, ...], frozenset[str]]] = {
    "Europe": (("eu", "european union", "emea"), _EUROPE),
    "Asia Pacific": (("apac", "asia"), _ASIA_PACIFIC),
    "Latin America": (
        ("latam", "south america"),
        frozenset({"Argentina", "Brazil", "Chile", "Colombia", "Costa Rica", "Mexico", "Peru"}),
    ),
    "North America": ((), frozenset({"Canada", "United States"})),
    "Middle East": ((), frozenset({"Israel", "Saudi Arabia", "United Arab Emirates"})),
    "Africa": (
        (),
        frozenset({"Egypt", "Ghana", "Kenya", "Morocco", "Nigeria", "South Africa"}),
    ),
}

# Canonical city -> (country, other spellings).
_CITIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "Bengaluru": ("India", ("bangalore", "bangaluru", "banglore")),
    "Mumbai": ("India", ("bombay", "navi mumbai")),
    "Delhi": ("India", ("new delhi", "delhi ncr", "ncr")),
    "Gurugram": ("India", ("gurgaon",)),
    "Noida": ("India", ("greater noida",)),
    "Hyderabad": ("India", ()),
    "Chennai": ("India", ("madras",)),
    "Pune": ("India", ()),
    "Kolkata": ("India", ("calcutta",)),
    "Ahmedabad": ("India", ()),
    "Jaipur": ("India", ()),
    "Kochi": ("India", ("cochin",)),
    "Thiruvananthapuram": ("India", ("trivandrum",)),
    "Coimbatore": ("India", ()),
    "Indore": ("India", ()),
    "Chandigarh": ("India", ()),
    "Lucknow": ("India", ()),
    "Bhubaneswar": ("India", ()),
    "Nagpur": ("India", ()),
    "Surat": ("India", ()),
    "Visakhapatnam": ("India", ("vizag",)),
    "Mysuru": ("India", ("mysore",)),
    "Faridabad": ("India", ()),
    "Ghaziabad": ("India", ()),
    "Vadodara": ("India", ("baroda",)),
    "Gandhinagar": ("India", ("gift city",)),
    "Nashik": ("India", ("nasik",)),
    "Bhopal": ("India", ()),
    "Goa": ("India", ()),
    "Mangaluru": ("India", ("mangalore",)),
    "Vijayawada": ("India", ("vijaywada",)),
    "Madurai": ("India", ()),
    "Patna": ("India", ()),
    "Mohali": ("India", ()),
    "Guwahati": ("India", ()),
    "Dehradun": ("India", ()),
    "Kanpur": ("India", ()),
    "Ludhiana": ("India", ()),
    "London": ("United Kingdom", ()),
    "Edinburgh": ("United Kingdom", ()),
    "Glasgow": ("United Kingdom", ()),
    "Manchester": ("United Kingdom", ()),
    "Liverpool": ("United Kingdom", ()),
    "Nottingham": ("United Kingdom", ()),
    "Bristol": ("United Kingdom", ()),
    "Leeds": ("United Kingdom", ()),
    "Berlin": ("Germany", ()),
    "Munich": ("Germany", ("münchen", "muenchen")),
    "Hamburg": ("Germany", ()),
    "Frankfurt": ("Germany", ("frankfurt am main",)),
    "Cologne": ("Germany", ("köln", "koeln")),
    "Stuttgart": ("Germany", ()),
    "Düsseldorf": ("Germany", ("dusseldorf", "duesseldorf")),
    "Leipzig": ("Germany", ()),
    "Bonn": ("Germany", ()),
    "Mannheim": ("Germany", ()),
    "Karlsruhe": ("Germany", ()),
    "Dresden": ("Germany", ()),
    "Dortmund": ("Germany", ()),
    "Hanover": ("Germany", ("hannover",)),
    "Nuremberg": ("Germany", ("nürnberg",)),
    "Paris": ("France", ()),
    "Lyon": ("France", ()),
    "Toulouse": ("France", ()),
    "Marseille": ("France", ()),
    "Bordeaux": ("France", ()),
    "Lille": ("France", ()),
    "Nantes": ("France", ()),
    "Strasbourg": ("France", ()),
    "Amsterdam": ("Netherlands", ()),
    "Rotterdam": ("Netherlands", ()),
    "Utrecht": ("Netherlands", ()),
    "Eindhoven": ("Netherlands", ()),
    "The Hague": ("Netherlands", ("den haag",)),
    "Delft": ("Netherlands", ()),
    "Zurich": ("Switzerland", ("zürich", "zuerich")),
    "Geneva": ("Switzerland", ("genève", "genf")),
    "Basel": ("Switzerland", ()),
    "Lausanne": ("Switzerland", ()),
    "Bern": ("Switzerland", ()),
    "Vienna": ("Austria", ("wien",)),
    "Brussels": ("Belgium", ("bruxelles", "brussel")),
    "Copenhagen": ("Denmark", ("københavn",)),
    "Stockholm": ("Sweden", ()),
    "Gothenburg": ("Sweden", ("göteborg",)),
    "Oslo": ("Norway", ()),
    "Helsinki": ("Finland", ()),
    "Dublin": ("Ireland", ()),
    "Madrid": ("Spain", ()),
    "Barcelona": ("Spain", ()),
    "Lisbon": ("Portugal", ("lisboa",)),
    "Porto": ("Portugal", ()),
    "Milan": ("Italy", ("milano",)),
    "Rome": ("Italy", ("roma",)),
    "Warsaw": ("Poland", ("warszawa",)),
    "Krakow": ("Poland", ("kraków",)),
    "Prague": ("Czechia", ("praha",)),
    "Budapest": ("Hungary", ()),
    "Bucharest": ("Romania", ()),
    "Athens": ("Greece", ()),
    "Tallinn": ("Estonia", ()),
    "Istanbul": ("Turkey", ()),
    "Tel Aviv": ("Israel", ()),
    "Dubai": ("United Arab Emirates", ()),
    "Abu Dhabi": ("United Arab Emirates", ()),
    "Riyadh": ("Saudi Arabia", ()),
    "Tokyo": ("Japan", ()),
    "Seoul": ("South Korea", ()),
    "Shanghai": ("China", ()),
    "Beijing": ("China", ()),
    "Sydney": ("Australia", ()),
    "Melbourne": ("Australia", ()),
    "Brisbane": ("Australia", ()),
    "Auckland": ("New Zealand", ()),
    "Toronto": ("Canada", ()),
    "Vancouver": ("Canada", ()),
    "Montreal": ("Canada", ("montréal",)),
    "New York": ("United States", ("new york city", "nyc")),
    "San Francisco": ("United States", ("sf bay area",)),
    "Los Angeles": ("United States", ()),
    "Seattle": ("United States", ()),
    "Boston": ("United States", ()),
    "Chicago": ("United States", ()),
    "Austin": ("United States", ()),
    "São Paulo": ("Brazil", ("sao paulo",)),
    "Mexico City": ("Mexico", ()),
    "Buenos Aires": ("Argentina", ()),
    "Lagos": ("Nigeria", ()),
    "Nairobi": ("Kenya", ()),
    "Cape Town": ("South Africa", ()),
    "Johannesburg": ("South Africa", ()),
}  # fmt: skip

# Cities that "Delhi NCR" stands for.
_NCR = ("Delhi", "Gurugram", "Noida", "Faridabad", "Ghaziabad")

# Indian states -> (other spellings, cities listed above).
_INDIAN_STATES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "Andhra Pradesh": ((), ("Visakhapatnam", "Vijayawada")),
    "Assam": ((), ("Guwahati",)),
    "Bihar": ((), ("Patna",)),
    "Chandigarh": ((), ("Chandigarh",)),
    "Delhi": ((), ("Delhi",)),
    "Goa": ((), ("Goa",)),
    "Gujarat": ((), ("Ahmedabad", "Surat", "Vadodara", "Gandhinagar")),
    "Haryana": ((), ("Gurugram", "Faridabad")),
    "Karnataka": ((), ("Bengaluru", "Mysuru", "Mangaluru")),
    "Kerala": ((), ("Kochi", "Thiruvananthapuram")),
    "Madhya Pradesh": ((), ("Indore", "Bhopal")),
    "Maharashtra": ((), ("Mumbai", "Pune", "Nagpur", "Nashik")),
    "Odisha": (("orissa",), ("Bhubaneswar",)),
    "Punjab": ((), ("Mohali", "Ludhiana")),
    "Rajasthan": ((), ("Jaipur",)),
    "Tamil Nadu": (("tamilnadu",), ("Chennai", "Coimbatore", "Madurai")),
    "Telangana": ((), ("Hyderabad",)),
    "Uttar Pradesh": ((), ("Noida", "Ghaziabad", "Lucknow", "Kanpur")),
    "Uttarakhand": ((), ("Dehradun",)),
    "West Bengal": ((), ("Kolkata",)),
}

_COUNTRY_BY_ALIAS = {
    alias.lower(): name
    for name, (_, aliases) in _COUNTRIES.items()
    for alias in (name, *aliases)
}  # fmt: skip
_REGION_BY_ALIAS = {
    alias.lower(): name for name, (aliases, _) in _REGIONS.items() for alias in (name, *aliases)
}
_CITY_BY_ALIAS = {
    alias.lower(): name for name, (_, aliases) in _CITIES.items() for alias in (name, *aliases)
}
_STATE_BY_ALIAS = {
    alias.lower(): name
    for name, (aliases, _) in _INDIAN_STATES.items()
    for alias in (name, *aliases)
}
_STATE_OF_CITY = {city: state for state, (_, cities) in _INDIAN_STATES.items() for city in cities}
# Punjab is also a province of Pakistan, so alone it does not name a country.
_AMBIGUOUS_STATES = {"Punjab"}


def _words(names: Iterable[str]) -> re.Pattern[str]:
    ordered = sorted(names, key=len, reverse=True)
    return re.compile(rf"(?<!\w)({'|'.join(map(re.escape, ordered))})(?!\w)", re.I)


_INDIAN_CITY = _words(a for a, name in _CITY_BY_ALIAS.items() if _CITIES[name][0] == "India")
_INDIAN_STATE = _words(_STATE_BY_ALIAS)
_BY_CODE = {code: name for name, (code, _) in _COUNTRIES.items()}

# State codes shared with a country (CA, DE, IN) are left out.
_US_STATE = re.compile(
    r",\s*(AL|AK|AZ|AR|CO|CT|DC|FL|GA|HI|IA|ID|IL|KS|KY|LA|MA|MD|ME|MI|MN|MO|MS|MT|NC|ND|NE|NH|"
    r"NJ|NM|NV|NY|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VA|VT|WA|WI|WV|WY)\b(?:\s+\d{5})?\s*$"
)
# "Ypenburg, NL". Codes of US states are handled above; the ambiguous ones stay unknown.
_COUNTRY_CODE = re.compile(r",\s*(?!CA\b|DE\b|IN\b)([A-Z]{2})$")
_FLAGS = re.compile("[\U0001f1e6-\U0001f1ff]")
_WORLDWIDE = re.compile(
    r"\b(world\s?wide|anywhere( in the world)?|global(ly)?|international)\b", re.I
)
_REMOTE_WORDS = re.compile(
    r"\b(100%|fully|remote|home\s?office|work from home|wfh|hybrid|on-?site|job|jobs|only)\b", re.I
)
_UNKNOWN = re.compile(r"(not specified|unspecified|unknown|n/?a|none|tbd|various|multiple)", re.I)
_OFFICE = re.compile(r"\s+(hq|headquarters?|office)\b", re.I)
_SEPARATOR = re.compile(r"\s*[,;/|()]\s*|\s+[-–]\s+|\s+or\s+|\s+and\s+", re.I)


@dataclass(frozen=True)
class Location:
    """A normalised location.

    ``text`` is None when the source does not state one. ``countries`` lists where the
    job is open to candidates; a region such as "Europe" is expanded.
    """

    text: str | None
    countries: tuple[str, ...] = ()
    # Indian cities and states that the text names, for filters and statistics.
    cities: tuple[str, ...] = ()
    states: tuple[str, ...] = ()


@dataclass(frozen=True)
class Place:
    """A place that somebody searches for."""

    name: str
    countries: frozenset[str]
    city_names: tuple[str, ...] = ()

    @property
    def is_city(self) -> bool:
        return bool(self.city_names)


def country_code(name: str) -> str | None:
    return _COUNTRIES[name][0] if name in _COUNTRIES else None


def country_name(value: str) -> str | None:
    """Canonical country name for a name, alias or two-letter ISO code."""
    value = value.strip()
    return _COUNTRY_BY_ALIAS.get(value.lower()) or _BY_CODE.get(value.upper())


def is_region(value: str) -> bool:
    return value.lower() in _REGION_BY_ALIAS


def normalise_location(raw: str | None, countries: list[str] | None = None) -> Location:
    """Clean a location and derive its countries, and its Indian cities and states.

    ``countries`` are those that the source states explicitly. They win over anything
    read from the text.
    """
    found = _country_and_text(raw, countries)
    # "Bengaluru, India; New York, United States" names a country for each place.
    groups = [part for part in re.split(r"\s*[;|]\s*", raw or "") if part.strip()]
    if len(groups) > 1 and not countries:
        each = [_country_and_text(group, None).countries for group in groups]
        found = Location(found.text, tuple(dict.fromkeys(name for one in each for name in one)))
    cities, states = indian_places(raw or "")
    # "London, Ontario, Canada" shows that a city name alone proves little; a stated
    # country that is not India therefore wins over the name of an Indian city.
    if (cities or set(states) - _AMBIGUOUS_STATES) and not found.countries:
        found = Location(found.text, ("India",))
    if "India" not in found.countries:
        return found
    return Location(found.text, found.countries, cities, states)


def indian_places(text: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Indian cities and states named in a location, in canonical spelling."""
    cities = tuple(dict.fromkeys(_CITY_BY_ALIAS[m.lower()] for m in _INDIAN_CITY.findall(text)))
    named = [_STATE_BY_ALIAS[m.lower()] for m in _INDIAN_STATE.findall(text)]
    states = dict.fromkeys([*named, *(_STATE_OF_CITY[city] for city in cities)])
    return cities, tuple(states)


def _country_and_text(raw: str | None, countries: list[str] | None = None) -> Location:
    stated = tuple(
        dict.fromkeys(country_name(c) or c.replace(",", "").strip() for c in countries or [] if c)
    )
    text = re.sub(r"\s+", " ", _FLAGS.sub(" ", raw or ""))
    text = _OFFICE.sub("", text).strip(" ,;-")
    if not text or _UNKNOWN.fullmatch(text):
        return Location(_summary(stated), stated)
    if _WORLDWIDE.search(text) and not stated:
        return Location(WORLDWIDE)
    # "Remote - Germany" names a place, while "Remote" alone does not.
    without_mode = re.sub(r"\s+", " ", _REMOTE_WORDS.sub(" ", text)).strip(" ,;:-–()")
    if not without_mode:
        return Location(_summary(stated), stated)
    if _REMOTE_WORDS.search(text):
        text = without_mode

    parts = [part for part in _SEPARATOR.split(text) if part]
    found = [_COUNTRY_BY_ALIAS[p.lower()] for p in parts if p.lower() in _COUNTRY_BY_ALIAS]
    country_only = len(parts) == 1 and bool(found)
    for part in parts:
        if region := _REGION_BY_ALIAS.get(part.lower()):
            found += sorted(_REGIONS[region][1])
    cities = [_CITY_BY_ALIAS[p.lower()] for p in parts if p.lower() in _CITY_BY_ALIAS]
    if not found and _US_STATE.search(text):
        found = ["United States"]
    elif not found and (code := _COUNTRY_CODE.search(text)) and code[1] in _BY_CODE:
        found = [_BY_CODE[code[1]]]
    derived = stated or tuple(dict.fromkeys(found or [_CITIES[city][0] for city in cities]))
    if len(parts) == 1 and cities and len(derived) == 1:
        text = f"{cities[0]}, {derived[0]}"
    elif country_only:
        text = found[0]
    else:
        for part, city in ((p, _CITY_BY_ALIAS.get(p.lower())) for p in parts):
            if city and city.lower() != part.lower():
                text = text.replace(part, city)
    return Location(text[:200], derived)


def _summary(countries: tuple[str, ...]) -> str | None:
    if not countries:
        return None
    if len(countries) <= 3:
        return ", ".join(countries)
    return f"{', '.join(countries[:3])} and {len(countries) - 3} more"


def find_place(text: str) -> Place | None:
    """The place named by a filter value, e.g. "Bangalore", "Kerala", "UK" or "Europe"."""
    key = text.strip().lower()
    if key == "delhi ncr" or key == "ncr":
        names = [n for c in _NCR for n in (c, *_CITIES[c][1])]
        return Place("Delhi NCR", frozenset({"India"}), tuple(names))
    if city := _CITY_BY_ALIAS.get(key):
        home, aliases = _CITIES[city]
        return Place(city, frozenset({home}), (city, *aliases))
    if country := _COUNTRY_BY_ALIAS.get(key):
        return Place(country, frozenset({country}))
    if region := _REGION_BY_ALIAS.get(key):
        return Place(region, _REGIONS[region][1])
    if state := _STATE_BY_ALIAS.get(key):
        spellings, cities = _INDIAN_STATES[state]
        names = [state, *spellings, *(n for c in cities for n in (c, *_CITIES[c][1]))]
        return Place(state, frozenset({"India"}), tuple(names))
    return None


def place_in_query(query: str) -> tuple[Place, str] | None:
    """The most specific known place in a sentence, with the words that name it."""
    for aliases in (_CITY_BY_ALIAS, _STATE_BY_ALIAS, _COUNTRY_BY_ALIAS, _REGION_BY_ALIAS):
        for alias in sorted(aliases, key=len, reverse=True):
            # "us" and "eu" are also ordinary words or fragments when in lower case.
            flags = 0 if len(alias) == 2 else re.I
            pattern = alias.upper() if len(alias) == 2 else alias
            if match := re.search(rf"(?<!\w){re.escape(pattern)}(?!\w)", query, flags):
                place = find_place(alias)
                if place:
                    return place, match.group()
    return None


def countries_of(places: tuple[str, ...]) -> frozenset[str]:
    """Countries covered by a list of preferred places; unknown places are ignored."""
    found: set[str] = set()
    for text in places:
        for part in [text, *_SEPARATOR.split(text)]:
            if place := find_place(part):
                found |= place.countries
    return frozenset(found)
