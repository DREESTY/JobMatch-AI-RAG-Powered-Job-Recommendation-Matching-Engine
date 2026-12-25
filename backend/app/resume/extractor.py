"""Rule-based extraction of a structured profile from resume text.

Resumes have no standard layout, so this is a best effort: sections are found by
their headings, dated entries by their date ranges and skills by the taxonomy.
Everything is returned for the user to review and correct.
"""

import re
from dataclasses import dataclass, field
from datetime import date

from app.schemas.profile import EducationItem, ExperienceItem, ExtractedProfile, ProjectItem
from app.utils.levels import detect_level, education_levels_in, level_from_years
from app.utils.skills import CATEGORY_OF, extract_skills, normalize_skill, normalize_skills

_HEADINGS: dict[str, tuple[str, ...]] = {
    "summary": (
        "summary", "professional summary", "career summary", "profile", "about me", "about",
        "objective", "career objective", "professional profile", "profile summary",
    ),
    "skills": (
        "skills", "technical skills", "key skills", "core skills", "core competencies",
        "technologies", "tech stack", "skills and tools", "technical expertise",
        "skills and interests", "skills summary", "technical proficiency", "soft skills",
    ),
    "experience": (
        "experience", "work experience", "professional experience", "employment",
        "employment history", "work history", "internships", "internship",
        "internship experience", "relevant experience", "career history",
        "experience and internships",
    ),
    "education": (
        "education", "academic background", "academics", "educational qualifications",
        "academic qualifications", "qualifications", "education and training",
        "academic details", "educational background",
    ),
    "projects": (
        "projects", "personal projects", "academic projects", "key projects",
        "selected projects", "relevant projects", "project experience", "technical projects",
    ),
    "certifications": (
        "certifications", "certificates", "licenses and certifications",
        "courses and certifications", "certifications and courses", "courses", "training",
    ),
    "other": (
        "achievements", "awards", "honors", "honours", "publications", "languages",
        "interests", "hobbies", "references", "volunteering", "volunteer experience",
        "extracurricular activities", "activities", "leadership",
        "positions of responsibility", "declaration", "personal details",
        "awards and achievements",
    ),
}  # fmt: skip
_HEADING_LOOKUP = {name: section for section, names in _HEADINGS.items() for name in names}

_MONTHS = {
    name: number
    for number, name in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"),
        start=1,
    )
}
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_POINT = rf"(?:{_MONTH}\.?,?\s*'?\d{{2,4}}|\d{{1,2}}/\d{{4}}|(?:19|20)\d{{2}})"
_DATE_RANGE = re.compile(
    rf"\(?\b(?P<start>{_POINT})\s*(?:-|–|—|to|until)\s*"
    rf"(?P<end>{_POINT}|present|current|now|ongoing|till date|today)\b\)?",
    re.IGNORECASE,
)
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<![\w/.-])\+?\(?\d[\d\s().-]{7,17}\d(?!\w)")
_URL = re.compile(r"(https?://|www\.|linkedin|github\.com)", re.IGNORECASE)
_STATED_YEARS = re.compile(
    r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)(?:\s+of)?(?:\s+[\w-]+){0,3}\s+experience", re.I
)
_ROLE_WORD = re.compile(
    r"\b(engineer|developer|analyst|scientist|intern|manager|designer|architect|consultant|"
    r"administrator|specialist|lead|tester|researcher|programmer|assistant|associate|trainee|"
    r"director|officer|coordinator|head|owner|master|writer|student|freelancer?|instructor)\b",
    re.IGNORECASE,
)
_INSTITUTION = re.compile(
    r"\b(university|college|institute|school|academy|polytechnic|iit|nit|iiit|bits)\b", re.I
)
_SEPARATOR = re.compile(r"\s+[|–—•-]\s+|\s*\|\s*|\t+|\s+at\s+|\s+@\s+|,\s+")


@dataclass
class ExtractionResult:
    profile: ExtractedProfile
    detected_sections: list[str]
    warnings: list[str] = field(default_factory=list)


def extract_profile(text: str, today: date | None = None) -> ExtractionResult:
    today = today or date.today()
    sections = split_sections(text)
    header = sections.get("header", [])
    experience = _parse_experience(sections.get("experience", []))
    years = _years_of_experience(sections.get("experience", []), today)
    if years == 0 and (stated := _STATED_YEARS.search(text)):
        years = min(float(stated.group(1)), 60)

    skills = normalize_skills([*_listed_skills(sections.get("skills", [])), *extract_skills(text)])
    email = _EMAIL.search(text)
    phone = _PHONE.search(" \n".join(header))
    profile = ExtractedProfile(
        name=_find_name(header),
        email=email.group(0) if email else "",
        phone=phone.group(0).strip()[:40] if phone else "",
        headline=_find_headline(header, experience),
        summary=_join_wrapped(sections.get("summary", []))[:5000],
        skills=[skill for skill in skills if len(skill) <= 60][:150],
        education=_parse_education(sections.get("education", [])),
        experience=experience,
        projects=_parse_projects(sections.get("projects", [])),
        certifications=[
            line.lstrip("- ")[:200] for line in sections.get("certifications", []) if len(line) > 3
        ][:40],
        years_experience=years,
        experience_level=_infer_level(experience, years),
    )
    return ExtractionResult(
        profile=profile,
        detected_sections=[name for name in sections if name not in {"header", "other"}],
        warnings=_warnings(profile),
    )


def split_sections(text: str) -> dict[str, list[str]]:
    """Group non-empty lines under the section heading they appear below."""
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for line in text.split("\n"):
        if not line.strip():
            continue
        section, remainder = _match_heading(line)
        if section:
            current = section
            sections.setdefault(current, [])
            if remainder:
                sections[current].append(remainder)
        else:
            sections[current].append(line)
    return sections


def _match_heading(line: str) -> tuple[str | None, str]:
    def lookup(candidate: str) -> str | None:
        key = re.sub(r"[^a-z ]", "", candidate.lower().replace("&", "and"))
        return _HEADING_LOOKUP.get(" ".join(key.split()))

    if line.startswith("-") or len(line) > 200:
        return None, ""
    if len(line) <= 45 and (section := lookup(line)):
        return section, ""
    # "Skills: Python, SQL" keeps its content on the heading line. Restricted to
    # sections where that style is common: "Languages: Java" is a skills sub-label.
    label, colon, remainder = line.partition(":")
    if colon and lookup(label) in {"skills", "summary", "certifications"}:
        return lookup(label), remainder.strip()
    return None, ""


def _find_name(header: list[str]) -> str:
    for line in header[:5]:
        candidate = _SEPARATOR.split(line)[0].strip()
        words = candidate.split()
        if (
            2 <= len(words) <= 5
            and not re.search(r"[\d@:/]", candidate)
            and not _ROLE_WORD.search(candidate)
            and all(word[0].isupper() for word in words)
        ):
            return candidate.title() if candidate.isupper() else candidate
    return ""


def _find_headline(header: list[str], experience: list[ExperienceItem]) -> str:
    for line in header[:8]:
        if (
            len(line) <= 120
            and _ROLE_WORD.search(line)
            and not _EMAIL.search(line)
            and not _URL.search(line)
        ):
            return line.lstrip("- ")
    return experience[0].title if experience else ""


def _listed_skills(lines: list[str]) -> list[str]:
    skills: list[str] = []
    for line in lines:
        content = line.lstrip("- ")
        label, colon, remainder = content.partition(":")
        if colon and len(label) <= 40:
            content = remainder
        # Split on commas outside parentheses, e.g. "AWS (EC2, S3), Docker".
        for item in re.split(r"[,;|•·]\s*(?![^()]*\))", content):
            item = re.sub(r"\s*\(.*?\)", "", item).strip(" .-")
            if not item:
                continue
            known = normalize_skill(item) in CATEGORY_OF
            # Unknown terms are kept when they look like a skill name, not prose.
            if known or (len(item.split()) <= 3 and 2 <= len(item) <= 30 and "@" not in item):
                skills.append(item)
    return skills


def _parse_experience(lines: list[str]) -> list[ExperienceItem]:
    anchors = [index for index, line in enumerate(lines) if _DATE_RANGE.search(line)]
    if not anchors:
        text = _join_wrapped(lines)
        return [ExperienceItem(description=text[:5000])] if text else []

    # An entry starts at the heading lines directly above its date line.
    starts: list[int] = []
    for anchor in anchors:
        start = anchor
        floor = starts[-1] + 1 if starts else 0
        while start > floor and anchor - start < 2 and _is_entry_heading(lines, start - 1):
            start -= 1
        starts.append(start)

    entries: list[ExperienceItem] = []
    for position, (start, anchor) in enumerate(zip(starts, anchors, strict=True)):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        match = _DATE_RANGE.search(lines[anchor])
        assert match is not None
        heading = lines[start:anchor]
        rest = (lines[anchor][: match.start()] + "  " + lines[anchor][match.end() :]).strip(
            " |,-–—"
        )
        if rest:
            heading.append(re.sub(r"\s{2,}", " | ", rest))
        body = anchor + 1
        # With the date next to only one of title/company, the other is on the next line.
        while body < end and len(_heading_parts(heading)) < 2 and _is_entry_heading(lines, body):
            heading.append(lines[body])
            body += 1
        title, company = _split_title_company(_heading_parts(heading))
        entries.append(
            ExperienceItem(
                title=title[:200],
                company=company[:200],
                period=match.group(0).strip("() ")[:60],
                description=_join_wrapped(lines[body:end])[:5000],
            )
        )
    return entries[:30]


def _is_entry_heading(lines: list[str], index: int) -> bool:
    line = lines[index]
    return (
        not line.startswith("-")
        and len(line) <= 110
        and line[0].isupper()
        and not line.endswith((".", ";", ","))
        and not _DATE_RANGE.search(line)
    )


def _heading_parts(heading: list[str]) -> list[str]:
    return [part.strip() for line in heading for part in _SEPARATOR.split(line) if part.strip()]


def _split_title_company(parts: list[str]) -> tuple[str, str]:
    if not parts:
        return "", ""
    title = next((part for part in parts if _ROLE_WORD.search(part)), parts[0])
    company = next((part for part in parts if part != title), "")
    return title, company


def _join_wrapped(lines: list[str]) -> str:
    """Re-join lines that were only broken by the page width."""
    joined: list[str] = []
    for line in lines:
        if joined and not line.startswith("-") and not joined[-1].endswith((".", ":")):
            joined[-1] += " " + line
        else:
            joined.append(line)
    return "\n".join(joined)


def _parse_point(raw: str, today: date, is_end: bool) -> int | None:
    """Months since year 0, or None if the text is not a plausible date."""
    value = raw.lower().strip()
    if not any(character.isdigit() for character in value):
        return today.year * 12 + today.month
    if slash := re.fullmatch(r"(\d{1,2})/(\d{4})", value):
        month, year = int(slash.group(1)), int(slash.group(2))
    else:
        digits = re.search(r"\d+", value)
        assert digits is not None
        year = int(digits.group(0))
        if year < 100:
            year += 2000 if year <= today.year % 100 + 1 else 1900
        # A bare year is ambiguous; mid-year on both ends avoids inflating durations.
        month = _MONTHS.get(value[:3], 6)
    if not (1 <= month <= 12 and 1950 <= year <= today.year + 1):
        return None
    return year * 12 + month + (1 if is_end and value[:3] in _MONTHS else 0)


def _years_of_experience(lines: list[str], today: date) -> float:
    """Total time covered by dated entries, counting overlapping jobs once."""
    now = today.year * 12 + today.month
    intervals: list[tuple[int, int]] = []
    for line in lines:
        if match := _DATE_RANGE.search(line):
            start = _parse_point(match.group("start"), today, is_end=False)
            end = _parse_point(match.group("end"), today, is_end=True)
            if start is not None and end is not None and min(end, now) > start:
                intervals.append((start, min(end, now)))
    months = 0
    covered_until = 0
    for start, end in sorted(intervals):
        months += max(0, end - max(start, covered_until))
        covered_until = max(covered_until, end)
    return round(min(months / 12, 60), 1)


def _infer_level(experience: list[ExperienceItem], years: float) -> str:
    by_years = level_from_years(years)
    latest_title_level = detect_level(experience[0].title) if experience else None
    # A senior title outranks thin date information, but an internship title does
    # not mean that the candidate is still looking for internships.
    if latest_title_level in {"senior", "lead"} and years >= 3:
        return latest_title_level
    return by_years


def _parse_education(lines: list[str]) -> list[EducationItem]:
    entries: list[EducationItem] = []
    for raw in lines:
        line = raw.lstrip("- ")
        levels = education_levels_in(line)
        institution_match = _INSTITUTION.search(line)
        years = _YEAR.findall(line)
        if not levels and not institution_match:
            if entries and years and not entries[-1].year:
                entries[-1].year = " - ".join(years[-2:])
            continue

        date_free = _DATE_RANGE.sub("", line)
        parts = [part.strip(" ()") for part in _SEPARATOR.split(date_free) if part.strip(" ()")]
        institution = next((part for part in parts if _INSTITUTION.search(part)), "")
        degree = ""
        if levels:
            # Keep "B.Tech, Computer Science" together; drop years and grades.
            degree = ", ".join(
                part
                for part in parts
                if part != institution
                and not _YEAR.fullmatch(part)
                and not re.search(r"\b(c?gpa|percentage|grade)\b|%", part, re.I)
            )
        current = entries[-1] if entries else None
        completes_current = current is not None and (
            (levels and not current.degree)
            or (institution and not current.institution and not levels)
        )
        if completes_current:
            assert current is not None
            current.degree = current.degree or degree[:200]
            current.institution = current.institution or institution[:200]
            if levels:
                current.level = levels[0]
        else:
            entries.append(
                EducationItem(
                    degree=degree[:200],
                    institution=institution[:200],
                    level=levels[0] if levels else "none",
                )
            )
        if years and not entries[-1].year:
            entries[-1].year = " - ".join(years[-2:])
    return entries[:15]


def _parse_projects(lines: list[str]) -> list[ProjectItem]:
    projects: list[ProjectItem] = []
    has_bullets = any(line.startswith("-") for line in lines)
    for line in lines:
        is_name = (
            not line.startswith("-")
            and len(line) <= 110
            and not line.endswith(".")
            and line[0].isupper()
            # In "name + bullets" layouts, prose directly after a bullet is a wrapped line.
            and (has_bullets or not projects or bool(projects[-1].description))
        )
        if is_name:
            name = _DATE_RANGE.sub("", line)
            name, _, tail = name.partition(": ")
            projects.append(ProjectItem(name=name.strip(" |-–")[:200], description=tail.strip()))
        elif projects:
            text = line.lstrip("- ") if line.startswith("-") else line
            joiner = "\n" if line.startswith("-") else " "
            projects[-1].description = (projects[-1].description + joiner + text).strip()[:5000]
        else:
            projects.append(ProjectItem(name="Project", description=line.lstrip("- ")))
    return projects[:30]


def _warnings(profile: ExtractedProfile) -> list[str]:
    warnings = []
    if not profile.skills:
        warnings.append("No skills were recognised. Add them manually to get useful matches.")
    if not profile.experience:
        warnings.append("No work experience section was found.")
    if not profile.education:
        warnings.append("No education section was found.")
    return warnings
