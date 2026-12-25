"""Split candidates and jobs into the passages that are embedded and cited."""

from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.models import CandidateProfile, Job

# MiniLM reads at most 256 word pieces, roughly 1000 characters of English.
_splitter = RecursiveCharacterTextSplitter(
    chunk_size=700, chunk_overlap=80, separators=["\n\n", "\n", ". ", " ", ""]
)


@dataclass(frozen=True)
class Passage:
    section: str
    text: str


def job_passages(job: Job) -> list[Passage]:
    overview = f"{job.title}. {job.category}."
    if job.required_skills:
        overview += f" Required skills: {', '.join(job.required_skills)}."
    if job.preferred_skills:
        overview += f" Preferred skills: {', '.join(job.preferred_skills)}."
    # The title gives each description passage the context it loses by being split.
    body = [Passage("description", f"{job.title}: {t}") for t in _split(job.description)]
    return [Passage("overview", overview), *body]


def job_keyword_text(job: Job) -> str:
    """Text for keyword search; repetition weights the title and skills."""
    skills = " ".join([*job.required_skills, *job.preferred_skills])
    return " ".join(
        [job.title, job.title, job.title, skills, skills, job.category, job.description]
    )


def candidate_passages(profile: CandidateProfile) -> list[Passage]:
    passages: list[Passage] = []

    def add(section: str, text: str) -> None:
        passages.extend(Passage(section, part) for part in _split(text))

    add("summary", ". ".join(part for part in (profile.headline, profile.summary) if part))
    if profile.preferred_roles:
        add("target roles", f"Looking for roles as {', '.join(profile.preferred_roles)}")
    if profile.skills:
        add("skills", f"Skills: {', '.join(profile.skills)}")
    for job in profile.experience:
        heading = " at ".join(part for part in (job["title"], job["company"]) if part)
        add("experience", "\n".join(p for p in (heading, job["description"]) if p))
    for project in profile.projects:
        add("projects", "\n".join(p for p in (project["name"], project["description"]) if p))
    for item in profile.education:
        add("education", ", ".join(p for p in (item["degree"], item["institution"]) if p))
    if profile.certifications:
        add("certifications", f"Certifications: {'; '.join(profile.certifications)}")
    return passages


def _split(text: str) -> list[str]:
    return [part.strip() for part in _splitter.split_text(text) if part.strip()]
