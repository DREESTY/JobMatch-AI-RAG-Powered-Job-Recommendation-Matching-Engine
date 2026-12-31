import json

import numpy as np
import pytest

from app.core.config import Settings
from app.rag import embeddings as embeddings_module
from app.rag.embeddings import build_embedding_service
from app.rag.hybrid_search import reciprocal_rank_fusion, weighted_fusion
from app.rag.keyword_index import BM25Index
from app.rag.vector_store import JobVectorStore


class TestEmbeddings:
    def test_vectors_are_normalised_deterministic_and_reflect_overlap(self, settings):
        service = build_embedding_service(settings)
        vectors = service.embed(
            ["Python developer with SQL", "SQL and Python developer", "Watercolour painting class"]
        )
        assert np.allclose(np.linalg.norm(vectors, axis=1), 1)
        assert np.array_equal(vectors, service.embed(
            ["Python developer with SQL", "SQL and Python developer", "Watercolour painting class"]
        ))  # fmt: skip
        assert vectors[0] @ vectors[1] > 0.6 > 0.2 > vectors[0] @ vectors[2]

    def test_empty_input(self, settings):
        assert build_embedding_service(settings).embed([]).size == 0

    def test_text_without_features_gives_a_zero_vector_not_nan(self, settings):
        assert not np.isnan(build_embedding_service(settings).embed(["!!!"])).any()

    def test_scale_similarity_is_clipped(self, settings):
        service = build_embedding_service(settings)
        low, high = service.similarity_range
        assert service.scale_similarity(low - 1) == 0
        assert service.scale_similarity(high + 1) == 1
        assert service.scale_similarity((low + high) / 2) == pytest.approx(0.5)

    def test_falls_back_to_hashing_when_the_model_cannot_be_loaded(self, monkeypatch):
        import langchain_huggingface

        def fail(**_):
            raise OSError("no network")

        monkeypatch.setattr(langchain_huggingface, "HuggingFaceEmbeddings", fail)
        service = embeddings_module.build_embedding_service(
            Settings(_env_file=None, environment="test", jwt_secret="x" * 40)
        )
        assert not service.is_semantic
        assert service.name == "hashing-512"

    @pytest.mark.model
    def test_transformer_understands_paraphrases(self):
        service = build_embedding_service(
            Settings(_env_file=None, environment="test", jwt_secret="x" * 40)
        )
        assert service.is_semantic
        query, paraphrase, unrelated = service.embed(
            [
                "Predict which customers will leave",
                "Build churn models",
                "Repair hydraulic excavators",
            ]
        )
        assert query @ paraphrase > query @ unrelated + 0.15


def unit(*values: float) -> np.ndarray:
    vector = np.array(values, dtype=np.float32)
    return vector / np.linalg.norm(vector)


@pytest.fixture
def store(tmp_path):
    store = JobVectorStore(tmp_path / "índice", "model-a")  # non-ASCII on purpose
    store.replace_job(1, "h1", [("overview", "one")], np.stack([unit(1, 0, 0)]))
    store.replace_job(
        2, "h2", [("overview", "two"), ("description", "two b")],
        np.stack([unit(0, 1, 0), unit(1, 1, 0)]),
    )  # fmt: skip
    store.replace_job(3, "h3", [("overview", "three")], np.stack([unit(0, 0, 1)]))
    return store


class TestVectorStore:
    def test_ranks_jobs_by_their_best_passage(self, store):
        results = store.search_jobs(np.stack([unit(1, 0, 0)]), {1, 2, 3}, limit=3)
        assert [job_id for job_id, _ in results] == [1, 2, 3]
        assert results[0][1] == pytest.approx(1.0)
        assert results[1][1] == pytest.approx(0.7071, abs=1e-3)

    def test_takes_the_best_over_several_query_vectors(self, store):
        results = store.search_jobs(np.stack([unit(0, 0, 1), unit(0, 1, 0)]), {1, 2, 3}, limit=2)
        assert {job_id for job_id, _ in results} == {2, 3}

    def test_only_returns_allowed_jobs(self, store):
        assert store.search_jobs(np.stack([unit(1, 0, 0)]), {3}, limit=5) == [
            (3, pytest.approx(0.0))
        ]
        assert store.search_jobs(np.stack([unit(1, 0, 0)]), set(), limit=5) == []

    def test_replacing_a_job_removes_its_old_passages(self, store):
        store.replace_job(2, "h2b", [("overview", "new")], np.stack([unit(0, 0, 1)]))
        assert store.passage_count == 3
        assert dict(store.search_jobs(np.stack([unit(0, 1, 0)]), {2}, limit=1)) == {
            2: pytest.approx(0.0)
        }

    def test_survives_a_restart(self, store, tmp_path):
        store.save()
        restored = JobVectorStore(tmp_path / "índice", "model-a")
        assert restored.job_hashes == {1: "h1", 2: "h2", 3: "h3"}
        passages, vectors = restored.job_vectors(2)
        assert [p.text for p in passages] == ["two", "two b"]
        assert np.allclose(vectors[0], unit(0, 1, 0))
        restored.replace_job(4, "h4", [("overview", "four")], np.stack([unit(1, 0, 0)]))
        assert restored.passage_count == 5

    def test_index_of_another_model_is_ignored(self, store, tmp_path):
        store.save()
        assert JobVectorStore(tmp_path / "índice", "model-b").job_hashes == {}

    def test_damaged_index_is_ignored(self, store, tmp_path):
        store.save()
        (tmp_path / "índice" / "jobs.faiss").write_bytes(b"not an index")
        assert JobVectorStore(tmp_path / "índice", "model-a").job_hashes == {}

    def test_inconsistent_metadata_is_ignored(self, store, tmp_path):
        store.save()
        path = tmp_path / "índice" / "jobs.json"
        meta = json.loads(path.read_text(encoding="utf-8"))
        meta["passages"].popitem()
        path.write_text(json.dumps(meta), encoding="utf-8")
        assert JobVectorStore(tmp_path / "índice", "model-a").job_hashes == {}


class TestBM25:
    documents = {  # noqa: RUF012
        1: "python developer python django web services",
        2: "java developer spring web services",
        3: "c++ engineer embedded systems",
        4: "python analyst",
    }

    def test_ranks_exact_matches_and_leaves_out_the_rest(self):
        results = BM25Index(self.documents).search("django python", self.documents, 10)
        assert [document_id for document_id, _ in results] == [1, 4]

    def test_rare_terms_weigh_more_than_common_ones(self):
        results = dict(BM25Index(self.documents).search("developer spring", self.documents, 10))
        assert results[2] > results[1]

    def test_very_common_terms_still_score_positively(self):
        index = BM25Index({1: "python", 2: "python", 3: "python sql"})
        assert all(score > 0 for _, score in index.search("python", {1, 2, 3}, 10))

    def test_keeps_symbols_in_skill_names(self):
        results = BM25Index(self.documents).search("C++", self.documents, 10)
        assert [document_id for document_id, _ in results] == [3]

    def test_respects_allowed_ids_and_limit(self):
        index = BM25Index(self.documents)
        assert [i for i, _ in index.search("developer", {2}, 10)] == [2]
        assert len(index.search("web services developer", self.documents, 1)) == 1

    def test_empty_index_and_query(self):
        assert BM25Index({}).search("python", set(), 5) == []
        assert BM25Index(self.documents).search("the and of", self.documents, 5) == []


class TestFusion:
    semantic = [(1, 0.9), (2, 0.8), (3, 0.1)]  # noqa: RUF012
    keyword = [(3, 12.0), (2, 11.0)]  # noqa: RUF012

    def test_rrf_uses_the_documented_formula(self):
        fused = dict(reciprocal_rank_fusion(self.semantic, self.keyword, 0.6, 0.4, k=60))
        assert fused[1] == pytest.approx(0.6 / 61)
        assert fused[2] == pytest.approx(0.6 / 62 + 0.4 / 62)
        assert fused[3] == pytest.approx(0.6 / 63 + 0.4 / 61)

    def test_rrf_prefers_items_found_by_both_retrievers(self):
        fused = reciprocal_rank_fusion([(1, 0.9), (2, 0.8)], [(9, 5.0), (2, 4.0)], 0.5, 0.5)
        assert fused[0][0] == 2

    def test_weighted_fusion_normalises_each_list(self):
        fused = dict(weighted_fusion(self.semantic, self.keyword, 0.5, 0.5))
        assert fused[1] == pytest.approx(0.5)
        assert fused[3] == pytest.approx(0.5)
        assert fused[2] == pytest.approx(0.5 * 0.875)

    @pytest.mark.parametrize("fuse", [reciprocal_rank_fusion, weighted_fusion])
    def test_zero_weight_disables_a_retriever(self, fuse):
        assert {i for i, _ in fuse(self.semantic, [(7, 1.0)], 1.0, 0.0)} == {1, 2, 3}

    @pytest.mark.parametrize("fuse", [reciprocal_rank_fusion, weighted_fusion])
    def test_empty_lists(self, fuse):
        assert fuse([], [], 0.5, 0.5) == []
        assert [i for i, _ in fuse([], [(5, 3.0)], 0.5, 0.5)] == [5]


@pytest.mark.model
def test_the_onnx_model_gives_the_same_vectors(tmp_path):
    from app.rag.onnx_model import OnnxEmbeddings

    texts = ["Build churn models in Python", "Hydraulics", "word " * 400]
    common = {"_env_file": None, "environment": "test", "jwt_secret": "x" * 40}
    torch_service = build_embedding_service(Settings(**common))
    onnx_service = embeddings_module.EmbeddingService(
        OnnxEmbeddings(tmp_path), "onnx", (0.25, 0.75)
    )
    assert np.allclose(torch_service.embed(texts), onnx_service.embed(texts), atol=1e-4)
