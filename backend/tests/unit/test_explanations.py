from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.llm.client import ClientWithBackup, LangChainClient, LLMError, build_llm_client
from app.models import CandidateProfile, Job
from app.rag.embeddings import build_embedding_service
from app.rag.rag_pipeline import explain_match, find_evidence, rule_based_explanation
from app.rag.ranking import CandidateFeatures, SemanticSignals, score_match
from app.rag.vector_store import IndexedPassage
from app.schemas.matching import ExplanationContent
from app.schemas.ranking import RankingWeights


@pytest.fixture
def profile():
    return CandidateProfile(
        headline="Data Analyst",
        summary="Reach me at priya@example.com or +91 98765 43210.",
        phone="+91 98765 43210",
        skills=["Python", "SQL", "Docker"],
        experience=[
            {
                "title": "Data Analyst",
                "company": "Acme Retail",
                "period": "2023 - 2024",
                "description": "- Wrote SQL queries to reconcile sales data from three systems.",
            }
        ],
        projects=[],
        education=[],
        certifications=[],
        years_experience=2,
        experience_level="mid",
        preferred_locations=[],
        open_to_remote=True,
    )


@pytest.fixture
def job():
    return Job(
        title="Analytics Engineer",
        company="Beta",
        location="Pune",
        description="You will write SQL queries to reconcile sales data every day.",
        required_skills=["SQL", "Docker", "Kubernetes"],
        preferred_skills=["Tableau"],
        min_years=4,
        max_years=None,
        experience_level="mid",
        education_level="bachelor",
        education_requirement="Bachelor's degree",
    )


@pytest.fixture
def match(profile, job):
    features = CandidateFeatures.from_profile(profile)
    return score_match(features, job, SemanticSignals(0.4, 0.5, 0.5), RankingWeights())


class FakeLLM:
    model_name = "fake-model"

    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.prompts = answer, error, []

    def generate(self, prompt, schema):
        self.prompts.append(prompt.to_string())
        if self.error:
            raise self.error
        return self.answer, self.model_name


def content(**overrides) -> ExplanationContent:
    return ExplanationContent(
        **{
            "summary": "You fit parts of this role.",
            "strengths": ["You wrote SQL queries at Acme Retail."],
            "concerns": ["Kubernetes is not mentioned in your resume."],
            "suggestions": ["Show how you used Docker."],
            "evidence": [],
            **overrides,
        }
    )


def test_evidence_pairs_similar_statements(settings):
    evidence = find_evidence(
        [
            (
                "experience",
                "Wrote SQL queries to reconcile sales data.\nWatered the office plants.",
            ),
            ("skills", "Skills: SQL queries to reconcile sales data"),
        ],
        [
            IndexedPassage(1, "overview", "Analyst. Required skills: SQL"),
            IndexedPassage(1, "description", "Analyst: Write SQL queries to reconcile sales data."),
        ],
        build_embedding_service(settings),
    )
    assert len(evidence) == 1
    assert evidence[0].resume_text == "Wrote SQL queries to reconcile sales data."
    assert evidence[0].job_text == "Write SQL queries to reconcile sales data."
    assert evidence[0].resume_section == "experience"


def test_no_evidence_for_unrelated_texts(settings):
    evidence = find_evidence(
        [("experience", "Watered the green office plants")],
        [IndexedPassage(1, "description", "Dev: Compile embedded firmware for satellites")],
        build_embedding_service(settings),
    )
    assert evidence == []


def test_rule_based_explanation_reports_computed_facts(job, match):
    explanation = rule_based_explanation(job, match, [])
    assert explanation.generated_by == "rules"
    assert "2 of the 3 required skills" in explanation.summary
    concerns = " ".join(explanation.concerns)
    assert "Kubernetes" in concerns
    assert "Docker is listed as a skill but not mentioned" in concerns
    assert "the job asks for 4+" in concerns
    assert "No degree found" in concerns


def test_llm_answer_is_used_and_labelled(profile, job, match):
    explanation = explain_match(profile, job, match, [], FakeLLM(content()))
    assert (explanation.generated_by, explanation.model) == ("llm", "fake-model")
    assert explanation.notice is None


def test_invented_quotes_are_removed(profile, job, match):
    answer = content(
        evidence=[
            {"source": "resume", "quote": "wrote SQL queries to reconcile sales data"},
            {"source": "resume", "quote": "Led a team of twenty Kubernetes engineers"},
            {"source": "job", "quote": "You will write SQL queries"},
        ]
    )
    explanation = explain_match(profile, job, match, [], FakeLLM(answer))
    assert [e.quote for e in explanation.evidence] == [
        "wrote SQL queries to reconcile sales data",
        "You will write SQL queries",
    ]


def test_strengths_claiming_missing_skills_are_removed(profile, job, match):
    answer = content(strengths=["Deep Kubernetes expertise.", "You know SQL."])
    explanation = explain_match(profile, job, match, [], FakeLLM(answer))
    assert explanation.strengths == ["You know SQL."]


@pytest.mark.parametrize(
    ("llm", "notice"),
    [
        (FakeLLM(error=LLMError("timeout")), "unavailable"),
        (FakeLLM(content(summary=" ")), "failed validation"),
        (FakeLLM(content(strengths=["Kubernetes"], concerns=[])), "failed validation"),
    ],
)
def test_falls_back_to_rules(profile, job, match, llm, notice):
    explanation = explain_match(profile, job, match, [], llm)
    assert explanation.generated_by == "rules"
    assert notice in explanation.notice
    assert explanation.concerns


def test_contact_details_are_not_sent_to_the_llm(profile, job, match):
    llm = FakeLLM(content())
    explain_match(profile, job, match, [], llm)
    [prompt] = llm.prompts
    assert "priya@example.com" not in prompt
    assert "98765" not in prompt
    assert "Acme Retail" in prompt


class FakeChatModel:
    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), 0

    def with_structured_output(self, _schema):
        return self

    def invoke(self, _prompt):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr("tenacity.nap.time.sleep", lambda _: None)


def test_client_retries_transient_and_invalid_answers():
    valid = content().model_dump()
    model = FakeChatModel(TimeoutError(), None, {"summary": 1}, valid)
    result = LangChainClient(model, "m", max_retries=3).generate(None, ExplanationContent)
    assert result == (content(), "m")
    assert model.calls == 4


def test_client_gives_up_after_the_configured_retries():
    model = FakeChatModel(*[TimeoutError()] * 5)
    with pytest.raises(LLMError, match="TimeoutError"):
        LangChainClient(model, "m", max_retries=2).generate(None, ExplanationContent)
    assert model.calls == 3


def test_client_does_not_retry_rejected_credentials():
    error = Exception("bad key")
    error.code = 403  # type: ignore[attr-defined]
    model = FakeChatModel(error, content())
    with pytest.raises(LLMError):
        LangChainClient(model, "m", max_retries=3).generate(None, ExplanationContent)
    assert model.calls == 1


def make_settings(**overrides) -> Settings:
    return Settings(_env_file=None, environment="test", jwt_secret="x" * 40, **overrides)


def test_no_client_without_an_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert build_llm_client(make_settings()) is None
    assert build_llm_client(make_settings(llm_provider="none", gemini_api_key="k")) is None


def test_gemini_client_is_built_from_settings():
    client = build_llm_client(
        make_settings(gemini_api_key="k", llm_model="gemini-x", llm_fallback_model="none")
    )
    assert isinstance(client, LangChainClient)
    assert client.model_name == "gemini-x"


def test_unusable_provider_disables_the_llm_instead_of_crashing():
    assert build_llm_client(make_settings(llm_provider="no_such_provider")) is None


def test_gemini_has_a_backup_model_by_default():
    client = build_llm_client(make_settings(gemini_api_key="k"))
    assert isinstance(client, ClientWithBackup)
    assert client.model_name == "gemini-3.8-flash"
    assert make_settings(llm_provider="openai").llm_backup is None


def test_overloaded_model_is_replaced_and_left_alone_for_a_while(profile, job, match):
    first, backup = FakeLLM(error=LLMError("503")), FakeLLM(content())
    backup.model_name = "backup-model"
    client = ClientWithBackup(first, backup)
    for _ in range(2):
        explanation = explain_match(profile, job, match, [], client)
        assert (explanation.generated_by, explanation.model) == ("llm", "backup-model")
    assert (len(first.prompts), len(backup.prompts)) == (1, 2)
    client._paused_until = 0.0
    explain_match(profile, job, match, [], client)
    assert len(first.prompts) == 2


def test_rules_explain_if_both_models_fail(profile, job, match):
    client = ClientWithBackup(FakeLLM(error=LLMError("503")), FakeLLM(error=LLMError("429")))
    assert explain_match(profile, job, match, [], client).generated_by == "rules"


def test_namespace_answers_are_validated():
    model = FakeChatModel(SimpleNamespace(summary="x"))
    with pytest.raises(LLMError):
        LangChainClient(model, "m", max_retries=0).generate(None, ExplanationContent)
