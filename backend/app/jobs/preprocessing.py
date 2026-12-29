"""Clean job postings and fill in the fields that they leave out."""

import re
from html import unescape
from html.parser import HTMLParser

from app.models import Job
from app.schemas.jobs import JobCreate
from app.utils.levels import (
    EDUCATION_ORDER,
    EducationLevel,
    detect_employment_type,
    detect_level,
    detect_remote_status,
    education_levels_in,
    is_graduate_program,
    level_from_years,
)
from app.utils.places import normalise_location
from app.utils.skills import category_of, extract_skills, normalize_skills
from app.utils.text import clean_text, split_sentences, stable_hash

_PREFERRED = re.compile(
    r"\b(nice[- ]to[- ]have|preferred|bonus|a plus|good to have|desirable|ideally|advantage)\b",
    re.I,
)
_REQUIRED = re.compile(r"\b(requirements?|required|must[- ]have|you have|qualifications)\b", re.I)
_YEARS_RANGE = re.compile(r"\b(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)", re.I)
_YEARS_MIN = re.compile(r"\b(\d{1,2})\s*\+?\s*(?:years?|yrs?)(?=[^.\n]{0,60}\bexperience\b)", re.I)
_FULLY_REMOTE = re.compile(r"\b(fully remote|100% remote|remote[- ]first)\b", re.I)

# First match wins, so specific disciplines come before "engineer"/"developer".
_CATEGORIES: list[tuple[str, re.Pattern[str]]] = [
    (name, re.compile(pattern, re.I))
    for name, pattern in (
        ("AI & Machine Learning", r"\b(ai|ml|machine learning|nlp|computer vision|deep learning|llm|genai|mlops)\b"),
        ("Data Engineering", r"\b(data engineer\w*|etl|data platform|data architect|analytics engineer|database)\b"),
        ("Data Science", r"\b(data scien\w+|statistician|quantitative)\b"),
        ("Security", r"\b(security|penetration|soc analyst|infosec)\b"),
        ("Quality Assurance", r"\b(qa|quality assurance|test(er|ing)?|sdet)\b"),
        ("Cloud & DevOps", r"\b(devops|cloud|sre|site reliability|platform engineer|infrastructure|systems? admin\w*|network)\b"),
        ("Mobile", r"\b(android|ios|mobile|flutter|react native)\b"),
        ("Design", r"\b(design(er)?|ux|ui)\b"),
        ("Product & Management", r"\b(product (manager|owner|analyst|lead)|(head|director|vp) of product|program manager|project manager|scrum master|business analyst)\b"),
        ("Analytics", r"\b(analyst|analytics|bi|business intelligence)\b"),
        ("Healthcare", r"\b(nurse|nursing|physician|clinical|medical|pharma\w*|therapist|caregiver)\b"),
        ("Sales", r"\b(sales|account (executive|manager)|business development|vertrieb\w*)\b"),
        ("Engineering & Trades", r"\b((mechanical|electrical|civil|chemical|manufacturing|hardware|process|structural|industrial|propulsion|aerospace|automotive|electronics|field service) (design |systems? )?engineer\w*|\w*ing[eé]nieur\w*|\w*techniker\w*|electrician|mechanic)\b"),
        ("Software Engineering", r"\b(engineer|developer|programmer|software|full[- ]?stack|front[- ]?end|back[- ]?end|architect|entwickler\w*)\b"),
        ("Marketing & Content", r"\b(marketing|seo|content|copywriter|writer|editor|social media|communications?|brand)\b"),
        ("Finance & Accounting", r"\b(financ\w+|accountant|accounting|controller|controlling|audit\w*|tax|payroll|buchhalt\w*)\b"),
        ("Human Resources", r"\b(hr|human resources|recruit\w+|talent|people (partner|operations))\b"),
        ("Customer Support", r"\b(customer (support|service|success|care|experience)|support (agent|specialist)|kundenservice|help ?desk)\b"),
        ("Operations", r"\b(operations?|logistics|supply chain|warehouse|procurement|office manager|assistant)\b"),
        ("Legal", r"\b(legal|lawyer|attorney|counsel|compliance|paralegal)\b"),
        ("Education", r"\b(teacher|tutor|instructor|lecturer|professor)\b"),
    )
]  # fmt: skip


def classify_category(title: str) -> str:
    return next((name for name, pattern in _CATEGORIES if pattern.search(title)), "Other")


def split_skills(description: str) -> tuple[list[str], list[str]]:
    """Separate skills into required and preferred using the wording around them."""
    required: list[str] = []
    preferred: list[str] = []
    in_preferred_block = False
    for sentence in split_sentences(description):
        is_heading = len(sentence.split()) <= 6
        if _PREFERRED.search(sentence):
            target = preferred
            in_preferred_block = is_heading
        else:
            if is_heading and _REQUIRED.search(sentence):
                in_preferred_block = False
            target = preferred if in_preferred_block else required
        target += extract_skills(sentence)
    required = [s for s in normalize_skills(required) if category_of(s) != "Soft Skills"]
    preferred = [
        s
        for s in normalize_skills(preferred)
        if category_of(s) != "Soft Skills" and s not in required
    ]
    return required[:20], preferred[:20]


def extract_years(text: str) -> tuple[float | None, float | None]:
    if match := _YEARS_RANGE.search(text):
        low, high = float(match.group(1)), float(match.group(2))
        if low <= high <= 30:
            return low, high
    if (match := _YEARS_MIN.search(text)) and int(match.group(1)) <= 30:
        return float(match.group(1)), None
    return None, None


def build_job(data: JobCreate, *, source: str, owner_id: int | None = None) -> Job:
    description = clean_text(data.description)
    required = normalize_skills(data.required_skills)
    preferred = normalize_skills(data.preferred_skills)
    if not required and not preferred:
        required, preferred = split_skills(description)
    preferred = [skill for skill in preferred if skill not in required]

    min_years, max_years = data.min_years, data.max_years
    if min_years is None and max_years is None:
        min_years, max_years = extract_years(description)
    elif min_years is None:
        min_years = 0

    level = data.experience_level or detect_level(data.title)
    if level is None and min_years is not None:
        level = level_from_years(min_years)

    remote_status = data.remote_status
    if remote_status is None and data.is_remote:
        remote_status = "remote"
    if remote_status is None and data.is_remote is None:
        remote_status = detect_remote_status(data.location)
        if remote_status is None and _FULLY_REMOTE.search(description):
            remote_status = "remote"
    # Keeps the text as entered; only the countries are derived.
    countries = normalise_location(data.location).countries

    job = Job(
        owner_id=owner_id,
        title=data.title,
        company=data.company,
        location=data.location,
        country=", ".join(countries) or None,
        remote_status=remote_status,
        category=data.category or classify_category(data.title),
        description=description,
        required_skills=required,
        preferred_skills=preferred,
        min_years=min_years,
        max_years=max_years,
        experience_level=level,
        education_level=education_level_in(data.education_requirement or description),
        education_requirement=data.education_requirement,
        employment_type=data.employment_type
        or detect_employment_type(data.title)
        or detect_employment_type(description),
        source_name=source,
        source_url=data.source_url,
        original_application_url=data.source_url,
        is_graduate_program=is_graduate_program(data.title),
        link_failures=0,
        rules_version=0,
    )
    job.content_hash = content_hash(
        job.title, job.company, job.location, description, required, preferred, job.category
    )
    return job


def education_level_in(text: str) -> EducationLevel:
    """The level asked for: "Bachelor's or Master's degree" asks for the lower of the two."""
    return min(education_levels_in(text), key=EDUCATION_ORDER.__getitem__, default="none")


def content_hash(
    title: str,
    company: str,
    location: str | None,
    description: str,
    required: list[str],
    preferred: list[str],
    category: str,
) -> str:
    """Identifies the content that is embedded and shown. A change triggers re-indexing."""
    return stable_hash([title, company, location, description, required, preferred, category])


class _TextExtractor(HTMLParser):
    _BLOCKS = frozenset({"p", "div", "br", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "tr"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._skipping += 1
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self._skipping = max(0, self._skipping - 1)
        elif tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    """Plain text from a posting's HTML, which some APIs deliver escaped."""
    if "<" not in markup and "&lt;" in markup:
        markup = unescape(markup)
    extractor = _TextExtractor()
    extractor.feed(markup)
    extractor.close()
    return clean_text("".join(extractor.parts))
