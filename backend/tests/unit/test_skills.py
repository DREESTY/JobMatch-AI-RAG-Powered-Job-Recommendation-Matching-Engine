import pytest

from app.utils.skills import (
    CATEGORY_OF,
    IMPLIES,
    RELATED_GROUPS,
    expand_skills,
    extract_skills,
    normalize_skills,
    related_skills,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Used React Native and reactjs", ["React Native", "React"]),
        ("C++ and C# but nothing else", ["C++", "C#"]),
        ("We go to market and rest on weekends, and excel at it", []),
        ("Go to the office", []),
        ("Services in Go and Node.js.", ["Go", "Node.js"]),
        ("Java, not a coffee; JavaScript too", ["Java", "JavaScript"]),
        ("Used Python to build things", ["Python"]),
        ("R&D department, github.com/someone", []),
        ("k8s, postgres and sklearn", ["Kubernetes", "PostgreSQL", "Scikit-learn"]),
    ],
)
def test_extract_skills(text, expected):
    assert extract_skills(text) == expected


def test_normalize_maps_aliases_and_removes_duplicates():
    assert normalize_skills(["golang", "Go", " postgres ", "Zoho", "zoho", ""]) == [
        "Go", "PostgreSQL", "Zoho",
    ]  # fmt: skip


def test_expand_follows_implications_and_remembers_the_source():
    proven = expand_skills(["Next.js"])
    assert proven == {"Next.js": "Next.js", "React": "Next.js", "JavaScript": "Next.js"}


def test_related_skills_are_symmetric_and_exclude_the_skill():
    assert "TensorFlow" in related_skills("PyTorch")
    assert "PyTorch" in related_skills("TensorFlow")
    assert "PyTorch" not in related_skills("PyTorch")


def test_relationships_only_use_known_skills():
    names = {*IMPLIES, *(s for v in IMPLIES.values() for s in v), *set().union(*RELATED_GROUPS)}
    assert names <= CATEGORY_OF.keys()
