"""Shared vocabulary for experience, education and employment type."""

import re
from typing import Literal

ExperienceLevel = Literal["intern", "entry", "mid", "senior", "lead"]
EducationLevel = Literal["none", "diploma", "bachelor", "master", "phd"]
EmploymentType = Literal["full_time", "part_time", "contract", "internship", "temporary"]
RemoteStatus = Literal["remote", "hybrid", "onsite"]

EXPERIENCE_ORDER: dict[str, int] = {"intern": 0, "entry": 1, "mid": 2, "senior": 3, "lead": 4}
EDUCATION_ORDER: dict[str, int] = {
    "none": 0, "diploma": 1, "bachelor": 2, "master": 3, "phd": 4,
}  # fmt: skip

# Checked from the top: the most senior signal wins, except for internships.
_LEVEL_PATTERNS: list[tuple[ExperienceLevel, re.Pattern[str]]] = [
    ("intern", re.compile(r"\b(intern(ship)?s?|trainee|working student|werkstudent)\b", re.I)),
    ("lead", re.compile(r"\b(lead|principal|staff|head of|director|architect)\b", re.I)),
    ("senior", re.compile(r"\b(senior|sr\.?)(?!\w)", re.I)),
    (
        "entry",
        re.compile(
            r"\b(entry[- ]level|junior|jr\.?|graduate|fresher|freshers|associate)(?!\w)", re.I
        ),
    ),
    ("mid", re.compile(r"\b(mid[- ]level|intermediate|mid[- ]senior)\b", re.I)),
]

_EMPLOYMENT_PATTERNS: list[tuple[EmploymentType, re.Pattern[str]]] = [
    ("internship", re.compile(r"\b(intern(ship)?s?|working student|werkstudent)\b", re.I)),
    ("part_time", re.compile(r"\bpart[- ]?_?time\b", re.I)),
    ("contract", re.compile(r"\b(contract(or)?|freelance|consultant basis)\b", re.I)),
    ("temporary", re.compile(r"\b(temporary|temp|seasonal)\b", re.I)),
    ("full_time", re.compile(r"\b(full[- ]?_?time|permanent)\b", re.I)),
]

_REMOTE_PATTERNS: list[tuple[RemoteStatus, re.Pattern[str]]] = [
    ("hybrid", re.compile(r"\bhybrid\b", re.I)),
    ("remote", re.compile(r"\b(remote|work from home|wfh|home\s?office|anywhere)\b", re.I)),
    ("onsite", re.compile(r"\b(on-?\s?site|in[- ]office)\b", re.I)),
]

_EDUCATION_PATTERNS: list[tuple[EducationLevel, re.Pattern[str]]] = [
    ("phd", re.compile(r"\b(ph\.?\s?d|doctorate|doctoral|d\.phil)(?!\w)", re.I)),
    (
        "master",
        re.compile(
            r"\b(master'?s?( degree| of)?|m\.?\s?tech|m\.?sc|mba|mca|m\.?eng|m\.s\.?|"
            r"post[- ]?graduate)(?!\w)|\bMS\b(?! (excel|office|word|sql))",
            re.I,
        ),
    ),
    (
        "bachelor",
        re.compile(
            r"\b(bachelor'?s?( degree| of)?|b\.?\s?tech|b\.?sc|bca|bba|b\.?com|b\.?eng|b\.e\.?|"
            r"b\.s\.?|b\.a\.?|undergraduate degree|university degree)(?!\w)",
            re.I,
        ),
    ),
    ("diploma", re.compile(r"\b(diploma|associate'?s? degree|polytechnic)\b", re.I)),
]


def detect_level(text: str) -> ExperienceLevel | None:
    return next((level for level, pattern in _LEVEL_PATTERNS if pattern.search(text)), None)


def detect_employment_type(text: str) -> EmploymentType | None:
    return next((kind for kind, pattern in _EMPLOYMENT_PATTERNS if pattern.search(text)), None)


def detect_remote_status(text: str) -> RemoteStatus | None:
    """Work mode named in a title or location. None when it is not mentioned."""
    return next((mode for mode, pattern in _REMOTE_PATTERNS if pattern.search(text)), None)


def education_levels_in(text: str) -> list[EducationLevel]:
    """All education levels mentioned, highest first."""
    return [level for level, pattern in _EDUCATION_PATTERNS if pattern.search(text)]


def level_from_years(years: float) -> ExperienceLevel:
    if years < 2:
        return "entry"
    if years < 5:
        return "mid"
    if years < 9:
        return "senior"
    return "lead"
