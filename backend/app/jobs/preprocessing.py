"""Clean job postings and fill in the fields that they leave out."""

import re
from html import unescape
from html.parser import HTMLParser

from app.models import Job
from app.schemas.jobs import JobCreate
from app.utils.levels import (
    EDUCATION_ORDER,
    detect_employment_type,
    detect_level,
    education_levels_in,
    level_from_years,
)
from app.utils.skills import category_of, extract_skills, normalize_skills
from app.utils.text import clean_text, split_sentences, stable_hash

_PREFERRED = re.compile(
    r"\b(nice[- ]to[- ]have|preferred|bonus|a plus|good to have|desirable|ideally|advantage)\b",
    re.I,
)
_REQUIRED = re.compile(r"\b(requirements?|required|must[- ]have|you have|qualifications)\b", re.I)
_YEARS_RANGE = re.compile(r"\b(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)", re.I)
_YEARS_MIN = re.compile(r"\b(\d{1,2})\s*\+?\s*(?:years?|yrs?)(?=[^.\n]{0,60}\bexperience\b)", re.I)
_REMOTE = re.compile(r"\b(remote|work from home|wfh|anywhere)\b", re.I)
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
        ("Product & Management", r"\b(product (manager|owner|analyst)|program manager|project manager|scrum master|business analyst)\b"),
        ("Analytics", r"\b(analyst|analytics|bi|business intelligence)\b"),
        ("Software Engineering", r"\b(engineer|developer|programmer|software|full[- ]?stack|front[- ]?end|back[- ]?end|architect)\b"),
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


def build_job(
    data: JobCreate, *, source: str, owner_id: int | None = None, is_synthetic: bool = False
) -> Job:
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
    if level is None:
        level = level_from_years(min_years) if min_years is not None else "mid"

    # "Bachelor's or Master's degree" asks for the lower of the two.
    levels = education_levels_in(data.education_requirement or description)
    education_level = min(levels, key=EDUCATION_ORDER.__getitem__, default="none")

    job = Job(
        owner_id=owner_id,
        title=data.title,
        company=data.company,
        location=data.location,
        is_remote=data.is_remote
        if data.is_remote is not None
        else bool(_REMOTE.search(data.location) or _FULLY_REMOTE.search(description)),
        category=data.category or classify_category(data.title),
        description=description,
        required_skills=required,
        preferred_skills=preferred,
        min_years=min_years,
        max_years=max_years,
        experience_level=level,
        education_level=education_level,
        education_requirement=data.education_requirement,
        employment_type=data.employment_type
        or detect_employment_type(data.title)
        or detect_employment_type(description)
        or "full_time",
        source=source,
        source_url=data.source_url,
        is_synthetic=is_synthetic,
    )
    job.content_hash = stable_hash(
        [job.title, job.company, job.location, job.description, required, preferred, job.category]
    )
    return job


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
